"""Ouvir (Vosk, no próprio computador) e falar (vozes do Windows)."""
import json
import logging
import queue
import threading
import time
from pathlib import Path

import numpy as np

import acoes
import entender
import guarda
import transcricao

log = logging.getLogger("edith")
MODELOS = [guarda.AQUI.parent / "models" / "vosk-model-small-pt-0.3", guarda.AQUI / "models" / "vosk-model-small-pt-0.3"]


class Fala:
    """Fala numa thread própria. `falando` fica ligado enquanto sai som, para o microfone ignorar a própria EDITH."""

    def __init__(self):
        self.fila, self.falando, self.vozes = queue.Queue(), threading.Event(), []
        self._parar = threading.Event()
        threading.Thread(target=self._rodar, daemon=True).start()

    def dizer(self, texto):
        if texto and guarda.config()["falar_respostas"]:
            self.falando.set()
            self.fila.put(texto)

    def calar(self):
        while not self.fila.empty():
            try:
                self.fila.get_nowait()
            except queue.Empty:
                break
        self._parar.set()

    def _rodar(self):
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            sapi = win32com.client.Dispatch("SAPI.SpVoice")
            todas = {v.GetDescription(): v for v in sapi.GetVoices()}
            pt = {v.GetDescription() for v in sapi.GetVoices("Language=416")}
            self.vozes = sorted(todas, key=lambda n: (n not in pt, n))
        except Exception:
            log.exception("voz do Windows")
            sapi = None
        while True:
            texto = self.fila.get()
            self._parar.clear()
            try:
                if sapi:
                    c = guarda.config()
                    escolhida = c["voz"] if c["voz"] in todas else next(iter(self.vozes), None)
                    if escolhida:
                        sapi.Voice = todas[escolhida]
                    sapi.Rate = int(c["velocidade"])
                    sapi.Speak(texto, 1 | 16)  # sem esperar; texto puro, nunca XML
                    while not sapi.WaitUntilDone(80):
                        if self._parar.is_set():
                            sapi.Speak("", 1 | 2)
                            break
            except Exception:
                log.exception("falar")
            if self.fila.empty():
                time.sleep(0.25)  # deixa o eco da sala acabar
                if self.fila.empty():
                    self.falando.clear()


def microfones():
    """Nomes dos microfones, sem repetir o mesmo aparelho em cada sistema de som do Windows."""
    import sounddevice as sd
    api = sd.query_hostapis(sd.default.hostapi)["name"] if sd.default.hostapi >= 0 else None
    nomes = [d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0
             and (api is None or sd.query_hostapis(d["hostapi"])["name"] == api)]
    return list(dict.fromkeys(nomes))


COMANDOS = """edith|oi edith|sim|não|pode|confirmo|cancela|ajuda|que horas são|que dia é hoje|aumenta o volume|aumente o volume|abaixa o volume|
abaixe o volume|volume no máximo|desliga o som|liga o som|pausa a música|continua a música|toca a música|próxima música|música anterior|
meus lembretes|apaga os lembretes|minhas notas|como está o computador|bloquear o computador|desligar o computador|reiniciar o computador|
cancelar desligamento|mostrar área de trabalho|meus projetos|pare de ouvir|silêncio|encerrar assistente|abra o navegador|abra a calculadora|
abra o bloco de notas|abra o painel de controle|abra o explorador de arquivos|abra as configurações|abra o youtube|abra o google|abra o whats|
abra o esporte pai|feche o esporte pai|feche a calculadora|feche o bloco de notas|abra a pasta downloads|abra a pasta documentos|
o que tenho hoje|o que tenho amanhã|minha agenda|resumo do dia|como está o tempo|cadastrar meu rosto|cadastrar minha voz|ligar sentinela|desligar sentinela|cancelar tarefa|abra a pasta imagens|abra a pasta vídeos|abra a pasta músicas"""


def frases_conhecidas(modelo):
    """Frases do segundo passe: comandos fixos, volumes, lembretes, projetos e atalhos, só com palavras que o modelo conhece."""
    dez = "dez vinte trinta quarenta cinquenta sessenta setenta oitenta noventa cem".split()
    frases = [f.strip() for f in COMANDOS.replace("\n", "").split("|")]
    frases += [f"volume {n}" for n in dez] + [f"volume em {n}" for n in dez]
    frases += [f"me lembre em {n} minutos" for n in ["cinco", "quinze", *dez]]
    for soa in ("os patos", "os patos vai", "o esporte fi", "o esporte pai", "o cromo", "o ótimo zape", "o atos zape", "o zape", "o visual estúdio",
                "o visual estúdio code", "o vê esse code", "o excel", "o edge", "o discorde", "o navegador", "a calculadora"):
        frases += [f"{v} {soa}" for v in ("abra", "abre", "feche", "fecha")]
    frases += [f"{v} a pasta {n}" for v in ("abra", "abre") for n in ("downloads", "documentos", "imagens", "vídeos", "músicas")]
    frases += ["abra o projeto " + p.lower().replace("_", " ").replace("-", " ") for p in acoes.projetos()]
    frases += list(guarda.config()["atalhos"])
    boas = [f for f in dict.fromkeys(frases) if f and all(modelo.vosk_model_find_word(w) >= 0 for w in f.split())]
    return boas + ["edith " + f for f in boas if not f.endswith("edith")] + ["[unk]"]


def eh_comando(texto):
    dito = entender.separar_ativacao(texto)
    pedido = texto if dito is None else dito
    lido = entender.interpretar(pedido)
    if lido and lido[0] in ("abrir", "fechar") and not acoes.conhece(lido[1]["nome"]):
        lido = None  # "abra o a": falta entender o nome
    return dito == "" or bool(lido) or entender.sim_ou_nao(pedido) is not None \
        or entender.normalizar(pedido) in guarda.config()["atalhos"]


class Ouvido:
    """Modos: 'desligado', 'uma' (um pedido e desliga) e 'sempre'. Avisa por ao_evento(tipo, valor)."""
    CONVERSA = staticmethod(lambda texto: True)  # a janela decide se a frase era para a EDITH (e pode ir para a transcrição precisa)
    ESPERA = 8  # segundos sem voz até desistir no modo 'uma'

    def __init__(self, ao_evento, surdo):
        self.avisar, self.surdo = ao_evento, surdo  # surdo(): True enquanto a EDITH fala
        self.modo, self.modelo, self.falante, self.vetor = "desligado", None, None, None
        self._mudou = threading.Event()
        threading.Thread(target=self._rodar, daemon=True).start()

    def mudar(self, modo):
        self.modo = modo
        self._mudou.set()

    def _rodar(self):
        try:
            import vosk
            vosk.SetLogLevel(-1)
            pasta = next((p for p in MODELOS if p.is_dir()), None)
            if not pasta:
                raise FileNotFoundError("modelo de voz")
            self.modelo = vosk.Model(str(pasta))
            pasta_voz = MODELOS[0].parent / "vosk-model-spk-0.4"
            if pasta_voz.is_dir():
                self.falante = vosk.SpkModel(str(pasta_voz))
            self.avisar("pronto", None)
        except Exception:
            log.exception("modelo de voz")
            self.avisar("erro", "Não consegui carregar o reconhecimento de voz. Você ainda pode digitar.")
            return
        while True:
            self._mudou.wait()
            self._mudou.clear()
            if self.modo == "desligado":
                continue
            try:
                self._escutar(vosk.KaldiRecognizer)
            except Exception:
                log.exception("microfone")
                self.modo = "desligado"
                self.avisar("erro", "Não consegui usar o microfone. Confira se ele está ligado e escolhido nos ajustes.")
            self.avisar("nivel", 0.0)
            self.avisar("modo", self.modo)

    def _escutar(self, Reconhecedor):
        import sounddevice as sd
        nome = guarda.config()["microfone"]
        aparelho = None
        if nome:
            aparelho = next((i for i, d in enumerate(sd.query_devices()) if d["name"] == nome and d["max_input_channels"] > 0), None)
        taxa = int(sd.query_devices(aparelho, "input")["default_samplerate"])
        audio = queue.Queue(maxsize=200)

        def chegou(dados, _n, _t, _s):
            try:
                audio.put_nowait(bytes(dados))
            except queue.Full:
                pass

        with sd.RawInputStream(samplerate=taxa, blocksize=taxa // 10, device=aparelho, dtype="int16", channels=1, callback=chegou):
            self.avisar("modo", self.modo)
            certo = Reconhecedor(self.modelo, taxa, json.dumps(frases_conhecidas(self.modelo), ensure_ascii=False))
            certo.SetWords(True)
            livre = Reconhecedor(self.modelo, taxa)
            if self.falante:
                livre.SetSpkModel(self.falante)
            self.processar(livre, audio, certo, taxa)

    @staticmethod
    def _pausa(parcial):
        """Quanto silêncio encerra a frase: pouco num comando completo, mais quando a pessoa pode estar pensando."""
        pedido = entender.interpretar(parcial)
        aberto = pedido and pedido[0] in ("lembrete", "anotar", "google", "youtube", "ensinar", "projeto", "musica", "agendar", "desmarcar")
        return 0.7 if eh_comando(parcial) and not aberto else 1.3

    def _segundo_passe(self, certo, blocos):
        """Ouve de novo a mesma frase, agora só entre comandos conhecidos. '' se não tiver certeza."""
        certo.Reset()
        certo.AcceptWaveform(b"".join(blocos))
        r = json.loads(certo.FinalResult())
        texto = r.get("text", "")
        firme = min((w["conf"] for w in r.get("result", [])), default=0) >= 0.7
        return texto if firme and "[unk]" not in texto and eh_comando(texto) else ""

    def processar(self, rec, audio, certo=None, taxa=16000):
        """Lê blocos de áudio até o modo ser desligado. Separado do microfone para poder ser testado com gravações."""
        inicio, parcial, estava_surdo = time.monotonic(), "", False
        blocos, altos = [], 0  # a frase atual, para o segundo passe
        ruido, ganho = 60.0, 1.0  # aprende o silêncio da sala e o volume do microfone
        quieto, pico = 0.0, 0.0  # segundos de silêncio depois da fala; som mais alto da frase
        while self.modo != "desligado":
            try:
                bloco = audio.get(timeout=1)
            except queue.Empty:
                if time.monotonic() - inicio > self.ESPERA and self.modo == "uma":
                    raise OSError("o microfone não mandou som")
                continue
            if self.surdo():
                if not estava_surdo:
                    rec.Reset()
                    self.avisar("nivel", 0.0)
                estava_surdo, inicio, parcial, blocos, altos = True, time.monotonic(), "", [], 0
                continue
            estava_surdo = False
            som = np.frombuffer(bloco, dtype=np.int16).astype(np.float32)
            forca = float(np.sqrt(np.mean(som ** 2)))
            # o piso de ruído desce rápido e sobe devagar: microfone baixo ou sala barulhenta não picotam mais a fala
            ruido = max(4.0, min(forca, ruido * 1.01) if forca > ruido else ruido * 0.6 + forca * 0.4)
            limiar = max(18.0, ruido * 2.6)
            fala = forca > limiar
            if fala:
                ganho += (max(1.0, min(14.0, 2200 / forca)) - ganho) * 0.15
            self.avisar("nivel", min(1.0, forca * ganho / 4000) if fala else 0.0)
            cheio = np.clip(som * ganho, -32000, 32000).astype(np.int16).tobytes() if ganho > 1.15 else bloco
            blocos = [*blocos[-199:], cheio]  # no máximo 20 segundos
            altos += fala
            if not altos:
                blocos = blocos[-8:]  # silêncio antes da fala não interessa
            pico = max(pico, forca)
            quieto = quieto + len(som) / taxa if forca < max(limiar, pico * 0.10) else 0.0
            acabou = rec.AcceptWaveform(cheio)
            if acabou or (parcial and quieto >= self._pausa(parcial)):
                r = json.loads(rec.Result() if acabou else rec.FinalResult())
                texto, self.vetor = r.get("text", "").strip(), r.get("spk") if r.get("spk_frames", 0) >= 60 else None
                if not acabou:
                    rec.Reset()
                quieto, pico = 0.0, 0.0
                parcial = ""
                if certo and altos >= 3 and not eh_comando(texto) and len(blocos) <= 70:
                    texto = self._segundo_passe(certo, blocos) or texto
                if altos >= 3 and transcricao.ligada() and self.CONVERSA(texto):
                    chamou = entender.separar_ativacao(texto) is not None
                    exato = transcricao.transcrever(b"".join(blocos), taxa, ", ".join(list(acoes.projetos())[:12]))
                    if exato:
                        texto = "Edith, " + exato if chamou and entender.separar_ativacao(exato) is None else exato
                falou, blocos, altos = altos >= 3, [], 0
                if not texto and falou and self.modo == "uma":
                    self.modo = "desligado"
                    self.avisar("nao_entendi", None)
                elif texto:
                    if self.modo == "uma":
                        self.modo = "desligado"
                    self.avisar("frase", texto)
                    inicio = time.monotonic()
            else:
                novo = json.loads(rec.PartialResult()).get("partial", "")
                if novo != parcial:
                    parcial, inicio = novo, time.monotonic()
                    self.avisar("parcial", novo)
            if self.modo == "uma" and time.monotonic() - inicio > self.ESPERA:
                self.modo = "desligado"
                self.avisar("silencio", None)
