import sounddevice as sd
import queue
import json

from vosk import Model, KaldiRecognizer

# Fila de armazenamento temporário do áudio
fila_audio = queue.Queue()

# Carregamento do modelo em português
modelo = Model("models/vosk-model-small-pt-0.3")

# Configuração do reconhecimento
reconhecedor = KaldiRecognizer(modelo, 44100)


def capturar_audio(indata, frames, time, status):
    if status:
        print(status)

    fila_audio.put(bytes(indata))


print("\n================================")
print(" SEXTA-FEIRA | SISTEMA AUDITIVO")
print("================================")
print("Aguardando sua voz, Felipe...")
print("CTRL+C para encerrar.\n")


try:
    with sd.RawInputStream(
        samplerate=44100,
        blocksize=4000,
        device=1,
        dtype="int16",
        channels=1,
        callback=capturar_audio
    ):

        while True:
            dados = fila_audio.get()

            if reconhecedor.AcceptWaveform(dados):

                resultado = json.loads(
                    reconhecedor.Result()
                )

                texto = resultado.get("text", "")

                if texto:
                    print(f"Você disse: {texto}")

except KeyboardInterrupt:
    print("\nSistema auditivo encerrado.")