"""Autoteste silencioso da EDITH: não toca som, não abre programas e não muda o volume. Resultado em dados/diagnostico.txt."""
import json
import queue
import tempfile
import time
import traceback
import wave
from pathlib import Path

import acoes
import cerebro
import entender
import guarda
import voz

guarda.DADOS.mkdir(exist_ok=True)
SAIDA = guarda.DADOS / "diagnostico.txt"
SAIDA.write_text("", encoding="utf-8")


def diga(t):
    with SAIDA.open("a", encoding="utf-8") as f:
        f.write(t + "\n")


def teste(nome):
    def dec(f):
        ini = time.time()
        try:
            diga(f"[OK] {nome}: {f()} ({time.time() - ini:.1f}s)")
        except Exception:
            diga(f"[X] {nome}: {traceback.format_exc()[-700:]}")
    return dec


FRASES = """edith|edith que horas são|que horas são|aumenta o volume|volume em quarenta|abra a calculadora|abra o bloco de notas|abra o spotify|
abra o chrome|abra o whatsapp|abra o youtube|próxima música|pausa a música|me lembre em vinte minutos de estudar|como está o computador|
abra a pasta downloads|meus projetos|desligar o computador|sim|não|pesquise receita de bolo de cenoura|quem descobriu o brasil|
qual é a capital da frança|me explica o que é um buraco negro""".replace("\n", "").split("|")


@teste("microfone padrão")
def _():
    import numpy as np
    import sounddevice as sd
    d = sd.query_devices(None, "input")
    taxa = int(d["default_samplerate"])
    a = sd.rec(taxa, samplerate=taxa, channels=1, dtype="int16", blocking=True)
    return f"{d['name']}, {taxa} Hz, ruído {float(np.sqrt(np.mean(a.astype('float32') ** 2))):.0f}; lista: {voz.microfones()}"


@teste("vozes do Windows")
def _():
    import win32com.client
    s = win32com.client.Dispatch("SAPI.SpVoice")
    return f"português: {[v.GetDescription() for v in s.GetVoices('Language=416')]}; todas: {len(s.GetVoices())}"


@teste("volume (só leitura)")
def _():
    return f"{acoes._com_volume(lambda v: v.GetMasterVolumeLevelScalar()) * 100:.0f}%"


@teste("Menu Iniciar")
def _():
    acoes.carregar_programas()
    p = list(acoes._programas)
    return f"{len(p)} programas; " + ", ".join(f"{n}={entender.mais_parecido(acoes._apelido(n), p)}" for n in ("spotify", "chrome", "vs code", "whatsapp", "excel"))


@teste("projetos")
def _():
    return f"{sorted(acoes.projetos())}; VS Code: {bool(acoes._vscode())}"


@teste("cofre de credenciais")
def _():
    antigo, tinha = guarda._ALVO, bool(guarda.ler_chave())
    guarda._ALVO = "EDITH/autoteste"
    try:
        guarda.salvar_chave("nvapi-teste")
        ok = guarda.ler_chave() == "nvapi-teste"
        guarda.salvar_chave("")
        assert ok and not guarda.ler_chave()
    finally:
        guarda._ALVO = antigo
    return f"guarda e apaga certo; chave já guardada: {tinha}"


@teste("respostas")
def _():
    c = cerebro.Cerebro()
    return " | ".join(c.tratar(t) for t in ("que horas são", "que dia é hoje", "como está o computador", "meus projetos"))


@teste("ouvido")
def _():
    import vosk
    import win32com.client
    vosk.SetLogLevel(-1)
    ini = time.time()
    m = vosk.Model(str(next(p for p in voz.MODELOS if p.is_dir())))
    diga(f"  modelo carregado em {time.time() - ini:.1f}s")
    s = win32com.client.Dispatch("SAPI.SpVoice")
    pt = list(s.GetVoices("Language=416"))
    if not pt:
        return "sem voz em português no Windows; não dá para testar com gravação"
    s.Voice = pt[0]
    certos, taxa = 0, 16000
    gram = json.dumps(voz.frases_conhecidas(m), ensure_ascii=False)
    arq = Path(tempfile.gettempdir()) / "edith-autoteste.wav"
    for f in FRASES:
        fluxo = win32com.client.Dispatch("SAPI.SpFileStream")
        fluxo.Format.Type = 18  # 16 kHz, 16 bits, mono
        fluxo.Open(str(arq), 3)
        s.AudioOutputStream = fluxo
        s.Speak(f, 16)
        fluxo.Close()
        with wave.open(str(arq)) as w:
            som = b"\0" * taxa + w.readframes(w.getnframes()) + b"\0" * (taxa * 3)
        q = queue.Queue()
        for i in range(0, len(som), taxa // 5):
            q.put(som[i:i + taxa // 5])
        ev, o = [], voz.Ouvido.__new__(voz.Ouvido)
        o.modo, o.surdo, o.ESPERA, o.avisar = "uma", lambda: False, 3, lambda t, v: ev.append((t, v))
        certo = vosk.KaldiRecognizer(m, taxa, gram)
        certo.SetWords(True)
        ini = time.time()
        try:
            o.processar(vosk.KaldiRecognizer(m, taxa), q, certo, taxa)
        except OSError:
            pass
        ouviu = next((v for t, v in ev if t == "frase"), "")
        igual = entender.interpretar(ouviu) == entender.interpretar(f) if entender.interpretar(f) and "lembre" not in f else \
            entender.normalizar(ouviu) == entender.normalizar(f)
        certos += igual
        diga(f"  {'certo ' if igual else 'ERRADO'} {f!r} -> {ouviu!r} {entender.interpretar(ouviu)} em {time.time() - ini:.1f}s")
    arq.unlink(missing_ok=True)
    return f"{certos} de {len(FRASES)} iguais"


diga("FIM")
