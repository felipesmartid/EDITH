"""Baixa os modelos de rosto e de voz usados pela sentinela. Eles rodam só neste computador."""
import hashlib
import shutil
import zipfile
from pathlib import Path

import requests

PASTA = Path(__file__).resolve().parent.parent / "models"
ZOO = "https://github.com/opencv/opencv_zoo/raw/main/models/"
ITENS = {
    "face_detection_yunet_2023mar.onnx": ZOO + "face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx": ZOO + "face_recognition_sface/face_recognition_sface_2021dec.onnx",
    "vosk-model-spk-0.4.zip": "https://alphacephei.com/vosk/models/vosk-model-spk-0.4.zip",
}


def baixar(avisar=print):
    PASTA.mkdir(exist_ok=True)
    for nome, url in ITENS.items():
        final = PASTA / nome
        if final.exists() or (nome.endswith(".zip") and (PASTA / nome[:-4]).is_dir()):
            continue
        parcial = final.with_suffix(".parcial")
        with requests.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            with parcial.open("wb") as f:
                shutil.copyfileobj(r.raw, f)
        parcial.replace(final)
        avisar(f"{nome} {final.stat().st_size} {hashlib.sha256(final.read_bytes()).hexdigest()}")
        if nome.endswith(".zip"):
            with zipfile.ZipFile(final) as z:
                if any(n.startswith("/") or ".." in Path(n).parts for n in z.namelist()):
                    raise ValueError("arquivo zip estranho")
                z.extractall(PASTA)


if __name__ == "__main__":
    log = Path(__file__).resolve().parent / "dados" / "modelos.log"
    linhas = []
    try:
        baixar(linhas.append)
        linhas.append("PRONTO")
    except Exception as e:
        linhas.append(f"ERRO {type(e).__name__}: {e}")
    log.write_text("\n".join(linhas), encoding="utf-8")
