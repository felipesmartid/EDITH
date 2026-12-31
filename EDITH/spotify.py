"""Tocar músicas pelo nome no Spotify, pela API oficial. O login é feito por você no site do Spotify; a EDITH nunca vê sua senha."""
import base64
import hashlib
import json
import os
import secrets
import socket
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlparse

import requests

import guarda
from entender import mais_parecido, normalizar

VOLTA = "http://127.0.0.1:8765/callback"
CONTAS, API = "https://accounts.spotify.com", "https://api.spotify.com/v1"
_acesso = {"token": "", "ate": 0.0}


class ErroSpotify(Exception):
    pass


def conectado():
    return bool(guarda.config()["spotify_id"] and guarda.ler_chave("spotify"))


def desconectar():
    guarda.salvar_chave("", "spotify")
    _acesso.update(token="", ate=0.0)


def _guardar(r):
    d = r.json()
    _acesso.update(token=d["access_token"], ate=time.time() + d.get("expires_in", 3600) - 60)
    if d.get("refresh_token"):
        guarda.salvar_chave(d["refresh_token"], "spotify")


def conectar(cliente, prazo=180):
    """Abre a página de autorização do Spotify e espera a resposta neste computador."""
    verificador, estado = secrets.token_urlsafe(64), secrets.token_urlsafe(16)
    desafio = base64.urlsafe_b64encode(hashlib.sha256(verificador.encode()).digest()).rstrip(b"=").decode()
    chegou = {}

    class Porta(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            certo = u.path == "/callback" and q.get("state", [""])[0] == estado
            if certo:
                chegou.update(codigo=q.get("code", [""])[0], erro=q.get("error", [""])[0])
            self.send_response(200 if certo else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "Pronto. Pode fechar esta aba e voltar para a EDITH." if certo and chegou["codigo"] else "O Spotify não foi conectado."
            self.wfile.write(f"<body style='font:20px Segoe UI;background:#03080d;color:#dff6ff;padding:60px'>{msg}</body>".encode())

        def log_message(self, *_):
            pass

    try:
        porta = HTTPServer(("127.0.0.1", urlparse(VOLTA).port), Porta)
    except OSError:
        raise ErroSpotify("A porta 8765 está ocupada por outro programa. Tente de novo em instantes.")
    with porta:
        porta.timeout = 1
        webbrowser.open(f"{CONTAS}/authorize?" + urlencode({
            "client_id": cliente, "response_type": "code", "redirect_uri": VOLTA, "state": estado, "code_challenge_method": "S256",
            "code_challenge": desafio, "scope": "user-read-playback-state user-modify-playback-state"}))
        fim = time.monotonic() + prazo
        while not chegou and time.monotonic() < fim:
            porta.handle_request()
    if not chegou:
        raise ErroSpotify("O tempo acabou sem a autorização do Spotify. Clique em Conectar para tentar de novo.")
    if not chegou["codigo"]:
        raise ErroSpotify("A autorização foi recusada na página do Spotify.")
    try:
        r = requests.post(f"{CONTAS}/api/token", timeout=20, data={"grant_type": "authorization_code", "code": chegou["codigo"], "redirect_uri": VOLTA,
                                                                  "client_id": cliente, "code_verifier": verificador})
    except requests.RequestException:
        raise ErroSpotify("Não consegui falar com o Spotify. Confira sua internet.")
    if not r.ok:
        raise ErroSpotify("O Spotify não aceitou a conexão. Confira o Client ID.")
    guarda.salvar_config(spotify_id=cliente)
    _guardar(r)


def _token():
    if time.time() < _acesso["ate"]:
        return _acesso["token"]
    r = requests.post(f"{CONTAS}/api/token", timeout=20, data={"grant_type": "refresh_token", "refresh_token": guarda.ler_chave("spotify"),
                                                              "client_id": guarda.config()["spotify_id"]})
    if r.status_code == 400:  # a autorização vale 6 meses
        desconectar()
        raise ErroSpotify("A conexão com o Spotify venceu. Conecte de novo nos ajustes.")
    if not r.ok:
        raise ErroSpotify("O Spotify está com problema agora. Tente em instantes.")
    _guardar(r)
    return _acesso["token"]


def _api(metodo, caminho, **k):
    r = requests.request(metodo, API + caminho, headers={"Authorization": "Bearer " + _token()}, timeout=20, **k)
    if r.status_code == 401:
        _acesso["ate"] = 0
        raise ErroSpotify("O Spotify pediu nova autorização. Tente outra vez.")
    if r.status_code == 403:
        raise ErroSpotify("O Spotify recusou. Para escolher a música por comando, a conta precisa ser Premium.")
    if r.status_code == 429:
        raise ErroSpotify("Muitos pedidos ao Spotify. Tente daqui a pouco.")
    if not r.ok and r.status_code != 404:
        raise ErroSpotify(f"O Spotify devolveu o erro {r.status_code}. Tente de novo.")
    return r


def _aparelho():
    """Este computador, abrindo o Spotify se preciso."""
    abriu = False
    for _ in range(16):
        lista = [d for d in _api("GET", "/me/player/devices").json().get("devices", []) if not d.get("is_restricted")]
        pcs = [d for d in lista if d.get("type") == "Computer"]
        daqui = [d for d in pcs if normalizar(d["name"]) == normalizar(socket.gethostname())] or pcs
        if daqui:
            return daqui[0]["id"]
        if not abriu:
            os.startfile("spotify:")
            abriu = True
        time.sleep(1.5)
    raise ErroSpotify("Abri o Spotify, mas ele não ficou pronto. Confira se você está conectado nele e peça de novo.")


TIPOS = {"musica": "track", "album": "album", "playlist": "playlist", "artista": "artist"}


def _escolher(itens, busca):
    """O Spotify já ordena por relevância; só troca se outro título for o que a pessoa disse."""
    nomes = {i["name"]: i for i in reversed(itens)}
    achado = mais_parecido(busca, nomes, 0.9)
    return nomes[achado] if achado and normalizar(achado) == normalizar(busca) else itens[0]


def tocar(busca, tipo="musica"):
    if not conectado():
        os.startfile("spotify:search:" + quote(busca))
        return f"Abri a busca por {busca} no Spotify. Para eu dar o play sozinha, conecte o Spotify nos ajustes."
    try:
        t = TIPOS[tipo]
        r = _api("GET", "/search", params={"q": busca, "type": t, "limit": 5})
        itens = [i for i in r.json().get(t + "s", {}).get("items", []) if i]
        if not itens:
            return f"Não achei {busca} no Spotify."
        i = _escolher(itens, busca)
        if t == "track":  # toca dentro do álbum, para continuar depois dela
            corpo = {"context_uri": i["album"]["uri"], "offset": {"uri": i["uri"]}} if i.get("album", {}).get("uri") else {"uris": [i["uri"]]}
        else:
            corpo = {"context_uri": i["uri"]}
        aparelho = _aparelho()
        r = _api("PUT", "/me/player/play", params={"device_id": aparelho}, data=json.dumps(corpo))
        if r.status_code == 404:  # acabou de abrir: tenta mais uma vez
            time.sleep(2)
            r = _api("PUT", "/me/player/play", params={"device_id": aparelho}, data=json.dumps(corpo))
            if r.status_code == 404:
                raise ErroSpotify("O Spotify ainda está abrindo. Peça de novo em alguns segundos.")
    except requests.RequestException:
        raise ErroSpotify("Não consegui falar com o Spotify. Confira sua internet.")
    de = f", de {i['artists'][0]['name']}" if i.get("artists") else ""
    return f"Tocando {i['name']}{de}."
