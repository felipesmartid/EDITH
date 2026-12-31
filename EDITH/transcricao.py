"""Transcrição de alta precisão (Whisper, pela Groq). Opcional: só com a sua chave, e só o áudio do pedido feito à EDITH sai do computador."""
import io
import logging
import wave

import numpy as np
import requests

import guarda

log = logging.getLogger("edith")


class ErroChave(Exception):
    pass


def ligada():
    return bool(guarda.ler_chave("escuta"))


def _wav(bruto, taxa):
    som = np.frombuffer(bruto, dtype=np.int16).astype(np.float32)
    pico = float(np.max(np.abs(som))) if len(som) else 0
    if pico:
        som *= min(20.0, 26000 / pico)  # microfone baixo: aumenta antes de enviar
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes(som.astype(np.int16).tobytes())
    return b.getvalue()


def transcrever(bruto, taxa, nomes="", chave=None):
    """O texto ouvido, ou '' se não deu (aí vale o que o Vosk entendeu)."""
    teste = chave is not None
    dica = "Edith, abra o Spotify. Edith, toque uma música. Abra o Chrome, o WhatsApp, o VS Code, o YouTube. " + nomes
    try:
        r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions", timeout=(5, 12),
                          headers={"Authorization": "Bearer " + (chave or guarda.ler_chave("escuta"))},
                          files={"file": ("pedido.wav", _wav(bruto, taxa), "audio/wav")},
                          data={"model": "whisper-large-v3-turbo", "language": "pt", "temperature": "0", "response_format": "json", "prompt": dica[:800]})
        if teste and r.status_code in (400, 401, 403):
            raise ErroChave
        if not r.ok:
            log.warning("transcrição: erro %s", r.status_code)
            return ""
        return r.json().get("text", "").strip()
    except (requests.RequestException, ValueError):
        log.warning("transcrição fora do ar; usando a local")
        if teste:
            raise
        return ""
