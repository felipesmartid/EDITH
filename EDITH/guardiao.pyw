"""Mantém a EDITH sempre ativa: abre e, se ela cair, abre de novo. Só para quando você manda ela sair."""
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent


def anotar(t):
    (AQUI / "dados").mkdir(exist_ok=True)
    with (AQUI / "dados" / "guardiao.log").open("a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%d/%m/%Y %H:%M:%S} {t}\n")


def vigiar(comando, args, abrir=subprocess.Popen, dormir=time.sleep, agora=time.monotonic):
    quedas = []
    while True:
        codigo = abrir([*comando, *args], cwd=AQUI).wait()
        if codigo == 0:  # saída pedida, ou já havia uma EDITH aberta
            return "saiu"
        quedas = [q for q in quedas if agora() - q < 600] + [agora()]
        anotar(f"a EDITH caiu (código {codigo}); queda {len(quedas)} em 10 minutos")
        if len(quedas) >= 5:  # defeito de verdade: insistir só travaria o computador
            anotar("parei de reabrir; veja edith.log")
            return "desisti"
        dormir(3 * len(quedas))
        args = ["--voltou"]


if __name__ == "__main__":
    vigiar([sys.executable, str(AQUI / "edith.pyw")], sys.argv[1:])
