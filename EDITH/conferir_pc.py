"""Teste único da instalação nova: Claude Code, câmera (só a biblioteca), voz e início com o Windows. Resultado em dados/conferencia.txt."""
import time
import traceback
from pathlib import Path

import guarda

SAIDA = guarda.DADOS / "conferencia.txt"
linhas = []


def t(nome, f):
    ini = time.time()
    try:
        linhas.append(f"[OK] {nome}: {f()} ({time.time() - ini:.1f}s)")
    except Exception as e:
        linhas.append(f"[X] {nome}: {type(e).__name__}: {e} | {traceback.format_exc()[-300:]}")
    SAIDA.write_text("\n".join(linhas), encoding="utf-8")


def rosto():
    import numpy as np
    import sentinela
    return f"modelos carregados, imagem vazia tem {len(sentinela.Rostos().achar(np.zeros((480, 640, 3), np.uint8)))} rostos; bloqueada: {sentinela.tela_bloqueada()}"


def cofre():
    import sentinela
    sentinela.guardar_cadastro("teste", [[1.0, 2.0]])
    r = sentinela.ler_cadastro("teste").tolist()
    sentinela.apagar_cadastro("teste")
    return r


def falante():
    import vosk
    vosk.SetLogLevel(-1)
    vosk.SpkModel(str(guarda.AQUI.parent / "models" / "vosk-model-spk-0.4"))
    return "carregado"


def cerebro():
    import nuvem
    import tarefa
    return f"{Path(tarefa.programa() or '-').parts[-5:]} | {nuvem.pensar([{'role': 'user', 'content': 'abaixa o som pra vinte e toca tempo perdido da legião'}])!r}"


def segunda_etapa():
    import nuvem
    return nuvem.conferir("cria uma planilha com meus gastos do mês", "criar uma planilha de gastos mensais")


t("rosto", rosto)
t("cadastro cifrado", cofre)
t("voz do dono", falante)
t("cérebro", cerebro)
t("segunda etapa", segunda_etapa)
t("início com o Windows", lambda: (Path.home() / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup/EDITH.lnk").exists())
linhas.append("FIM")
SAIDA.write_text("\n".join(linhas), encoding="utf-8")
