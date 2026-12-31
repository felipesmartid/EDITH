import sounddevice as sd

# Lista os dispositivos de áudio
print("Dispositivos disponíveis:\n")

print(sd.query_devices())

# Identifica o microfone padrão
print("\nMicrofone padrão:")

print(sd.query_devices(kind="input"))