import sounddevice as sd
import json
import subprocess
import webbrowser
import unicodedata

from datetime import datetime
from vosk import Model, KaldiRecognizer


# ==============================
# CONFIGURAÇÕES
# ==============================

modelo = Model("models/vosk-model-small-pt-0.3")

TAXA_AUDIO = 44100
MICROFONE = 1


# ==============================
# SISTEMA DE VOZ
# ==============================

def falar(texto):
    print(f"Sexta-feira: {texto}")

    comando = (
        "$voz = New-Object -ComObject SAPI.SpVoice; "
        "$voz.Speak([Console]::In.ReadToEnd()) | Out-Null"
    )

    subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command",
         "[Console]::InputEncoding = "
         "[System.Text.Encoding]::UTF8; " + comando],
        input=texto.encode("utf-8"),
        check=True
    )


# ==============================
# TRATAMENTO DE TEXTO
# ==============================

def normalizar(texto):
    texto = texto.lower().replace("-", " ")
    texto = unicodedata.normalize("NFD", texto)

    return "".join(
        letra for letra in texto
        if not unicodedata.combining(letra)
    ).strip()


# ==============================
# RECONHECIMENTO DE VOZ
# ==============================

def ouvir():

    reconhecedor = KaldiRecognizer(modelo, TAXA_AUDIO)

    with sd.RawInputStream(
        samplerate=TAXA_AUDIO,
        blocksize=4000,
        device=MICROFONE,
        dtype="int16",
        channels=1
    ) as microfone:

        print("\nOuvindo...")

        while True:
            dados, overflow = microfone.read(4000)

            if overflow:
                print("Aviso: perda de áudio.")

            if reconhecedor.AcceptWaveform(bytes(dados)):

                resultado = json.loads(
                    reconhecedor.Result()
                )

                texto = resultado.get("text", "")

                if texto:
                    print(f"Felipe: {texto}")
                    return normalizar(texto)


# ==============================
# INTERPRETAÇÃO DE COMANDOS
# ==============================

def executar_comando(comando):

    if comando in ("voce esta ai", "esta ai", "oi"):
        falar("Estou aqui, Felipe. Como posso ajudar?")

    elif comando in (
        "que horas sao",
        "que horas sao agora",
        "qual o horario"
    ):
        horario = datetime.now().strftime("%H:%M")
        falar(f"Agora são {horario}.")

    elif comando in (
        "abra o navegador",
        "abrir navegador",
        "abra o google"
    ):
        webbrowser.open("https://www.google.com")
        falar("Abrindo o navegador.")

    elif comando in (
        "abra o spotify",
        "abrir spotify",
        "abra o esporte pai"
    ):
        webbrowser.open("https://open.spotify.com")
        falar("Abrindo o Spotify.")

    elif comando in (
        "abra a calculadora",
        "abrir calculadora"
    ):
        subprocess.Popen(["calc.exe"])
        falar("Abrindo a calculadora.")

    elif comando in (
        "abra o bloco de notas",
        "abrir bloco de notas"
    ):
        subprocess.Popen(["notepad.exe"])
        falar("Abrindo o bloco de notas.")

    elif comando in (
        "abra o painel de controle",
        "abrir painel de controle"
    ):
        subprocess.Popen(["control.exe"])
        falar("Abrindo o painel de controle.")

    elif comando in (
        "encerrar sistema",
        "encerrar assistente"
    ):
        falar("Encerrando meus sistemas. Até logo, Felipe.")
        return False

    else:
        falar("Ainda não aprendi esse comando, Felipe.")

    return True


# ==============================
# SISTEMA PRINCIPAL
# ==============================

falar("Sistemas inicializados. Estou pronta, Felipe.")

try:
    while True:

        texto = ouvir()

        if texto == "sexta feira":
            falar("Estou ouvindo, Felipe.")
            comando = ouvir()

        elif texto.startswith("sexta feira "):
            comando = texto.removeprefix("sexta feira ")

        else:
            continue

        try:
            if not executar_comando(comando):
                break

        except OSError as erro:
            print(f"Erro: {erro}")
            falar("Não consegui executar essa ação.")

except KeyboardInterrupt:
    print("\nSistema encerrado.")