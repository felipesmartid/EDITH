"""EDITH: assistente de voz para Windows. Este arquivo junta a janela, a voz e os comandos."""
import ctypes
import html
import logging
import queue
import sys
import threading
import time
import webbrowser
from datetime import datetime
from logging.handlers import RotatingFileHandler

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QFont, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QMenu, QSpinBox, QSystemTrayIcon,
                               QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

import acoes
import entender
import guarda
import nuvem
import sentinela
import spotify
import tarefa
import tela
import transcricao
import voz
from cerebro import DIAS, MESES, Cerebro, dizer_quando
from tela import AMBAR, CIANO, CORAL, FRACO, GELO, TITULO, Botao, Chave, Medidores, Nucleo, Painel, entrar, fonte

guarda.DADOS.mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                    handlers=[RotatingFileHandler(guarda.DADOS / "edith.log", maxBytes=300_000, backupCount=1, encoding="utf-8")])
log = logging.getLogger("edith")

ESTADOS = {
    "carregando": ("Iniciando a escuta", CIANO), "parada": ("Pronta", CIANO), "ouvindo": ("Ouvindo você", GELO),
    "sempre": ("Diga “Edith” e o pedido", CIANO), "pensando": ("Pensando", AMBAR), "falando": ("Falando", GELO), "sem_voz": ("Só texto", CORAL),
}
SUGESTOES = ("resumo do dia", "o que tenho hoje", "toque Tempo Perdido", "meus projetos")


class Janela(QWidget):
    BORDA = 7

    def __init__(self, modo=""):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowMinMaxButtonsHint)
        self.setWindowTitle("EDITH")
        self.setMouseTracking(True)
        self.setMinimumSize(980, 650)
        area = QApplication.primaryScreen().availableGeometry()
        larg, alt = min(1280, area.width() - 40), min(760, area.height() - 30)
        self.setGeometry(area.x() + (area.width() - larg) // 2, area.y() + (area.height() - alt) // 2, larg, alt)

        self.eventos, self.trabalho = queue.Queue(), queue.Queue()
        self.ocupada, self.com_voz, self.carregando = False, False, True
        self.modo, self.por_voz, self.conversa_ate, self._falava = "desligado", False, 0.0, False
        self.ajustes, self._fundo, self._avisou_bandeja = None, None, False
        self.fala = voz.Fala()
        self.ouvido = voz.Ouvido(lambda t, v: self.eventos.put((t, v)), self.fala.falando.is_set)
        self.cerebro = Cerebro(ao_sair=lambda: self.eventos.put(("sair", None)), ao_calar=self.fala.calar,
                               ao_parar_escuta=lambda: self.eventos.put(("parar_escuta", None)),
                               ao_mudar=lambda: self.eventos.put(("lembretes", None)))
        self.cadastro_voz, self.cadastro_dono, self.tarefa_nome = None, sentinela.ler_cadastro("voz"), ""
        self.cerebro.ao_sentinela = self.ligar_sentinela
        self.cerebro.ao_ajustes = lambda aba: self.eventos.put(("ajustes", aba))
        self.cerebro.executor.ao_terminar = lambda texto: self.eventos.put(("terminou", texto))
        self.sentinela = sentinela.Sentinela(lambda t, v: self.eventos.put((t, v)), acoes.bloquear)
        self.ouvido.CONVERSA = self._era_comigo
        self._montar()
        self._bandeja()
        if guarda.config()["sentinela"]:
            self.sentinela.ligar(True)
        threading.Thread(target=self._trabalhar, daemon=True).start()
        acoes.ao_fundo(acoes.carregar_programas)
        acoes.ao_fundo(self._atalho_global)
        acoes.ao_fundo(criar_atalho)
        acoes.ao_fundo(sincronizar_inicio)
        self._saudou, self._acordou, self._tique, self._tentou = datetime.now().date(), False, datetime.now(), 0
        novo_dia = guarda.config()["resumo_do_dia"] != self._saudou.isoformat()
        if modo != "voltou" and (modo == "inicio" or novo_dia):  # ligou o computador, ou primeira vez no dia
            QTimer.singleShot(1200, self._bom_dia)
        elif modo != "voltou":
            hora = datetime.now().hour
            cumprimento = "Bom dia" if 5 <= hora < 12 else "Boa tarde" if 12 <= hora < 18 else "Boa noite"
            self.escrever("edith", f"{cumprimento}, {guarda.config()['nome']}. Fale ou digite um pedido.")
        for ms, f in ((40, self._bombear), (1000, self._segundo), (3000, self._relogio)):
            t = QTimer(self)
            t.timeout.connect(f)
            t.start(ms)
        self._segundo()
        QTimer.singleShot(300, self._relogio)

    # ------------------------------------------------------------ montagem
    def _montar(self):
        tudo = QVBoxLayout(self)
        tudo.setContentsMargins(22, 12, 22, 18)
        tudo.setSpacing(10)

        topo = QHBoxLayout()
        nome = QLabel("EDITH")
        nome.setFont(fonte(30, TITULO, QFont.Weight.DemiBold, 9))
        nome.setStyleSheet(f"font-family:'{TITULO}'; font-size:30px; color:{GELO};")
        topo.addWidget(nome)
        topo.addStretch(1)
        self.l_data = QLabel()
        self.l_data.setStyleSheet(f"color:{FRACO};")
        self.l_hora = QLabel()
        self.l_hora.setStyleSheet(f"font-family:'{TITULO}'; font-size:26px; color:{CIANO};")
        topo.addWidget(self.l_data)
        topo.addSpacing(12)
        topo.addWidget(self.l_hora)
        topo.addSpacing(22)
        topo.addWidget(Botao("Ajustes", self.abrir_ajustes))
        topo.addSpacing(10)
        for sinal, dica, f in (("–", "Minimizar", self.showMinimized), ("□", "Maximizar", self.alternar_tamanho), ("✕", "Esconder perto do relógio", self.close)):
            topo.addWidget(Botao(sinal, f, "janela", dica))
        tudo.addLayout(topo)

        meio = QHBoxLayout()
        meio.setSpacing(6)
        conversa = Painel("Conversa")
        self.texto = QTextBrowser()
        self.texto.setOpenLinks(False)
        self.texto.setAccessibleName("Conversa")
        self.texto.document().setMaximumBlockCount(600)
        conversa.dentro.addWidget(self.texto)
        conversa.setMinimumWidth(270)
        conversa.setMaximumWidth(380)
        meio.addWidget(conversa, 30)

        centro = QVBoxLayout()
        centro.setSpacing(2)
        self.nucleo = Nucleo()
        self.nucleo.tocado.connect(self.falar_agora)
        centro.addWidget(self.nucleo, 1)
        self.l_estado = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        centro.addWidget(self.l_estado)
        self.l_ouvindo = QLabel(alignment=Qt.AlignmentFlag.AlignCenter)
        self.l_ouvindo.setWordWrap(True)
        self.l_ouvindo.setFixedHeight(42)
        self.l_ouvindo.setStyleSheet(f"font-size:15px; color:{FRACO};")
        centro.addWidget(self.l_ouvindo)
        meio.addLayout(centro, 46)

        lado = QVBoxLayout()
        lado.setSpacing(12)
        pc = Painel("Computador")
        self.medidores = Medidores()
        pc.dentro.addWidget(self.medidores)
        lado.addWidget(pc)
        lem = self.p_agenda = Painel("Agenda")
        self.l_lembretes = QLabel()
        self.l_lembretes.setWordWrap(True)
        self.l_lembretes.setTextFormat(Qt.TextFormat.RichText)
        self.l_lembretes.setAlignment(Qt.AlignmentFlag.AlignTop)
        lem.dentro.addWidget(self.l_lembretes, 1)
        lado.addWidget(lem, 1)
        esc = Painel("Vigília")
        self.b_sempre = Chave("Ouvir sempre", self.alternar_sempre)
        esc.dentro.addWidget(self.b_sempre)
        self.b_sentinela = Chave("Sentinela", lambda: self.pedir_sentinela())
        self.b_sentinela.setToolTip("Bloqueia o Windows quando seu rosto some da câmera")
        esc.dentro.addWidget(self.b_sentinela)
        self.p_escuta = esc
        lado.addWidget(esc)
        caixa = QWidget()
        caixa.setLayout(lado)
        lado.setContentsMargins(0, 0, 0, 0)
        caixa.setMinimumWidth(250)
        caixa.setMaximumWidth(320)
        meio.addWidget(caixa, 24)
        tudo.addLayout(meio, 1)

        chips = QHBoxLayout()
        chips.addStretch(1)
        for s in SUGESTOES:
            chips.addWidget(Botao(s, lambda s=s: self.pedir(s), "sugestao"))
        chips.addStretch(1)
        tudo.addLayout(chips)

        baixo = QHBoxLayout()
        baixo.setSpacing(8)
        self.campo = QLineEdit()
        self.campo.setPlaceholderText("Digite um pedido")
        self.campo.setAccessibleName("Pedido")
        self.campo.returnPressed.connect(self._enviar)
        baixo.addWidget(self.campo, 1)
        baixo.addWidget(Botao("Enviar", self._enviar))
        self.b_falar = Botao("Falar", self.falar_agora, "forte")
        self.b_falar.setToolTip("Ctrl+Shift+Espaço, de qualquer programa")
        self.b_falar.setMinimumWidth(120)
        baixo.addWidget(self.b_falar)
        tudo.addLayout(baixo)

        QShortcut(QKeySequence("F11"), self, self.alternar_cheia)
        QShortcut(QKeySequence("Escape"), self, self._esc)
        self._mostrar_lembretes()
        self._atualizar_estado()
        self.campo.setFocus()
        entrar([conversa, pc, lem, esc])

    def _bandeja(self):
        self.bandeja = QSystemTrayIcon(self.windowIcon() if not self.windowIcon().isNull() else tela.icone(), self)
        self.bandeja.setToolTip("EDITH")
        menu = QMenu(self)
        for nome, f in (("Mostrar a EDITH", self.mostrar), ("Falar", self.falar_agora), ("Ajustes", self.abrir_ajustes), ("Sair", self.sair)):
            a = QAction(nome, menu)
            a.triggered.connect(lambda *_, f=f: f())
            menu.addAction(a)
        self.bandeja.setContextMenu(menu)
        self.bandeja.activated.connect(lambda r: self.mostrar() if r in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self.bandeja.show()

    # ------------------------------------------------------------ janela sem moldura
    def paintEvent(self, _e):
        if self._fundo is None or self._fundo.size() != self.size():
            self._fundo = tela.pintar_fundo(self.width(), self.height())
        QPainter(self).drawPixmap(0, 0, self._fundo)

    def _bordas(self, p):
        b = Qt.Edge(0)
        if not self.isMaximized() and not self.isFullScreen():
            if p.x() < self.BORDA:
                b |= Qt.Edge.LeftEdge
            if p.x() > self.width() - self.BORDA:
                b |= Qt.Edge.RightEdge
            if p.y() < self.BORDA:
                b |= Qt.Edge.TopEdge
            if p.y() > self.height() - self.BORDA:
                b |= Qt.Edge.BottomEdge
        return b

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            b = self._bordas(e.position())
            if b:
                self.windowHandle().startSystemResize(b)
            elif e.position().y() < 64:
                self.windowHandle().startSystemMove()

    def mouseMoveEvent(self, e):
        b = self._bordas(e.position())
        lados, alturas = b & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge), b & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge)
        if lados and alturas:
            igual = bool(b & Qt.Edge.LeftEdge) == bool(b & Qt.Edge.TopEdge)
            self.setCursor(Qt.CursorShape.SizeFDiagCursor if igual else Qt.CursorShape.SizeBDiagCursor)
        elif lados:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif alturas:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()

    def mouseDoubleClickEvent(self, e):
        if e.position().y() < 64:
            self.alternar_tamanho()

    def alternar_tamanho(self):
        self.showNormal() if self.isMaximized() or self.isFullScreen() else self.showMaximized()

    def alternar_cheia(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def _esc(self):
        if self.fala.falando.is_set():
            self.fala.calar()
        elif self.modo == "uma":
            self.ouvido.mudar("desligado")
        elif self.isFullScreen():
            self.showNormal()

    def mostrar(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if self.bandeja.isVisible() and QSystemTrayIcon.isSystemTrayAvailable():
            e.ignore()
            self.hide()
            if not self._avisou_bandeja:
                self._avisou_bandeja = True
                self.bandeja.showMessage("EDITH continua ligada", "Clique no ícone perto do relógio para voltar. Para desligar, botão direito e Sair.", self.windowIcon(), 5000)
        else:
            self.sair()

    # ------------------------------------------------------------ conversa
    def escrever(self, quem, texto):
        nome, c = ("EDITH", CIANO) if quem == "edith" else (guarda.config()["nome"], AMBAR)
        corpo = html.escape(texto).replace("\n", "<br>")
        if not self.texto.document().isEmpty():
            self.texto.append('<p style="margin:0; font-size:7px;">&nbsp;</p>')
        self.texto.append(f'<p style="margin:0; color:{c}; font-size:12px; font-weight:600;">{html.escape(nome)}</p>'
                          f'<p style="margin:0; color:{GELO if quem == "edith" else "#a9c6d1"}; font-size:15px;">{corpo}</p>')
        barra = self.texto.verticalScrollBar()
        QTimer.singleShot(0, lambda: barra.setValue(barra.maximum()))

    def responder(self, texto):
        if texto:
            self.escrever("edith", texto)
            self.l_ouvindo.setText("")
            self.fala.dizer(texto)

    def _enviar(self):
        t = self.campo.text().strip()
        if t:
            self.campo.clear()
            self.pedir(t)

    def pedir(self, texto, por_voz=False):
        self.fala.calar()
        self.escrever("voce", texto)
        self.por_voz, self.ocupada = por_voz, True
        self.nucleo.onda(AMBAR)
        self.trabalho.put((texto, por_voz))
        self._atualizar_estado()

    def _trabalhar(self):
        if sys.platform == "win32":
            import pythoncom
            pythoncom.CoInitialize()
        while True:
            texto, por_voz = self.trabalho.get()
            self.eventos.put(("resposta", self.cerebro.tratar(texto, por_voz)))

    # ------------------------------------------------------------ voz
    def falar_agora(self):
        if self.fala.falando.is_set():
            self.fala.calar()
        if self.modo == "uma":
            self.ouvido.mudar("desligado")
        elif self.modo == "sempre":
            self.conversa_ate = time.monotonic() + 10  # o próximo pedido dispensa o nome
            self._atualizar_estado()
        elif self.com_voz:
            self.ouvido.mudar("uma")

    def _bom_dia(self):
        """Ao ligar ou acordar o computador: aparece, cumprimenta, conta o dia e pergunta dos planos."""
        self.mostrar()
        self._tentou += 1
        if self.carregando and self._tentou < 45:  # espera o ouvido ficar pronto, para você poder responder falando
            QTimer.singleShot(1500, self._bom_dia)
            return
        self._saudou, self._acordou, self._tentou = datetime.now().date(), False, 0
        self.por_voz, self.ocupada = True, True
        self._atualizar_estado()
        acoes.ao_fundo(lambda: self.eventos.put(("resposta", self.cerebro.resumo())))

    def _era_comigo(self, texto):
        """Chamado pelo ouvido: só o que foi dito para a EDITH pode sair para a transcrição precisa."""
        return self.modo != "sempre" or self.cerebro.esperando or time.monotonic() < self.conversa_ate or entender.separar_ativacao(texto) is not None

    # ------------------------------------------------------------ sentinela
    def pedir_sentinela(self):
        r = self.ligar_sentinela(not guarda.config()["sentinela"])
        self.escrever("edith", r)
        self._atualizar_estado()

    def ligar_sentinela(self, ligar):
        if ligar and sentinela.ler_cadastro("rosto") is None:
            return "Antes, cadastre seu rosto em Ajustes, na aba Sentinela."
        guarda.salvar_config(sentinela=ligar)
        self.sentinela.ligar(ligar)
        s = guarda.config()["sentinela_segundos"]
        return f"Sentinela ligada. Se eu ficar {s} segundos sem ver você, bloqueio o computador." if ligar else "Sentinela desligada."

    def alternar_sempre(self):
        ligar = self.modo != "sempre"
        guarda.salvar_config(sempre_ouvindo=ligar)
        if self.com_voz:
            self.ouvido.mudar("sempre" if ligar else "desligado")
        self._atualizar_estado()

    def _ouviu(self, frase):
        if self.cadastro_voz is not None:  # ajustes: aprendendo a voz
            if self.ouvido.vetor:
                self.cadastro_voz.append(self.ouvido.vetor)
            if self.ajustes:
                self.ajustes.ouviu_voz(len(self.cadastro_voz))
            return
        if guarda.config()["so_minha_voz"] and sentinela.voz_do_dono(self.ouvido.vetor, self.cadastro_dono) is False:
            if self._era_comigo(frase):
                self.rotulo_breve("Não reconheci essa voz.")
            return
        dito = entender.separar_ativacao(frase)
        dito = dito and entender._com_acentos(frase, dito)
        if self.modo != "sempre" or self.cerebro.esperando or time.monotonic() < self.conversa_ate:
            self.conversa_ate = 0.0
            if dito != "":
                return self.pedir(dito or frase, por_voz=True)
        else:
            if dito is None:
                return  # não era com a EDITH: não mostra nem guarda
            if dito:
                return self.pedir(dito, por_voz=True)
        self.conversa_ate = time.monotonic() + 12
        self.responder("Estou ouvindo.")
        if self.modo != "sempre":
            self._ouvir_depois_de_falar()

    def rotulo_breve(self, texto):
        self.l_ouvindo.setText(texto)
        QTimer.singleShot(3000, lambda: self.l_ouvindo.setText("") if self.l_ouvindo.text() == texto else None)

    def _ouvir_depois_de_falar(self):
        if self.fala.falando.is_set():
            QTimer.singleShot(150, self._ouvir_depois_de_falar)
        elif self.modo == "desligado" and self.com_voz:
            self.ouvido.mudar("uma")

    def _atalho_global(self):
        """Ctrl+Shift+Espaço começa a ouvir de qualquer programa."""
        if sys.platform != "win32":
            return
        from ctypes import wintypes
        u = ctypes.windll.user32
        if not u.RegisterHotKey(None, 1, 0x0002 | 0x0004 | 0x4000, 0x20):
            log.warning("Ctrl+Shift+Espaço já é usado por outro programa")
            return
        msg = wintypes.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312:
                self.eventos.put(("atalho", None))

    # ------------------------------------------------------------ eventos
    def _bombear(self):
        while True:
            try:
                tipo, v = self.eventos.get_nowait()
            except queue.Empty:
                break
            try:
                if tipo == "nivel":
                    self.nucleo.ouvir(v)
                else:
                    self._evento(tipo, v)
            except Exception:
                log.exception("evento %s", tipo)
        falando = self.fala.falando.is_set()
        if falando != self._falava:
            self._falava = falando
            if not falando and time.monotonic() < self.cerebro.pergunta:  # o tempo para responder só conta depois que ela termina de falar
                self.cerebro.pergunta = time.monotonic() + 75
            self._atualizar_estado()

    def _evento(self, tipo, v):
        if tipo == "pronto":
            self.com_voz, self.carregando = True, False
            if guarda.config()["sempre_ouvindo"]:
                self.ouvido.mudar("sempre")
        elif tipo == "erro":
            self.carregando = False
            self.escrever("edith", v)
        elif tipo == "modo":
            self.modo = v
        elif tipo == "parcial":
            if self.modo != "sempre" or time.monotonic() < self.conversa_ate or entender.separar_ativacao(v) is not None:
                self.l_ouvindo.setText(v)
            return
        elif tipo == "frase":
            self.l_ouvindo.setText("")
            self._ouviu(v)
        elif tipo == "nao_entendi":
            self.modo = "desligado"
            self.responder("Não entendi. Tente de novo, mais perto do microfone.")
        elif tipo == "silencio":
            self.modo = "desligado"
        elif tipo == "resposta":
            self.ocupada = not self.trabalho.empty()
            self.responder(v)
            if self.por_voz and self.cerebro.esperando and self.modo != "sempre" and self.com_voz:
                self._ouvir_depois_de_falar()
        elif tipo == "ajustes":
            self.abrir_ajustes()
            aba, comecar = {"rosto": (3, self.ajustes.cadastrar_rosto), "voz": (2, self.ajustes.cadastrar_voz), "spotify": (4, None)}.get(v, (0, None))
            self.ajustes.abas.setCurrentIndex(aba)
            if comecar:
                QTimer.singleShot(3500 if v == "rosto" else 200, comecar)
        elif tipo == "terminou":  # regra do pico e do fim: a tarefa difícil termina com destaque
            self.nucleo.celebrar()
            self.mostrar()
            self.responder(v)
        elif tipo == "sentinela":
            ligada, motivo = v
            self.p_escuta.selo = CIANO if ligada else ""
            self.p_escuta.update()
            if motivo:
                self.escrever("edith", motivo)
        elif tipo == "rosto":
            self.p_escuta.selo = {"dono": CIANO, "ninguem": AMBAR}.get(v, CORAL)
            self.p_escuta.update()
            return
        elif tipo == "sumiu":
            self.rotulo_breve("Não estou vendo você. Vou bloquear em 10 segundos.")
            QApplication.beep()
        elif tipo == "cadastro":
            if self.ajustes:
                self.ajustes.andamento(*v)
            return
        elif tipo == "lembretes":
            self._mostrar_lembretes()
        elif tipo == "parar_escuta":
            guarda.salvar_config(sempre_ouvindo=False)
            self.ouvido.mudar("desligado")
        elif tipo == "atalho":
            self.falar_agora()
        elif tipo == "chave":
            if self.ajustes:
                self.ajustes.resultado(v)
        elif tipo == "escuta":
            if self.ajustes:
                self.ajustes.escuta_testada(v)
        elif tipo == "spotify":
            if self.ajustes:
                self.ajustes.resultado_spotify(v)
            if not v:
                self.escrever("edith", "Spotify conectado. Peça uma música pelo nome.")
        elif tipo == "sair":
            QTimer.singleShot(2500, self.sair)
        self._atualizar_estado()

    def _estado(self):
        if self.ocupada:
            return "pensando"
        if self.fala.falando.is_set():
            return "falando"
        if self.modo == "uma" or (self.modo == "sempre" and time.monotonic() < self.conversa_ate):
            return "ouvindo"
        if self.modo == "sempre":
            return "sempre"
        return "carregando" if self.carregando else "parada" if self.com_voz else "sem_voz"

    def _atualizar_estado(self):
        est = self._estado()
        self.nucleo.mudar(est)
        texto, c = ESTADOS[est]
        if self.cerebro.executor.ocupado and est in ("parada", "sempre"):
            texto, c = "Trabalhando na tarefa", AMBAR
        self.l_estado.setText(texto)
        self.l_estado.setStyleSheet(f"font-family:'{TITULO}'; font-size:21px; color:{c};")
        uma = self.modo == "uma"
        self.b_falar.setText("Parar" if uma else "Falar")
        self.b_falar.setEnabled(self.com_voz)
        tipo = "parar" if uma else "forte"
        if self.b_falar.property("tipo") != tipo:
            self.b_falar.setProperty("tipo", tipo)
            self.b_falar.style().unpolish(self.b_falar)
            self.b_falar.style().polish(self.b_falar)
        self.b_sempre.setChecked(self.modo == "sempre")
        self.b_sempre.setEnabled(self.com_voz)
        self.b_sentinela.setChecked(guarda.config()["sentinela"])

    def _segundo(self):
        h = datetime.now()
        self.l_hora.setText(f"{h:%H:%M}")
        self.l_data.setText(f"{DIAS[h.weekday()]}, {h.day} de {MESES[h.month - 1]}")
        if self.modo == "sempre" and self.conversa_ate and time.monotonic() > self.conversa_ate:
            self.conversa_ate = 0.0
            self._atualizar_estado()

    def _relogio(self):
        try:
            for x in guarda.vencidos():
                atraso = (datetime.now() - datetime.fromisoformat(x["quando"])).total_seconds()
                antes = f"Enquanto eu estava fechada, venceu o lembrete de {dizer_quando(x['quando'])}: " if atraso > 120 else "Lembrete: "
                QApplication.beep()
                self.responder(antes + x["texto"] + ".")
                self.mostrar()
            # o PC pode só dormir e acordar: um buraco no relógio mostra isso, e ela se apresenta quando você volta a usar
            hoje = datetime.now()
            if (hoje - self._tique).total_seconds() > 600:
                self._acordou = True
            self._tique = hoje
            if ((self._acordou or self._saudou != hoje.date()) and hoje.hour >= 5 and not self.ocupada and not self._tentou
                    and not self.fala.falando.is_set() and acoes.segundos_parado() < 20 and not sentinela.tela_bloqueada()):
                self._bom_dia()
            for x in guarda.eventos_chegando():
                QApplication.beep()
                self.responder(f"Compromisso às {x['quando'][11:16]}: {x['titulo']}.")
                self.mostrar()
            self._mostrar_lembretes()
            m = acoes.medidas()
            itens = [("Memória", m["mem"]), ("Processador", m["cpu"])] + ([("Bateria", m["bateria"])] if m["bateria"] is not None else [])
            self.medidores.atualizar(itens, m["cpu"])
        except Exception:
            log.exception("relógio")

    def _mostrar_lembretes(self):
        hoje = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        ls = [{"quando": x["quando"], "texto": x["titulo"] + (" (dia todo)" if x["dia_todo"] else "")} for x in guarda.eventos(hoje)
              if x["dia_todo"] or x["quando"] >= datetime.now().isoformat()]
        ls = sorted(ls + guarda.lembretes(), key=lambda x: x["quando"])
        if ls:
            self.l_lembretes.setText("<br>".join(f'<span style="color:{CIANO}">{dizer_quando(x["quando"])}</span><br>{html.escape(x["texto"])}' for x in ls[:3])
                                     + (f'<br><span style="color:{FRACO}">e mais {len(ls) - 3}</span>' if len(ls) > 3 else ""))
        else:
            self.l_lembretes.setText(f'<span style="color:{FRACO}">Nada marcado. Diga “marque dentista sexta às 15 horas”.</span>')

    def abrir_ajustes(self):
        self.mostrar()
        if not self.ajustes:
            self.ajustes = Ajustes(self)
            self.ajustes.finished.connect(lambda *_: setattr(self, "ajustes", None))
            self.ajustes.show()
        self.ajustes.raise_()

    def sair(self):
        self.fala.calar()
        self.ouvido.mudar("desligado")
        self.bandeja.hide()
        QApplication.quit()


class Ajustes(QDialog):
    PADRAO_MIC, PADRAO_VOZ = "Padrão do Windows", "Automática (português)"

    def __init__(self, dona):
        super().__init__(dona)
        self.dona = dona
        self.setWindowTitle("Ajustes da EDITH")
        self.setFixedWidth(600)
        c = guarda.config()
        fora = QVBoxLayout(self)
        fora.setContentsMargins(24, 18, 24, 20)
        self.abas = QTabWidget()
        fora.addWidget(self.abas)

        def aba(nome):
            w = QWidget()
            lay = QVBoxLayout(w)
            lay.setContentsMargins(16, 10, 16, 16)
            lay.setSpacing(6)
            self.abas.addTab(w, nome)
            return lay

        v = aba("Geral")

        def campo(rotulo, w):
            r = QLabel(rotulo)
            r.setStyleSheet(f"color:{FRACO}; margin-top:8px;")
            r.setBuddy(w)
            w.setAccessibleName(rotulo)
            v.addWidget(r)
            v.addWidget(w)
            return w

        self.nome = campo("Como devo chamar você", QLineEdit(c["nome"]))
        try:
            mics = voz.microfones()
        except Exception:
            log.exception("lista de microfones")
            mics = []
        self.mic = campo("Microfone", QComboBox())
        self.mic.addItems([self.PADRAO_MIC, *mics])
        self.mic.setCurrentText(c["microfone"] or self.PADRAO_MIC)
        self.voz = campo("Voz da EDITH", QComboBox())
        self.voz.addItems([self.PADRAO_VOZ, *dona.fala.vozes])
        self.voz.setCurrentText(c["voz"] or self.PADRAO_VOZ)
        self.falar = QCheckBox("Falar as respostas em voz alta")
        self.falar.setChecked(c["falar_respostas"])
        self.inicio = QCheckBox("Abrir junto com o Windows")
        self.inicio.setChecked(c["iniciar_com_windows"])
        self.cidade = campo("Cidade, para a previsão do tempo", QLineEdit(c["cidade"]))
        v.addSpacing(8)
        v.addWidget(self.falar)
        v.addWidget(self.inicio)
        v.addStretch(1)

        v = aba("Inteligência")
        s = nuvem.servico(guarda.ler_chave())
        achou = tarefa.programa()
        modo = QLabel("<b>Claude Code encontrado.</b> Sem chave, a EDITH pensa com ele, usando a conta em que você já entrou no VS Code. "
                      "Tarefas difíceis passam por ele sempre." if achou else "Claude Code não encontrado. Instale a extensão no VS Code, ou use uma chave.")
        modo.setWordWrap(True)
        v.addWidget(modo)
        self.chave = campo("Chave de IA, para respostas mais rápidas" + (f" (já guardada: {s[1]})" if s else " (opcional)"), QLineEdit())
        self.chave.setEchoMode(QLineEdit.EchoMode.Password)
        links = QHBoxLayout()
        links.setSpacing(18)
        onde = QLabel("Criar chave:")
        onde.setStyleSheet(f"color:{FRACO};")
        links.addWidget(onde)
        for t, url in (("Claude", "https://platform.claude.com/keys/api-keys"), ("NVIDIA", "https://build.nvidia.com"), ("Google Gemini", "https://aistudio.google.com/apikey")):
            links.addWidget(Botao(t, lambda u=url: webbrowser.open(u), "link"))
        links.addStretch(1)
        if s:
            links.addWidget(Botao("Remover chave", self.remover, "link"))
        v.addLayout(links)
        self.modelo = campo("Modelo de IA (vazio usa o recomendado)", QLineEdit(c["modelo_ia"]))
        self.aviso = QLabel("A chave fica no Cofre de Credenciais do Windows. Só o texto dos pedidos vai para a nuvem.")
        self.aviso.setWordWrap(True)
        self.aviso.setMinimumHeight(48)
        self.aviso.setStyleSheet(f"color:{FRACO}; font-size:13px; margin-top:8px;")
        v.addWidget(self.aviso)
        v.addStretch(1)

        v = aba("Escuta")
        t = QLabel("<b>Transcrição de alta precisão</b><br>Entende muito melhor nomes, músicas e palavras em inglês. Envia à Groq só o áudio do que você pede à EDITH. "
                   "Sem a chave, tudo é entendido neste computador.")
        t.setWordWrap(True)
        v.addWidget(t)
        self.ch_escuta = campo("Chave da Groq" + (" (já guardada)" if transcricao.ligada() else " (gsk_...)"), QLineEdit())
        self.ch_escuta.setEchoMode(QLineEdit.EchoMode.Password)
        l4 = QHBoxLayout()
        l4.setSpacing(18)
        l4.addWidget(Botao("Criar chave na Groq", lambda: webbrowser.open("https://console.groq.com/keys"), "link"))
        if transcricao.ligada():
            l4.addWidget(Botao("Remover", lambda: (guarda.salvar_chave("", "escuta"), self.voz_aviso.setText("Chave da Groq removida.")), "link"))
        l4.addStretch(1)
        v.addLayout(l4)
        self.so_minha = QCheckBox("Obedecer só à minha voz")
        self.so_minha.setChecked(c["so_minha_voz"])
        self.so_minha.setEnabled(sentinela.ler_cadastro("voz") is not None)
        v.addSpacing(10)
        v.addWidget(self.so_minha)
        self.voz_aviso = QLabel("Cadastre sua voz lendo seis frases." if not self.so_minha.isEnabled() else "Voz cadastrada.")
        self.voz_aviso.setWordWrap(True)
        self.voz_aviso.setMinimumHeight(48)
        v.addWidget(self.voz_aviso)
        l5 = QHBoxLayout()
        self.b_voz = Botao("Cadastrar minha voz", self.cadastrar_voz)
        l5.addWidget(self.b_voz)
        l5.addStretch(1)
        v.addLayout(l5)
        v.addStretch(1)

        v = aba("Sentinela")
        t = QLabel("Bloqueia o Windows quando seu rosto some da câmera ou quando aparece só um desconhecido. Nenhuma foto é gravada. "
                   "Uma foto sua pode enganar a câmera, e o bloqueio só protege se o Windows tiver senha ou PIN.")
        t.setWordWrap(True)
        v.addWidget(t)
        self.seg = campo("Segundos sem ver você até bloquear", QSpinBox())
        self.seg.setRange(15, 600)
        self.seg.setValue(c["sentinela_segundos"])
        tem = sentinela.ler_cadastro("rosto") is not None
        self.rosto_aviso = QLabel("Rosto cadastrado." if tem else "Seu rosto ainda não foi cadastrado.")
        self.rosto_aviso.setWordWrap(True)
        self.rosto_aviso.setMinimumHeight(48)
        v.addSpacing(6)
        v.addWidget(self.rosto_aviso)
        l6 = QHBoxLayout()
        self.b_rosto = Botao("Cadastrar meu rosto", self.cadastrar_rosto)
        l6.addWidget(self.b_rosto)
        l6.addWidget(Botao("Apagar cadastros", self.apagar_cadastros, "link"))
        l6.addStretch(1)
        v.addLayout(l6)
        v.addStretch(1)

        v = aba("Spotify")
        passos = QLabel("Para tocar músicas pelo nome (conta Premium):<br>1. Crie um app no painel do Spotify, com a opção Web API.<br>"
                        f"2. Em Redirect URI, coloque <b>{spotify.VOLTA}</b><br>3. Copie o Client ID para cá e clique em Conectar.")
        passos.setWordWrap(True)
        passos.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(passos)
        l2 = QHBoxLayout()
        l2.setSpacing(18)
        l2.addWidget(Botao("Abrir painel do Spotify", lambda: webbrowser.open("https://developer.spotify.com/dashboard"), "link"))
        l2.addWidget(Botao("Copiar o endereço", lambda: QApplication.clipboard().setText(spotify.VOLTA), "link"))
        l2.addStretch(1)
        v.addLayout(l2)
        self.sp_id = campo("Client ID", QLineEdit(c["spotify_id"]))
        self.sp_aviso = QLabel()
        self.sp_aviso.setWordWrap(True)
        self.sp_aviso.setMinimumHeight(48)
        v.addSpacing(6)
        v.addWidget(self.sp_aviso)
        l3 = QHBoxLayout()
        self.b_sp = Botao("Conectar", self.conectar_spotify)
        l3.addWidget(self.b_sp)
        l3.addWidget(Botao("Desconectar", self.desconectar_spotify, "link"))
        l3.addStretch(1)
        v.addLayout(l3)
        v.addStretch(1)
        self._situacao_spotify()

        pe = QHBoxLayout()
        pe.addStretch(1)
        pe.addWidget(Botao("Cancelar", self.reject))
        self.b_salvar = Botao("Salvar", self.salvar, "forte")
        self.b_salvar.setDefault(True)
        pe.addWidget(self.b_salvar)
        fora.addSpacing(8)
        fora.addLayout(pe)

    def avisar(self, texto, c=GELO):
        self.aviso.setText(texto)
        self.aviso.setStyleSheet(f"color:{c}; font-size:13px; margin-top:8px;")

    FRASES = ("Edith, que horas são agora?", "Hoje eu quero continuar o meu projeto.", "Abra a pasta de documentos, por favor.",
              "Coloque o volume da música em quarenta.", "Me lembre de beber água daqui a pouco.", "Esta é a minha voz, e só ela pode dar ordens.")

    def cadastrar_voz(self):
        if not self.dona.com_voz or not self.dona.ouvido.falante:
            return self.voz_aviso.setText("O modelo de voz ainda não carregou. Tente em instantes.")
        self.dona.cadastro_voz = []
        self.b_voz.setEnabled(False)
        self.voz_aviso.setText(f"Leia em voz alta: “{self.FRASES[0]}”")
        self.dona.ouvido.mudar("sempre")

    def ouviu_voz(self, n):
        if n < len(self.FRASES):
            return self.voz_aviso.setText(f"{n} de {len(self.FRASES)}. Agora leia: “{self.FRASES[n]}”")
        sentinela.guardar_cadastro("voz", self.dona.cadastro_voz)
        self._fim_da_voz()
        self.dona.cadastro_dono = sentinela.ler_cadastro("voz")
        self.so_minha.setEnabled(True)
        self.so_minha.setChecked(True)
        self.voz_aviso.setText("Voz cadastrada. Clique em Salvar para ela obedecer só a você.")

    def _fim_da_voz(self):
        if self.dona.cadastro_voz is not None:
            self.dona.cadastro_voz = None
            self.b_voz.setEnabled(True)
            self.dona.ouvido.mudar("sempre" if guarda.config()["sempre_ouvindo"] else "desligado")

    def done(self, r):
        self._fim_da_voz()
        super().done(r)

    def cadastrar_rosto(self):
        self.b_rosto.setEnabled(False)
        self.rosto_aviso.setText("Abrindo a câmera...")
        self.dona.sentinela.ligar(False)
        avisar = lambda t, fim=False: self.dona.eventos.put(("cadastro", (t, fim)))

        def ir():
            time.sleep(2.5)  # espera a sentinela soltar a câmera
            try:
                sentinela.cadastrar_rosto(avisar)
                avisar("Rosto cadastrado. Já pode ligar a Sentinela na tela principal.", True)
            except RuntimeError as e:
                avisar(str(e), True)
            except Exception:
                log.exception("cadastrar rosto")
                avisar("Não consegui cadastrar. O detalhe ficou no registro.", True)
        acoes.ao_fundo(ir)

    def andamento(self, texto, fim):
        self.rosto_aviso.setText(texto)
        if fim:
            self.b_rosto.setEnabled(True)
            if guarda.config()["sentinela"]:
                self.dona.sentinela.ligar(True)

    def apagar_cadastros(self):
        for q in ("rosto", "voz"):
            sentinela.apagar_cadastro(q)
        self.dona.cadastro_dono = None
        self.dona.ligar_sentinela(False)
        guarda.salvar_config(so_minha_voz=False)
        self.so_minha.setChecked(False)
        self.so_minha.setEnabled(False)
        self.rosto_aviso.setText("Rosto e voz apagados deste computador.")
        self.dona._atualizar_estado()

    def _situacao_spotify(self):
        ok = spotify.conectado()
        self.sp_aviso.setText("Conectado. A autorização vale seis meses." if ok else "Ainda não conectado. Sem isso, eu abro a busca e você dá o play.")
        self.sp_aviso.setStyleSheet(f"color:{CIANO if ok else FRACO};")

    def conectar_spotify(self):
        cliente = self.sp_id.text().strip()
        if len(cliente) != 32 or not cliente.isalnum():
            self.sp_aviso.setText("O Client ID tem 32 letras e números. Copie do painel do Spotify. Não é o Client Secret.")
            self.sp_aviso.setStyleSheet(f"color:{CORAL};")
            return
        self.b_sp.setEnabled(False)
        self.sp_aviso.setText("Autorize na página do Spotify que abriu no navegador...")
        self.sp_aviso.setStyleSheet(f"color:{AMBAR};")

        def ir():
            try:
                spotify.conectar(cliente)
                erro = ""
            except spotify.ErroSpotify as e:
                erro = str(e)
            except Exception:
                log.exception("conectar spotify")
                erro = "Não consegui guardar a conexão do Spotify."
            self.dona.eventos.put(("spotify", erro))
        acoes.ao_fundo(ir)

    def resultado_spotify(self, erro):
        self.b_sp.setEnabled(True)
        self._situacao_spotify()
        if erro:
            self.sp_aviso.setText(erro)
            self.sp_aviso.setStyleSheet(f"color:{CORAL};")

    def desconectar_spotify(self):
        spotify.desconectar()
        self._situacao_spotify()

    def remover(self):
        guarda.salvar_chave("")
        self.avisar("Chave removida deste computador.")

    def salvar(self):
        mic = "" if self.mic.currentText() == self.PADRAO_MIC else self.mic.currentText()
        trocou = mic != guarda.config()["microfone"]
        guarda.salvar_config(nome=self.nome.text().strip() or "Felipe", microfone=mic, falar_respostas=self.falar.isChecked(),
                             cidade=self.cidade.text().strip(), iniciar_com_windows=self.inicio.isChecked(), sentinela_segundos=self.seg.value(),
                             so_minha_voz=self.so_minha.isChecked() and self.so_minha.isEnabled(),
                             voz="" if self.voz.currentText() == self.PADRAO_VOZ else self.voz.currentText(), modelo_ia=self.modelo.text().strip())
        acoes.ao_fundo(sincronizar_inicio)
        if self.dona.sentinela._ligada.is_set():  # aplica o novo tempo
            self.dona.sentinela.ligar(False)
            QTimer.singleShot(3000, lambda: self.dona.sentinela.ligar(guarda.config()["sentinela"]))
        if trocou and self.dona.modo == "sempre":  # reabre com o microfone novo
            self.dona.ouvido.mudar("desligado")
            QTimer.singleShot(1500, lambda: self.dona.ouvido.mudar("sempre"))
        chave, modelo = self.chave.text().strip(), self.modelo.text().strip()
        if nova := self.ch_escuta.text().strip():
            return self._testar_escuta(nova)
        if not chave:
            return self.accept()
        if not nuvem.servico(chave):
            return self.avisar("Não reconheci essa chave. Uso chaves da Claude (sk-ant-), da NVIDIA (nvapi-), do Gemini (AI ou AQ.) ou do OpenRouter (sk-or-).", CORAL)
        self.avisar("Testando a chave...", AMBAR)
        self.b_salvar.setEnabled(False)

        def testar():
            try:
                nuvem.perguntar(chave, [{"role": "user", "content": "Diga apenas: pronto"}], "teste", modelo)
                guarda.salvar_chave(chave)
                r = (True, "")
            except nuvem.ErroNuvem as erro:
                r = (False, str(erro))
            except Exception:
                log.exception("guardar chave")
                r = (False, "A chave funciona, mas não consegui guardá-la no Windows.")
            self.dona.eventos.put(("chave", r))
        acoes.ao_fundo(testar)

    def _testar_escuta(self, nova):
        self.voz_aviso.setText("Testando a chave da Groq...")
        self.abas.setCurrentIndex(2)
        self.b_salvar.setEnabled(False)

        def ir():
            try:
                transcricao.transcrever(b"\0" * 32000, 16000, chave=nova)
                guarda.salvar_chave(nova, "escuta")
                r = "Chave da Groq funcionando. Agora entendo você muito melhor."
            except transcricao.ErroChave:
                r = "A Groq recusou essa chave. Confira se ela foi copiada inteira."
            except Exception:
                log.exception("testar escuta")
                r = "Não consegui falar com a Groq. Confira sua internet."
            self.dona.eventos.put(("escuta", r))
        acoes.ao_fundo(ir)

    def escuta_testada(self, r):
        self.b_salvar.setEnabled(True)
        self.ch_escuta.clear()
        self.voz_aviso.setText(r)

    def resultado(self, r):
        self.b_salvar.setEnabled(True)
        if r[0]:
            self.dona.escrever("edith", "Chave de IA funcionando. Agora pode me perguntar qualquer coisa.")
            self.accept()
        else:
            self.avisar(r[1], CORAL)


def _escrever_atalho(sh, destino, args=""):
    a = sh.CreateShortcut(str(destino))
    a.TargetPath = str(guarda.AQUI.parent / ".venv" / "Scripts" / "pythonw.exe")
    a.Arguments = f'"{guarda.AQUI / "guardiao.pyw"}"' + args
    a.WorkingDirectory, a.IconLocation, a.Description = str(guarda.AQUI), str(guarda.AQUI / "edith.ico"), "Assistente de voz EDITH"
    a.Save()


def criar_atalho():
    """Põe a EDITH na Área de Trabalho e no Menu Iniciar uma única vez. Depois, só atualiza os que ainda existem."""
    if sys.platform != "win32":
        return
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        sh = win32com.client.Dispatch("WScript.Shell")
        primeira = not guarda.config().get("atalho_criado")
        for pasta in ("Desktop", "Programs"):
            lnk = guarda.Path(sh.SpecialFolders(pasta)) / "EDITH.lnk"
            if primeira or (lnk.exists() and "guardiao.pyw" not in sh.CreateShortcut(str(lnk)).Arguments):
                _escrever_atalho(sh, lnk)
        if primeira:
            guarda.salvar_config(atalho_criado=True)
    except Exception:
        log.exception("atalho")


def sincronizar_inicio():
    """Liga ou desliga a abertura junto com o Windows (um atalho na pasta Inicializar; dá para ver no Gerenciador de Tarefas)."""
    if sys.platform != "win32":
        return
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        sh = win32com.client.Dispatch("WScript.Shell")
        lnk = guarda.Path(sh.SpecialFolders("Startup")) / "EDITH.lnk"
        if not guarda.config()["iniciar_com_windows"]:
            lnk.unlink(missing_ok=True)
        elif not lnk.exists() or "--inicio" not in sh.CreateShortcut(str(lnk)).Arguments:
            _escrever_atalho(sh, lnk, " --inicio")
    except Exception:
        log.exception("início com o Windows")


def criar_app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("EDITH")
    app.setStyle("Fusion")
    app.setStyleSheet(tela.ESTILO)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(tela.icone())
    return app


def main():
    if sys.platform == "win32":
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        main.trava = k.CreateMutexW(None, False, "EDITH-assistente")
        if ctypes.get_last_error() == 183:  # já está aberta: traz a janela para a frente
            h = ctypes.windll.user32.FindWindowW(None, "EDITH")
            if h:
                ctypes.windll.user32.ShowWindow(h, 9)
                ctypes.windll.user32.SetForegroundWindow(h)
            return
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Felipe.EDITH")
    app = criar_app()
    j = Janela("inicio" if "--inicio" in sys.argv else "voltou" if "--voltou" in sys.argv else "")
    j.show()
    app.exec()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log.exception("a EDITH fechou por erro")
        raise
