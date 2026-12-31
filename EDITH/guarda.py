"""Configuração, lembretes e notas (arquivos locais) e a chave da IA (Cofre de Credenciais do Windows)."""
import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DADOS = AQUI / "dados"
_trava = threading.RLock()

PADRAO = {
    "nome": "Felipe",
    "microfone": "",          # vazio = microfone padrão do Windows
    "voz": "",                # vazio = primeira voz em português
    "velocidade": 1,
    "falar_respostas": True,
    "sempre_ouvindo": False,
    "modelo_ia": "",          # vazio = modelo padrão do serviço da chave
    "pastas_de_projetos": ["~", "~/Documents", "~/OneDrive/Documentos"],
    "spotify_id": "",         # Client ID do seu app no Spotify (não é segredo)
    "cidade": "",             # para a previsão do tempo
    "iniciar_com_windows": True,
    "sentinela": False,
    "sentinela_segundos": 30,
    "so_minha_voz": False,
    "resumo_do_dia": "",      # último dia em que a EDITH deu bom dia
    "ultimo_projeto": "",
    "atalhos": {},            # frase ensinada -> pedido
}


def _ler(nome, vazio):
    arq = DADOS / nome
    try:
        return json.loads(arq.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return vazio
    except (OSError, ValueError):
        try:  # guarda o arquivo estragado em vez de sobrescrever
            arq.replace(arq.with_suffix(f".estragado-{datetime.now():%Y%m%d%H%M%S}"))
        except OSError:
            pass
        return vazio


def _gravar(nome, dados):
    DADOS.mkdir(exist_ok=True)
    arq = DADOS / nome
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, arq)


def config():
    with _trava:
        return {**PADRAO, **_ler("config.json", {})}


def salvar_config(**mudancas):
    with _trava:
        c = {**config(), **mudancas}
        _gravar("config.json", c)
        return c


def lembretes():
    with _trava:
        return sorted(_ler("lembretes.json", []), key=lambda x: x["quando"])


def novo_lembrete(quando, texto):
    with _trava:
        item = {"id": uuid.uuid4().hex[:8], "quando": quando.isoformat(timespec="seconds"), "texto": texto}
        _gravar("lembretes.json", lembretes() + [item])
        return item


def vencidos(agora=None):
    """Retira da lista e devolve os lembretes que já chegaram na hora."""
    agora = (agora or datetime.now()).isoformat(timespec="seconds")
    with _trava:
        todos = lembretes()
        prontos = [x for x in todos if x["quando"] <= agora]
        if prontos:
            _gravar("lembretes.json", [x for x in todos if x["quando"] > agora])
        return prontos


def apagar_lembretes():
    with _trava:
        _gravar("lembretes.json", [])


# ---------------------------------------------------------------- agenda
def eventos(de=None, ate=None):
    with _trava:
        ls = sorted(_ler("agenda.json", []), key=lambda x: x["quando"])
    return [x for x in ls if (not de or x["quando"] >= de.isoformat()) and (not ate or x["quando"] < ate.isoformat())]


def novo_evento(quando, titulo, dia_todo=False):
    with _trava:
        item = {"id": uuid.uuid4().hex[:8], "quando": quando.isoformat(timespec="seconds"), "titulo": titulo, "dia_todo": dia_todo, "avisado": False}
        _gravar("agenda.json", eventos() + [item])
        return item


def apagar_evento(id_):
    with _trava:
        _gravar("agenda.json", [x for x in eventos() if x["id"] != id_])


def eventos_chegando(agora=None, minutos=10):
    """Compromissos que começam nos próximos minutos e ainda não foram avisados."""
    agora = agora or datetime.now()
    with _trava:
        todos, prontos = eventos(), []
        for x in todos:
            falta = (datetime.fromisoformat(x["quando"]) - agora).total_seconds()
            if not x["dia_todo"] and not x["avisado"] and -300 <= falta <= minutos * 60:
                x["avisado"] = True
                prontos.append(x)
        if prontos:
            _gravar("agenda.json", todos)
        return prontos


def apagar_notas():
    arq = DADOS / "notas.txt"
    if arq.exists():  # guarda uma cópia: nota apagada por engano tem volta
        arq.replace(DADOS / f"notas-apagadas-{datetime.now():%Y%m%d%H%M%S}.txt")


def anotar(texto):
    DADOS.mkdir(exist_ok=True)
    with _trava, (DADOS / "notas.txt").open("a", encoding="utf-8") as f:
        f.write(f"[{datetime.now():%d/%m/%Y %H:%M}] {texto}\n")


def notas():
    try:
        return (DADOS / "notas.txt").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []


# ---------------------------------------------------------------- chave da IA
_ALVO = "EDITH/chave-ia"


def _alvo(qual):
    return _ALVO if qual == "ia" else "EDITH/" + qual


def ler_chave(qual="ia"):
    try:
        import win32cred
        b = win32cred.CredRead(_alvo(qual), win32cred.CRED_TYPE_GENERIC)["CredentialBlob"]
        return b.decode("utf-16-le") if isinstance(b, bytes) else b
    except Exception:  # sem chave guardada, ou fora do Windows
        return ""


def salvar_chave(chave, qual="ia"):
    import win32cred
    if not chave:
        try:
            win32cred.CredDelete(_alvo(qual), win32cred.CRED_TYPE_GENERIC)
        except Exception:
            pass
        return
    win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": _alvo(qual), "UserName": "EDITH",
                         "CredentialBlob": chave, "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE}, 0)
