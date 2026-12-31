import sounddevice as sd
import numpy as np


def monitorar_audio(indata, frames, time, status):

    if status:
        print(status)

    volume = np.sqrt(np.mean(indata ** 2))

    nivel = min(int(volume * 500), 50)

    barra = "█" * nivel

    print(f"\rMicrofone: {barra:<50} {nivel:02d}", end="", flush=True)


print("Sexta-feira — Monitoramento de áudio")
print("Fale alguma coisa...")
print("Pressione CTRL+C para encerrar.\n")

try:
    with sd.InputStream(
        device=1,
        channels=1,
        samplerate=44100,
        blocksize=2048,
        callback=monitorar_audio
    ):
        while True:
            sd.sleep(1000)

except KeyboardInterrupt:
    print("\nMonitoramento encerrado.")