"""O que a EDITH faz no Windows. Cada função devolve a frase da resposta ou levanta Falha."""
import ctypes
import json
import logging
import os
import re
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

import psutil

import guarda
from entender import mais_parecido, normalizar

WIN = sys.platform == "win32"
SEM_JANELA = 0x08000000 if WIN else 0
log = logging.getLogger("edith")


class Falha(Exception):
    pass


# ---------------------------------------------------------------- programas
SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "whatsapp web": "https://web.whatsapp.com", "google drive": "https://drive.google.com",
    "agenda": "https://calendar.google.com", "tradutor": "https://translate.google.com", "netflix": "https://www.netflix.com",
    "instagram": "https://www.instagram.com", "claude": "https://claude.ai", "mapas": "https://maps.google.com",
}
EMBUTIDOS = {
    "calculadora": "calc.exe", "bloco de notas": "notepad.exe", "painel de controle": "control.exe",
    "explorador de arquivos": "explorer.exe", "explorador": "explorer.exe", "paint": "mspaint.exe",
    "gerenciador de tarefas": "taskmgr.exe", "prompt de comando": "cmd.exe",
    "configuracoes": "ms-settings:", "ajustes do windows": "ms-settings:",
}
# como o reconhecedor de voz costuma escrever nomes que não estão no vocabulário dele
APELIDOS = {
    "esporte pai": "spotify", "esporte fai": "spotify", "spotfy": "spotify", "espotifai": "spotify", "spot fai": "spotify",
    "crome": "google chrome", "cromo": "google chrome", "chrome": "google chrome", "google crome": "google chrome", "come": "google chrome",
    "vs code": "visual studio code", "vscode": "visual studio code", "ves code": "visual studio code",
    "ve esse code": "visual studio code", "v s code": "visual studio code", "visual studio": "visual studio code",
    "ve esse codigo": "visual studio code", "vs codigo": "visual studio code",
    "uatizape": "whatsapp", "zap": "whatsapp", "whats": "whatsapp", "zap zap": "whatsapp", "whats app": "whatsapp", "atos ap": "whatsapp",
    "patos": "spotify", "patos vai": "spotify", "os patos": "spotify", "os patos vai": "spotify", "esporte fi": "spotify", "os vai": "spotify",
    "cromo e": "google chrome", "nome": "google chrome", "croma": "google chrome",
    "visual estudio": "visual studio code", "visual estudio code": "visual studio code", "ve esse cold": "visual studio code",
    "otimo zape": "whatsapp", "atos ape": "whatsapp", "atos zape": "whatsapp", "zape": "whatsapp", "a serie": "whatsapp", "serie": "whatsapp", "a": "whatsapp",
    "ceu": "excel", "discorde": "discord", "disco corde": "discord",
    "edge": "microsoft edge", "you tube": "youtube", "iutube": "youtube", "i tube": "youtube",
}
PROCESSOS = {
    "google chrome": "chrome.exe", "microsoft edge": "msedge.exe", "visual studio code": "Code.exe", "bloco de notas": "notepad.exe",
    "spotify": "Spotify.exe", "whatsapp": "WhatsApp.exe", "excel": "EXCEL.EXE", "word": "WINWORD.EXE", "powerpoint": "POWERPNT.EXE",
    "calculadora": "CalculatorApp.exe", "paint": "mspaint.exe",
}
PROTEGIDOS = {"explorer.exe", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe", "svchost.exe", "dwm.exe", "system",
              "smss.exe", "wininit.exe", "python.exe", "pythonw.exe", "sihost.exe", "ctfmon.exe", "fontdrvhost.exe"}
_programas = {}  # nome no Menu Iniciar -> AppID


def carregar_programas():
    """Lê os nomes do Menu Iniciar (leva alguns segundos; roda ao fundo)."""
    if not WIN:
        return
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                           capture_output=True, timeout=90, creationflags=SEM_JANELA)
        lista = json.loads(r.stdout.decode("utf-8", "replace") or "[]")
        for a in lista if isinstance(lista, list) else [lista]:
            if not re.search(r"desinstalar|uninstall|readme|leia.?me", a["Name"], re.I):
                _programas.setdefault(a["Name"], a["AppID"])
    except Exception:
        log.exception("Menu Iniciar")


def _iniciar(alvo):
    try:
        os.startfile(alvo)
    except OSError as e:
        raise Falha("O Windows não conseguiu abrir isso.") from e


def _apelido(nome):
    n = normalizar(nome)
    if n in APELIDOS:
        return APELIDOS[n]
    return n


def conhece(nome):
    """O nome é de algum programa ou site que sei abrir? (não abre nada)"""
    n = _apelido(nome)
    return n in ("navegador", "internet") or n in APELIDOS.values() or bool(mais_parecido(n, [*_programas, *EMBUTIDOS, *SITES, *PROCESSOS]))


def abrir(nome):
    n = _apelido(nome)
    if n in ("navegador", "internet", "o navegador"):
        webbrowser.open("https://www.google.com")
        return "Abrindo o navegador."
    if n in EMBUTIDOS:
        _iniciar(EMBUTIDOS[n])
        return f"Abrindo {nome}."
    exato = {normalizar(p): p for p in _programas}.get(n)
    if not exato and n in SITES:
        webbrowser.open(SITES[n])
        return f"Abrindo {n}."
    achado = exato or mais_parecido(n, [*_programas, *EMBUTIDOS, *SITES])
    if not achado:
        if re.fullmatch(r"[\w-]+(\.[\w-]+)+", n):
            webbrowser.open("https://" + n)
            return f"Abrindo {n}."
        raise Falha(f"Não encontrei {nome} neste computador.")
    if achado in _programas:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + _programas[achado]])
    elif achado in EMBUTIDOS:
        _iniciar(EMBUTIDOS[achado])
    else:
        webbrowser.open(SITES[achado])
    return f"Abrindo {achado}."


def achar_processo(nome):
    """(nome para falar, executável) do programa aberto que combina com o pedido."""
    n = _apelido(nome)
    abertos = {}
    for p in psutil.process_iter(["name"]):
        exe = p.info["name"] or ""
        if exe and exe.lower() not in PROTEGIDOS:
            abertos[exe.lower()] = exe
    conhecido = mais_parecido(n, PROCESSOS)
    if conhecido:
        if PROCESSOS[conhecido].lower() in abertos:
            return conhecido, PROCESSOS[conhecido]
        raise Falha(f"{conhecido.capitalize()} não está aberto.")
    exe = mais_parecido(n, {re.sub(r"\.exe$", "", e, flags=re.I): e for e in abertos.values()}, 0.8)
    if not exe:
        raise Falha(f"Não achei {nome} aberto.")
    return exe, abertos.get(exe.lower() + ".exe", exe)


def fechar(exe, falado):
    # sem /F: o programa recebe um pedido normal para fechar e pode perguntar se quer salvar
    r = subprocess.run(["taskkill", "/IM", exe], capture_output=True, creationflags=SEM_JANELA)
    if r.returncode:
        raise Falha(f"{falado.capitalize()} não aceitou fechar. Talvez ele esteja esperando você salvar algo.")
    return f"Pedi para {falado} fechar."


# ---------------------------------------------------------------- pastas e projetos
_PASTAS = {"downloads": "Downloads", "da um novo": "Downloads", "um novo": "Downloads", "dao nau": "Downloads", "dal nau": "Downloads", "download": "Downloads", "documentos": "Personal", "imagens": "My Pictures", "fotos": "My Pictures",
           "musicas": "My Music", "musica": "My Music", "videos": "My Video", "area de trabalho": "Desktop", "desktop": "Desktop"}
_COMUNS = {"appdata", "contacts", "desktop", "documents", "downloads", "favorites", "links", "music", "onedrive", "pictures", "saved games",
           "searches", "videos", "3d objects", "intelgraphicsprofiles", "anexos", "imagens", "documentos", "modelos personalizados do office",
           "my music", "my pictures", "my videos", "minhas musicas", "minhas imagens", "meus videos", "area de trabalho"}


def projetos():
    achados = {}
    for base in guarda.config()["pastas_de_projetos"]:
        try:
            for p in Path(base).expanduser().iterdir():
                # atalhos antigos do Windows ("Meus Documentos", "Cookies"...) são ocultos e de sistema
                if getattr(p.lstat(), "st_file_attributes", 0) & 0x6:
                    continue
                if p.is_dir() and not p.name.startswith((".", "$", "_")) and normalizar(p.name) not in _COMUNS:
                    achados.setdefault(p.name, p)
        except OSError:
            continue
    return achados


def _vscode():
    for base in (os.environ.get("LOCALAPPDATA", "") + r"\Programs", os.environ.get("ProgramFiles", "")):
        exe = Path(base) / "Microsoft VS Code" / "Code.exe"
        if exe.is_file():
            return str(exe)
    return None


def abrir_projeto(nome):
    todos = projetos()
    achado = mais_parecido(nome.replace("_", " "), {k.replace("_", " "): k for k in todos}, 0.6)
    pasta = next((p for k, p in todos.items() if k.replace("_", " ") == achado), None)
    if not pasta:
        raise Falha(f"Não achei o projeto {nome}. Diga: meus projetos, para ouvir a lista.")
    guarda.salvar_config(ultimo_projeto=achado)
    if code := _vscode():
        subprocess.Popen([code, str(pasta)])
        return f"Abrindo o projeto {achado} no VS Code."
    _iniciar(str(pasta))
    return f"Abrindo a pasta do projeto {achado}."


def abrir_pasta(nome):
    n = normalizar(nome)
    if n.startswith(("da um novo", "um novo", "dao novo", "daun")):  # "downloads", como o Vosk ouve
        n, nome = "downloads", "downloads"
    conhecida = _PASTAS.get(n) or _PASTAS.get(mais_parecido(n, _PASTAS, 0.8) or "")
    if conhecida:
        subprocess.Popen(["explorer.exe", "shell:" + conhecida])
        return f"Abrindo a pasta {nome}."
    todos = projetos()
    achado = mais_parecido(n, todos)
    if not achado:
        raise Falha(f"Não achei a pasta {nome}.")
    _iniciar(str(todos[achado]))
    return f"Abrindo a pasta {achado}."


def google(busca):
    webbrowser.open("https://www.google.com/search?q=" + quote_plus(busca))
    return f"Pesquisando {busca}."


def youtube(busca):
    webbrowser.open("https://www.youtube.com/results?search_query=" + quote_plus(busca))
    return f"Procurando {busca} no YouTube."


# ---------------------------------------------------------------- som
def _tecla(codigo, vezes=1):
    for _ in range(vezes):
        ctypes.windll.user32.keybd_event(codigo, 0, 1, 0)
        ctypes.windll.user32.keybd_event(codigo, 0, 3, 0)


def _com_volume(usar):
    """Chama usar(IAudioEndpointVolume) na saída de som padrão."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    from ctypes import POINTER, c_float, c_int, c_uint, c_void_p

    class Vol(IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [
            COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], c_void_p, "a")),
            COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], c_void_p, "a")),
            COMMETHOD([], HRESULT, "GetChannelCount", (["out"], POINTER(c_uint), "a")),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], c_float, "a"), (["in"], c_void_p, "b")),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float, "a"), (["in"], c_void_p, "b")),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float), "a")),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float), "a")),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], c_uint, "a"), (["in"], c_float, "b"), (["in"], c_void_p, "c")),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], c_uint, "a"), (["in"], c_float, "b"), (["in"], c_void_p, "c")),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], c_uint, "a"), (["out"], POINTER(c_float), "b")),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], c_uint, "a"), (["out"], POINTER(c_float), "b")),
            COMMETHOD([], HRESULT, "SetMute", (["in"], c_int, "a"), (["in"], c_void_p, "b")),
        ]

    class Dispositivo(IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID), "iid"), (["in"], c_uint, "ctx"),
                               (["in"], c_void_p, "p"), (["out"], POINTER(POINTER(IUnknown)), "saida"))]

    class Enumerador(IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], c_uint, "a"), (["in"], c_uint, "b"), (["out"], POINTER(POINTER(IUnknown)), "c")),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_uint, "a"), (["in"], c_uint, "b"), (["out"], POINTER(POINTER(Dispositivo)), "c")),
        ]

    comtypes.CoInitialize()
    try:
        en = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), Enumerador, comtypes.CLSCTX_INPROC_SERVER)
        v = en.GetDefaultAudioEndpoint(0, 1).Activate(ctypes.byref(Vol._iid_), comtypes.CLSCTX_ALL, None).QueryInterface(Vol)
        r = usar(v)
        del v, en
        return r
    finally:
        comtypes.CoUninitialize()


def volume(nivel=None, passo=0):
    def usar(v):
        alvo = nivel if nivel is not None else round(v.GetMasterVolumeLevelScalar() * 100) + passo
        alvo = max(0, min(100, alvo))
        v.SetMasterVolumeLevelScalar(alvo / 100, None)
        if alvo:
            v.SetMute(0, None)
        return alvo
    try:
        return f"Volume em {_com_volume(usar)}."
    except Exception:
        log.exception("volume; usando as teclas de volume")
        if nivel is not None:
            _tecla(0xAE, 50)
            _tecla(0xAF, nivel // 2)
            return f"Volume em {nivel}."
        _tecla(0xAF if passo > 0 else 0xAE, abs(passo) // 2)
        return "Aumentei o volume." if passo > 0 else "Abaixei o volume."


def mudo(ligar):
    try:
        _com_volume(lambda v: v.SetMute(1 if ligar else 0, None))
    except Exception:
        log.exception("mudo; usando a tecla")
        _tecla(0xAD)
    return "Som desligado." if ligar else "Som ligado."


def midia(tecla):
    _tecla({"tocar": 0xB3, "proxima": 0xB0, "anterior": 0xB1}[tecla])
    return {"tocar": "Feito.", "proxima": "Próxima.", "anterior": "Voltando."}[tecla]


# ---------------------------------------------------------------- computador
def medidas():
    b = psutil.sensors_battery()
    m = psutil.virtual_memory()
    bat = round(b.percent) if b and 0 <= b.percent <= 100 else None  # sem bateria, o Windows diz 255
    return {"cpu": round(psutil.cpu_percent()), "mem": round(m.percent), "livre": m.available / 2**30,
            "bateria": bat, "tomada": bool(b and b.power_plugged)}


def status():
    m = medidas()
    livre = f"{m['livre']:.1f}".replace(".", ",")
    f = f"Memória em {m['mem']} por cento, com {livre} gigas livres. Processador em {m['cpu']} por cento."
    if m["bateria"] is not None:
        f += f" Bateria em {m['bateria']} por cento" + (", na tomada." if m["tomada"] else ".")
    return f


def bloquear():
    ctypes.windll.user32.LockWorkStation()
    return "Computador bloqueado."


def desligar(reiniciar=False):
    subprocess.run(["shutdown", "/r" if reiniciar else "/s", "/t", "30"], creationflags=SEM_JANELA, check=True)
    return f"Vou {'reiniciar' if reiniciar else 'desligar'} em trinta segundos. Para impedir, diga: cancelar desligamento."


def cancelar_desligamento():
    r = subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=SEM_JANELA)
    return "Desligamento cancelado." if not r.returncode else "Não havia desligamento marcado."


def area_de_trabalho():
    u = ctypes.windll.user32
    for cod, fim in ((0x5B, 0), (0x44, 0), (0x44, 2), (0x5B, 2)):  # Windows + D
        u.keybd_event(cod, 0, fim, 0)
    return "Área de trabalho."


CEU = {0: "céu limpo", 1: "quase sem nuvens", 2: "parcialmente nublado", 3: "nublado", 45: "neblina", 48: "neblina", 51: "garoa fraca", 53: "garoa", 55: "garoa forte",
       61: "chuva fraca", 63: "chuva", 65: "chuva forte", 80: "pancadas de chuva", 81: "pancadas de chuva", 82: "pancadas fortes", 95: "trovoadas", 96: "trovoadas com granizo", 99: "trovoadas com granizo"}


def clima():
    import requests
    cidade = guarda.config()["cidade"]
    if not cidade:
        raise Falha("Coloque sua cidade nos ajustes e eu passo a previsão.")
    try:
        l = requests.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": cidade, "count": 1, "language": "pt"}, timeout=8).json().get("results")
        if not l:
            raise Falha(f"Não achei a cidade {cidade}. Confira nos ajustes.")
        d = requests.get("https://api.open-meteo.com/v1/forecast", timeout=8, params={
            "latitude": l[0]["latitude"], "longitude": l[0]["longitude"], "timezone": "auto", "forecast_days": 1,
            "current": "temperature_2m,weather_code", "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max"}).json()
        a, h = d["current"], d["daily"]
        return (f"Em {l[0]['name']}, {round(a['temperature_2m'])} graus e {CEU.get(a['weather_code'], 'tempo variável')}. Máxima de {round(h['temperature_2m_max'][0])}, "
                f"mínima de {round(h['temperature_2m_min'][0])}, chance de chuva de {h['precipitation_probability_max'][0] or 0} por cento.")
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
        raise Falha("Não consegui ver a previsão agora.")


def segundos_parado():
    """Tempo desde o último uso do teclado ou mouse."""
    if not WIN:
        return 0.0

    class Info(ctypes.Structure):
        _fields_ = [("tam", ctypes.c_uint), ("quando", ctypes.c_uint)]
    i = Info(ctypes.sizeof(Info), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i))
    return ((ctypes.windll.kernel32.GetTickCount() - i.quando) & 0xFFFFFFFF) / 1000


def ao_fundo(f, *a):
    threading.Thread(target=f, args=a, daemon=True).start()
