"""Fecha a EDITH que estiver aberta, instala o que faltar e abre de novo."""
import subprocess
import sys
from pathlib import Path

import psutil

AQUI = Path(__file__).resolve().parent
(AQUI / "dados").mkdir(exist_ok=True)
pacotes = sys.argv[1:]
with (AQUI / "dados" / "atualizar.log").open("w", encoding="utf-8") as log:
    if pacotes:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *pacotes], stdout=log, stderr=subprocess.STDOUT)
        log.write(f"pip terminou com {r.returncode}\n")
        if r.returncode:
            sys.exit(1)
    velhas = []
    for p in psutil.process_iter():
        try:
            nomes = [Path(a).name for a in p.cmdline()[1:]] if p.name().lower() == "pythonw.exe" else []
            if "guardiao.pyw" in nomes:  # primeiro o guardião, senão ele reabre a versão velha
                velhas.insert(0, p)
            elif "edith.pyw" in nomes:
                velhas.append(p)
        except (psutil.Error, OSError):
            pass
    for p in velhas:
        try:
            p.terminate()
        except psutil.Error:
            pass
    psutil.wait_procs(velhas, timeout=8)
    subprocess.Popen([str(AQUI.parent / ".venv" / "Scripts" / "pythonw.exe"), str(AQUI / "guardiao.pyw"), "--inicio"], cwd=AQUI)
    log.write(f"fechadas {len(velhas)}; aberta de novo\n")
