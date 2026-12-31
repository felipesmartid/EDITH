"""O visual da EDITH: núcleo vivo, painéis e medidores. Aqui só se desenha; as decisões ficam em edith.pyw."""
import math
import sys
import time

import numpy as np
from PySide6.QtCore import QEasingCurve, QLineF, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QPushButton, QSizePolicy, QVBoxLayout, QWidget

FUNDO, CIANO, GELO, AMBAR, CORAL, FRACO = "#03080d", "#38d0ff", "#dff6ff", "#ffb347", "#ff6b5e", "#7fa6b5"
TITULO, CORPO = "Bahnschrift", "Segoe UI"


def fonte(tam, familia=CORPO, peso=QFont.Weight.Normal, espaco=0.0):
    f = QFont(familia)
    f.setPixelSize(tam)
    f.setWeight(peso)
    if espaco:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, espaco)
    return f


def cor(base, alfa=1.0):
    c = QColor(base)
    c.setAlphaF(max(0.0, min(1.0, alfa)))
    return c


def reta(c, larg):
    pen = QPen(c, larg)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    return pen


def icone():
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(CIANO), 5))
    p.setBrush(QColor("#061722"))
    p.drawEllipse(5, 5, 54, 54)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(GELO))
    p.drawEllipse(24, 24, 16, 16)
    p.setPen(reta(QColor(AMBAR), 5))
    p.drawArc(15, 15, 34, 34, 20 * 16, 100 * 16)
    p.end()
    return QIcon(pm)


def anima():
    """False se a pessoa desligou as animações do Windows."""
    if sys.platform == "win32":
        import ctypes
        v = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0)
        return bool(v.value)
    return True


def suave(t):
    """Entrada e saída suaves (0 a 1)."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


class Nucleo(QWidget):
    """Esfera de partículas com anéis. Reage ao microfone e muda de cor e ritmo conforme o estado."""
    RITMO = {  # cor, giro, agitação, brilho
        "carregando": (CIANO, 0.5, 0.05, 0.45), "parada": (CIANO, 0.35, 0.05, 0.62), "sempre": (CIANO, 0.5, 0.07, 0.8),
        "ouvindo": (CIANO, 0.8, 0.10, 1.0), "pensando": (AMBAR, 2.3, 0.16, 0.95), "falando": (GELO, 0.9, 0.12, 1.0),
        "sem_voz": (CORAL, 0.3, 0.04, 0.55),
    }
    N, RAIOS = 460, 96
    tocado = Signal()

    def __init__(self, pai=None):
        super().__init__(pai)
        self.setMinimumSize(300, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.estado, self.nivel, self.energia = "carregando", 0.0, 0.0
        self.cor, self.giro, self.agita, self.brilho = np.array(QColor(CIANO).getRgbF()[:3]), 0.5, 0.05, 0.0
        self.fase, self.volta, self.nasceu, self.antes = 0.0, 0.0, time.monotonic(), time.monotonic()
        self.som = np.zeros(self.RAIOS // 2)
        self.mola, self.vel, self.ondas, self.vivo = 1.0, 0.0, [], anima()  # tamanho elástico e ondas de choque
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Falar com a EDITH")
        self.setToolTip("Clique para falar")
        i = np.arange(self.N) + 0.5
        y, a = 1 - 2 * i / self.N, math.pi * (1 + 5 ** 0.5) * i
        r = np.sqrt(1 - y * y)
        self.pts = np.stack([r * np.cos(a), y, r * np.sin(a)], 1)
        d = np.linalg.norm(self.pts[:, None] - self.pts[None], axis=2)
        pares = np.argwhere((d > 0) & (d < 0.215))
        pares = pares[pares[:, 0] < pares[:, 1]]
        self.pares = pares[np.random.default_rng(7).permutation(len(pares))[:300]]
        self.relogio = QTimer(self)
        self.relogio.timeout.connect(self._passo)
        self.relogio.start(33)

    def mudar(self, estado):
        if estado != self.estado and self.vivo:
            # antecipação: encolhe um instante e só então salta para o novo estado
            self.vel += {"ouvindo": -2.6, "falando": -1.4, "pensando": 1.5}.get(estado, -0.5)
            if estado in ("ouvindo", "pensando"):
                self.onda(CIANO if estado == "ouvindo" else AMBAR)
        self.estado = estado
        # em repouso, metade dos quadros: o computador respira
        self.relogio.setInterval(33 if estado in ("ouvindo", "pensando", "falando") or time.monotonic() - self.nasceu < 3 else 62)

    def onda(self, c=CIANO, forte=1.0):
        """Onda que sai do núcleo: resposta imediata a um pedido e fecho de uma tarefa."""
        if self.vivo:
            self.ondas = [*self.ondas[-3:], (time.monotonic(), c, forte)]
            self.relogio.setInterval(33)

    def celebrar(self):
        """O ponto alto: tarefa concluída."""
        self.vel += 3.2 if self.vivo else 0
        for i, c in enumerate((CIANO, GELO, AMBAR)):
            QTimer.singleShot(i * 130, lambda c=c: self.onda(c, 1.6))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.vel -= 2.2 if self.vivo else 0
            self.tocado.emit()

    def ouvir(self, nivel):
        self.nivel = max(self.nivel, nivel)

    def _passo(self):
        if not self.isVisible() or self.window().isMinimized():
            return
        agora = time.monotonic()
        dt, self.antes = min(0.1, agora - self.antes), agora
        c, giro, agita, brilho = self.RITMO[self.estado]
        k = min(1.0, dt * 5)
        self.cor += (np.array(QColor(c).getRgbF()[:3]) - self.cor) * k
        self.giro += (giro - self.giro) * k
        self.agita += (agita - self.agita) * k
        self.brilho += (brilho - self.brilho) * k
        alvo = self.nivel
        if self.estado == "falando":  # a voz do Windows não informa o volume: ritmo de fala
            alvo = 0.25 + 0.3 * abs(math.sin(agora * 7.1) * math.sin(agora * 2.3))
        self.energia += (alvo - self.energia) * min(1.0, dt * (14 if alvo > self.energia else 5))
        self.nivel *= max(0.0, 1 - dt * 9)
        for _ in range(3):  # mola amortecida; pode ser interrompida a qualquer momento sem dar salto
            self.vel += (-190 * (self.mola - 1) - 13 * self.vel) * dt / 3
            self.mola += self.vel * dt / 3
        self.mola = max(0.8, min(1.25, self.mola))
        self.ondas = [o for o in self.ondas if agora - o[0] < 1.1]
        self.som = np.roll(self.som, 1)
        self.som[0] = self.energia
        self.fase += dt * (0.8 + self.giro)
        self.volta += dt * self.giro
        if agora - self.nasceu > 3 and self.estado in ("parada", "sempre", "sem_voz") and not self.ondas and self.relogio.interval() < 60:
            self.relogio.setInterval(62)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        larg, alt = self.width(), self.height()
        p.translate(larg / 2, alt / 2)
        R = min(larg, alt) / 2 - 4
        ab = min(1.0, (time.monotonic() - self.nasceu) / 1.8)  # abertura: os anéis se montam
        ab = 1 - (1 - ab) ** 3
        base = QColor.fromRgbF(*np.clip(self.cor, 0, 1))
        b, en, v = self.brilho * ab, self.energia, self.volta

        g = QRadialGradient(0, 0, R * 0.92)
        g.setColorAt(0, cor(base, 0.30 * b + 0.25 * en))
        g.setColorAt(0.45, cor(base, 0.10 * b + 0.06 * en))
        g.setColorAt(1, cor(base, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(0, 0), R, R)
        p.setBrush(Qt.BrushStyle.NoBrush)

        for t0, c, forte in self.ondas:
            k = (time.monotonic() - t0) / 1.1
            r = R * (0.3 + 0.7 * (1 - (1 - k) ** 3))
            p.setPen(QPen(cor(c, 0.75 * (1 - k) ** 2), 1 + 5 * forte * (1 - k)))
            p.drawEllipse(QPointF(0, 0), r, r)

        # escala externa
        finos, fortes = [], []
        for i in range(int(120 * ab)):
            a = math.radians(i * 3) + v * 0.10
            s, c = math.sin(a), math.cos(a)
            longo = i % 10 == 0
            (fortes if longo else finos).append(QLineF(c * R * (0.925 if longo else 0.95), s * R * (0.925 if longo else 0.95), c * R * 0.97, s * R * 0.97))
        p.setPen(QPen(cor(base, 0.35 * b), 1))
        p.drawLines(finos)
        p.setPen(QPen(cor(base, 0.85 * b), 2))
        p.drawLines(fortes)

        # anéis em segmentos, cada um no seu sentido
        def anel(raio, arcos, giro, larg_, alfa, c_=base):
            pen = QPen(cor(c_, alfa * b), larg_)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            q = QRectF(-R * raio, -R * raio, 2 * R * raio, 2 * R * raio)
            for ini, tam in arcos:
                p.drawArc(q, int((ini + math.degrees(giro)) * 16), int(tam * ab * 16))

        anel(0.875, ((0, 360),), 0, 1, 0.22)
        anel(0.875, ((10, 62), (130, 24), (200, 90)), v * 0.42, 3, 0.85)
        anel(0.825, ((0, 40), (52, 8), (66, 8), (180, 40), (232, 8), (246, 8)), -v * 0.6, max(5, R * 0.028), 0.30)
        anel(0.775, ((0, 360),), 0, 1, 0.16)
        anel(0.775, ((300, 34), (96, 14)), v * 0.95, 2, 0.95, QColor(AMBAR))
        anel(0.52, ((20, 130), (200, 130)), -v * 0.9, 1.5, 0.5)

        if self.estado in ("ouvindo", "pensando"):  # varredura
            cg = QConicalGradient(0, 0, -math.degrees(v * 2.2) % 360)
            cg.setColorAt(0, cor(base, 0.34 * b))
            cg.setColorAt(0.16, cor(base, 0))
            cg.setColorAt(1, cor(base, 0))
            fatia = QPainterPath()
            fatia.addEllipse(QPointF(0, 0), R * 0.77, R * 0.77)
            furo = QPainterPath()
            furo.addEllipse(QPointF(0, 0), R * 0.53, R * 0.53)
            p.fillPath(fatia.subtracted(furo), QBrush(cg))

        # voz em volta do núcleo
        linhas, n = [], self.RAIOS
        for i in range(n):
            a = 2 * math.pi * i / n - math.pi / 2
            h = 0.012 + 0.17 * float(self.som[min(i, n - 1 - i)]) + 0.008 * (1 + math.sin(i * 0.7 + self.fase * 2))
            s, c = math.sin(a), math.cos(a)
            linhas.append(QLineF(c * R * 0.565, s * R * 0.565, c * R * (0.565 + h * ab), s * R * (0.565 + h * ab)))
        pen = QPen(cor(base, 0.8 * b), max(2.0, R * 0.012))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLines(linhas)

        # esfera de partículas
        q, f = self.pts, self.fase
        onda = np.sin(q[:, 0] * 3.1 + f) * np.sin(q[:, 1] * 2.7 - f * 0.8) + 0.5 * np.sin(q[:, 2] * 5.3 + f * 1.4)
        q = q * (1 + (self.agita + 0.22 * en) * onda)[:, None]
        ca, sa, ci, si = math.cos(v), math.sin(v), math.cos(0.42), math.sin(0.42)
        x, z = q[:, 0] * ca + q[:, 2] * sa, q[:, 2] * ca - q[:, 0] * sa
        y, z = q[:, 1] * ci - z * si, q[:, 1] * si + z * ci
        esc = R * (0.40 + 0.05 * en) * ab * self.mola / (1 - 0.22 * z)
        estica = 1 + max(-0.10, min(0.10, self.vel * 0.035))  # comprime e estica sem mudar o volume
        px, py = (x * esc / estica).tolist(), (y * esc * estica).tolist()
        p.setPen(QPen(cor(base, 0.20 * b + 0.15 * en), 1))
        p.drawLines([QLineF(px[i], py[i], px[j], py[j]) for i, j in self.pares.tolist() if z[i] > -0.35])
        faixa = np.clip(((z + 1) * 2).astype(int), 0, 3)
        for k, (alfa, tam) in enumerate(((0.22, 1.4), (0.42, 1.8), (0.75, 2.4), (1.0, 3.1))):
            pen = QPen(cor(base if k < 3 else QColor(GELO), alfa * b), tam * max(1.0, R / 230))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawPoints(QPolygonF([QPointF(px[i], py[i]) for i in np.flatnonzero(faixa == k).tolist()]))

        r = R * (0.13 + 0.07 * en + 0.008 * math.sin(f * 1.6)) * ab + 0.1
        g = QRadialGradient(0, 0, r * 2)
        g.setColorAt(0, cor(GELO, 0.95 * b))
        g.setColorAt(0.28, cor(base, 0.62 * b))
        g.setColorAt(1, cor(base, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(0, 0), r * 2, r * 2)
        p.end()


class Painel(QFrame):
    """Placa translúcida com canto cortado e marcas de mira."""

    def __init__(self, titulo, pai=None):
        super().__init__(pai)
        self.titulo, self.selo = titulo, ""
        self.dentro = QVBoxLayout(self)
        self.dentro.setContentsMargins(18, 44, 16, 14)
        self.dentro.setSpacing(8)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, k = self.width() - 1, self.height() - 1, 16
        forma = QPolygonF([QPointF(0.5, 0.5), QPointF(w - k, 0.5), QPointF(w, k), QPointF(w, h), QPointF(k, h), QPointF(0.5, h - k)])
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, QColor(26, 84, 110, 118))
        g.setColorAt(0.35, QColor(10, 40, 56, 112))
        g.setColorAt(1, QColor(4, 16, 25, 128))
        p.setBrush(QBrush(g))
        p.setPen(QPen(cor(CIANO, 0.24), 1))
        p.drawPolygon(forma)
        brilho = QLinearGradient(0, 0, w, 0)  # reflexo de vidro na borda de cima
        brilho.setColorAt(0, cor(GELO, 0.0))
        brilho.setColorAt(0.5, cor(GELO, 0.34))
        brilho.setColorAt(1, cor(GELO, 0.0))
        p.setPen(QPen(QBrush(brilho), 1))
        p.drawLine(QPointF(44, 1), QPointF(w - k, 1))
        p.setPen(QPen(cor(CIANO, 0.95), 2))
        p.drawPolyline(QPolygonF([QPointF(1, 26), QPointF(1, 1), QPointF(42, 1)]))
        p.drawPolyline(QPolygonF([QPointF(w, h - 26), QPointF(w, h), QPointF(w - 42, h)]))
        p.setPen(QColor(GELO))
        p.setFont(fonte(15, TITULO, QFont.Weight.DemiBold, 0.6))
        p.drawText(18, 28, self.titulo)
        if self.selo:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.selo))
            p.drawEllipse(QPointF(w - 14, 23.5), 3.5, 3.5)
        x = 18 + QFontMetrics(p.font()).horizontalAdvance(self.titulo) + 12
        p.setPen(QPen(cor(CIANO, 0.22), 1))
        p.drawLine(QPointF(x, 23.5), QPointF(w - 24, 23.5))
        p.end()


class Medidores(QWidget):
    """Arcos de memória, processador e bateria, com o histórico recente do processador."""

    def __init__(self, pai=None):
        super().__init__(pai)
        self.itens, self.hist = [], []
        self.setFixedHeight(148)

    def atualizar(self, itens, cpu):
        self.itens, self.hist = itens, (self.hist + [cpu])[-48:]
        self.setAccessibleName(", ".join(f"{n} {v}%" for n, v in itens))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        n = max(1, len(self.itens))
        d = min(76, w // n - 14)
        for i, (nome, v) in enumerate(self.itens):
            cx = w * (2 * i + 1) / (2 * n)
            q = QRectF(cx - d / 2, 4, d, d)
            alerta = v <= 20 if nome == "Bateria" else v >= 85
            c = QColor(CORAL if alerta else CIANO)
            p.setPen(reta(cor(CIANO, 0.15), 6))
            p.drawArc(q, 225 * 16, -270 * 16)
            p.setPen(reta(c, 6))
            p.drawArc(q, 225 * 16, int(-270 * 16 * v / 100))
            p.setPen(QColor(GELO))
            p.setFont(fonte(19, TITULO))
            p.drawText(q, Qt.AlignmentFlag.AlignCenter, f"{v}")
            p.setPen(QColor(FRACO))
            p.setFont(fonte(12))
            p.drawText(QRectF(cx - w / (2 * n), d - 2, w / n, 20), Qt.AlignmentFlag.AlignCenter, nome + " %")
        if len(self.hist) > 1:
            topo, h = 104, 38
            pts = [QPointF(w - (len(self.hist) - 1 - i) * w / 47, topo + h - h * v / 100) for i, v in enumerate(self.hist)]
            area = QPainterPath(QPointF(pts[0].x(), topo + h))
            for q in pts:
                area.lineTo(q)
            area.lineTo(pts[-1].x(), topo + h)
            g = QLinearGradient(0, topo, 0, topo + h)
            g.setColorAt(0, cor(CIANO, 0.35))
            g.setColorAt(1, cor(CIANO, 0.02))
            p.fillPath(area, QBrush(g))
            p.setPen(QPen(QColor(CIANO), 1.5))
            p.drawPolyline(QPolygonF(pts))
        p.end()


class Botao(QPushButton):
    def __init__(self, texto, acao, tipo="", dica=""):
        super().__init__(texto)
        self.clicked.connect(lambda *_: acao())
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setProperty("tipo", tipo)
        self.setAccessibleName(dica or texto)
        self._toque, self._quando, self._vivo = None, 0.0, anima()
        self._t = QTimer(self)
        self._t.timeout.connect(self._passo)
        if dica:
            self.setToolTip(dica)


    def mousePressEvent(self, e):
        if self._vivo:
            self._toque, self._quando = e.position(), time.monotonic()
            self._t.start(16)
        super().mousePressEvent(e)

    def _passo(self):
        if time.monotonic() - self._quando > 0.45:
            self._toque = None
            self._t.stop()
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._toque:  # a resposta nasce de onde o dedo tocou
            k = min(1.0, (time.monotonic() - self._quando) / 0.45)
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setClipRect(self.rect())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(cor(GELO, 0.38 * (1 - k)))
            r = self.width() * (1 - (1 - k) ** 3)
            p.drawEllipse(self._toque, r, r)
            p.end()


def entrar(itens, atraso=90):
    """Entrada em cascata, uma vez por abertura. No fim, tira o efeito para não pesar."""
    if not anima():
        return
    for i, w in enumerate(itens):
        ef = QGraphicsOpacityEffect(w)
        ef.setOpacity(0.0)
        w.setGraphicsEffect(ef)
        a = QPropertyAnimation(ef, b"opacity", w)
        a.setDuration(420)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.finished.connect(lambda w=w: w.setGraphicsEffect(None))
        QTimer.singleShot(150 + i * atraso, a.start)


class Chave(QPushButton):
    """Interruptor desenhado."""

    def __init__(self, texto, acao):
        super().__init__(texto)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(34)
        self.clicked.connect(lambda *_: acao())
        self._pos = 0.0
        self._t = QTimer(self)
        self._t.timeout.connect(self._passo)
        self.toggled.connect(lambda _s: self._t.start(16))

    def _passo(self):
        alvo = 1.0 if self.isChecked() else 0.0
        self._pos += (alvo - self._pos) * 0.28
        if abs(alvo - self._pos) < 0.01:
            self._pos = alvo
            self._t.stop()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        lig, w, h = self.isChecked(), self.width(), self.height()
        p.setPen(QColor(GELO))
        p.setFont(fonte(14))
        p.drawText(QRectF(0, 0, w - 60, h), Qt.AlignmentFlag.AlignVCenter, self.text())
        q = QRectF(w - 48, h / 2 - 11, 46, 22)
        p.setPen(QPen(QColor(GELO) if self.hasFocus() else cor(CIANO, 1 if lig else 0.4), 1.4))
        p.setBrush(cor(CIANO, 0.35 if lig else 0.06))
        p.drawRoundedRect(q, 11, 11)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(GELO) if lig else cor(CIANO, 0.55))
        p.drawEllipse(QPointF(q.left() + 11 + (q.width() - 22) * suave(self._pos), q.center().y()), 7, 7)
        p.end()


def pintar_fundo(w, h):
    """Fundo pronto em imagem: refeito só quando a janela muda de tamanho."""
    pm = QPixmap(max(1, w), max(1, h))
    pm.fill(QColor(FUNDO))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QRadialGradient(w / 2, h * 0.46, max(w, h) * 0.62)
    g.setColorAt(0, QColor("#0b2c3d"))
    g.setColorAt(0.5, QColor("#061620"))
    g.setColorAt(1, QColor(FUNDO))
    p.fillRect(0, 0, w, h, QBrush(g))
    lado, passo_y = 22, 22 * 1.5
    p.setPen(QPen(cor(CIANO, 0.055), 1))
    for lin in range(int(h / passo_y) + 2):  # malha hexagonal
        for col in range(int(w / (lado * 1.732)) + 2):
            cx = col * lado * 1.732 + (lado * 0.866 if lin % 2 else 0)
            cy = lin * passo_y
            v = [QPointF(cx + lado * math.sin(math.radians(60 * k)), cy + lado * math.cos(math.radians(60 * k))) for k in range(4)]
            p.drawPolyline(QPolygonF(v))
    p.setPen(QPen(cor(CIANO, 0.30), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(0.5, 0.5, w - 1, h - 1))
    p.end()
    return pm


ESTILO = f"""
* {{ font-family: '{CORPO}'; font-size: 14px; color: {GELO}; outline: 0; }}
QToolTip {{ background: #08202c; color: {GELO}; border: 1px solid #1f6f8c; padding: 4px; }}
QTextBrowser {{ background: transparent; border: 0; selection-background-color: #1a6d8c; }}
QLineEdit {{ background: rgba(8,34,47,200); border: 1px solid rgba(56,208,255,90); padding: 9px 12px; selection-background-color: #1a6d8c; }}
QLineEdit:focus {{ border: 1px solid {CIANO}; }}
QPushButton {{ background: rgba(20,74,98,120); border: 1px solid rgba(56,208,255,90); padding: 8px 14px; }}
QPushButton:hover {{ background: rgba(56,208,255,70); }}
QPushButton:focus {{ border: 1px solid {GELO}; }}
QPushButton:disabled {{ color: #55717c; border-color: rgba(56,208,255,40); }}
QPushButton[tipo="forte"] {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #7fe3ff, stop:1 #1fb6ea); font-size: 15px; color: #02212c; font-weight: 600; border: 1px solid {CIANO}; }}
QPushButton[tipo="forte"]:hover {{ background: #8be5ff; }}
QPushButton[tipo="forte"]:disabled {{ background: rgba(56,208,255,50); color: #7fa6b5; border-color: transparent; }}
QPushButton[tipo="parar"] {{ background: {AMBAR}; color: #2b1800; font-weight: 600; border: 1px solid {AMBAR}; }}
QPushButton[tipo="janela"] {{ background: transparent; border: 0; padding: 4px 10px; font-size: 16px; color: {FRACO}; }}
QPushButton[tipo="janela"]:hover {{ background: rgba(56,208,255,50); color: {GELO}; }}
QPushButton[tipo="sugestao"] {{ background: rgba(10,40,54,120); border: 1px solid rgba(56,208,255,55); padding: 5px 12px; color: #b5d6e2; font-size: 13px; }}
QPushButton[tipo="sugestao"]:hover {{ background: rgba(56,208,255,60); color: {GELO}; }}
QPushButton[tipo="link"] {{ background: transparent; border: 0; color: {CIANO}; padding: 2px 0; text-align: left; }}
QPushButton[tipo="link"]:hover {{ color: {GELO}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: rgba(56,208,255,90); min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; height: 0; }}
QSpinBox {{ background: rgba(8,34,47,200); border: 1px solid rgba(56,208,255,90); padding: 8px 12px; }}
QSpinBox:focus {{ border-color: {CIANO}; }}
QComboBox {{ background: rgba(8,34,47,200); border: 1px solid rgba(56,208,255,90); padding: 8px 12px; }}
QComboBox:focus {{ border-color: {CIANO}; }}
QComboBox::drop-down {{ border: 0; width: 26px; }}
QComboBox QAbstractItemView {{ background: #08202c; border: 1px solid #1f6f8c; selection-background-color: #1a6d8c; }}
QTabWidget::pane {{ border: 1px solid rgba(56,208,255,70); }}
QTabBar::tab {{ background: transparent; color: {FRACO}; padding: 9px 18px; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {GELO}; border-bottom: 2px solid {CIANO}; }}
QTabBar::tab:hover, QTabBar::tab:focus {{ color: {CIANO}; }}
QDialog {{ background: #06151e; }}
QMenu {{ background: #08202c; border: 1px solid #1f6f8c; }} QMenu::item {{ padding: 7px 22px; }} QMenu::item:selected {{ background: #1a6d8c; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {CIANO}; background: #08202c; }}
QCheckBox::indicator:checked {{ background: {CIANO}; }}
"""
