"""O Claude Code (o mesmo do seu VS Code, com a sua conta) como cérebro da EDITH e executor das tarefas difíceis."""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import psutil

import guarda

log = logging.getLogger("edith")
SEM_JANELA = 0x08000000 if sys.platform == "win32" else 0


class ErroTarefa(Exception):
    pass


def programa():
    """O claude instalado: do sistema ou o que vem na extensão do VS Code (a versão mais nova)."""
    for p in (shutil.which("claude.exe"), Path.home() / ".local/bin/claude.exe"):
        if p and Path(p).is_file():
            return str(p)
    achados = list((Path.home() / ".vscode/extensions").glob("anthropic.claude-code-*/resources/native-binary/claude.exe"))
    versao = lambda p: [int(n) for n in re.findall(r"claude-code-(\d+)\.(\d+)\.(\d+)", str(p))[0]]
    return str(max(achados, key=versao)) if achados else None


def _rodar(args, entrada, pasta, prazo, ao_abrir=lambda p: None):
    exe = programa()
    if not exe:
        raise ErroTarefa("Não achei o Claude Code neste computador.")
    p = subprocess.Popen([exe, "-p", "--output-format", "json", *args], cwd=pasta, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=SEM_JANELA)
    ao_abrir(p)
    try:
        saida, erro = p.communicate(entrada.encode("utf-8"), timeout=prazo)
    except subprocess.TimeoutExpired:
        parar(p)
        raise ErroTarefa("O Claude Code demorou demais e eu interrompi.")
    try:
        d = json.loads(saida.decode("utf-8", "replace"))
    except ValueError:
        d = {"is_error": True, "result": (erro or saida).decode("utf-8", "replace")[-400:]}
    texto = str(d.get("result") or "").strip()
    if d.get("is_error") or p.returncode:
        log.error("claude code: codigo %s; %s", p.returncode, texto[:300])
        if re.search(r"log ?in|authenticat|api key|unauthorized", texto, re.I):
            raise ErroTarefa("O Claude Code não está conectado à sua conta. Abra o Claude Code no VS Code, entre, e peça de novo.")
        if "limit" in texto.lower():
            raise ErroTarefa("Seu plano da Claude chegou ao limite de uso por enquanto.")
        raise ErroTarefa("O Claude Code não conseguiu fazer isso. O motivo ficou no registro da EDITH.")
    return texto, d


def perguntar(sistema, conversa, modelo="haiku"):
    """Resposta rápida, sem nenhuma ferramenta: só conversa e escolha de comandos."""
    guarda.DADOS.mkdir(exist_ok=True)
    texto = "\n".join(("Pessoa: " if m["role"] == "user" else "EDITH: ") + m["content"] for m in conversa[-8:])
    r, _ = _rodar(["--model", modelo, "--tools", "", "--system-prompt", sistema, "--no-session-persistence", "--safe-mode", "--permission-mode", "dontAsk"],
                  texto + "\nResponda à última fala da pessoa.", guarda.DADOS, 90)
    return r


REGRAS = ("Você foi chamado por voz pela assistente EDITH, então ninguém pode responder perguntas durante o trabalho. O pedido pode ter palavras trocadas pelo "
          "reconhecimento de voz: siga o sentido provável e, se ele for realmente ambíguo ou arriscado, pare e diga o que falta. Trabalhe em etapas: planeje, execute e "
          "confira o resultado antes de terminar. Prefira mudanças que possam ser desfeitas; nunca apague arquivos de forma definitiva. Termine com no máximo três frases "
          "curtas em português, sem formatação, dizendo o que foi feito e o que não foi: elas serão faladas em voz alta.")


class Executor:
    """Uma tarefa por vez, ao fundo."""

    def __init__(self, ao_terminar):
        self.ao_terminar, self.processo, self.resumo, self._parou = ao_terminar, None, "", False

    @property
    def ocupado(self):
        return bool(self.resumo)

    def comecar(self, descricao, resumo, pasta):
        self.resumo, self._parou = resumo, False
        threading.Thread(target=self._fazer, args=(descricao, pasta), daemon=True).start()

    def _fazer(self, descricao, pasta):
        try:
            texto, d = _rodar(["--permission-mode", "auto", "--permission-prompts", "none", "--max-turns", "80", "--append-system-prompt", REGRAS],
                              descricao, pasta, 1800, lambda p: setattr(self, "processo", p))
            if d.get("permission_denials"):
                texto += " Alguma ação foi barrada pela proteção do Claude Code."
        except ErroTarefa as e:
            texto = "Tarefa cancelada." if self._parou else str(e)
        except Exception:
            log.exception("tarefa")
            texto = "A tarefa parou por um erro. O detalhe ficou no registro da EDITH."
        self.processo, self.resumo = None, ""
        self.ao_terminar(texto or "Tarefa concluída.")

    def cancelar(self):
        if self.processo:
            self._parou = True
            parar(self.processo)
            return True
        return False


def parar(p):
    try:
        pai = psutil.Process(p.pid)
        for f in [*pai.children(recursive=True), pai]:
            f.kill()
    except psutil.Error:
        pass


def pasta_de_trabalho():
    p = Path(os.path.expanduser("~")) / "Documents" / "EDITH"
    p.mkdir(parents=True, exist_ok=True)
    return p
