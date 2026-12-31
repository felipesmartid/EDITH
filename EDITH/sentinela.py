"""Sentinela: bloqueia o Windows quando seu rosto some. Nenhuma foto é gravada: só números que descrevem o rosto, cifrados pelo Windows.
Serve para trancar o computador quando você sai. Uma foto sua pode enganar a câmera; quem protege de verdade é a senha do Windows."""
import ctypes
import json
import logging
import sys
import threading
import time

import numpy as np

import guarda

log = logging.getLogger("edith")
MODELOS = guarda.AQUI.parent / "models"
LIMITE_ROSTO, LIMITE_VOZ = 0.363, 0.38


# ---------------------------------------------------------------- cadastro cifrado (DPAPI: só este usuário do Windows abre)
def _arquivo(qual):
    return guarda.DADOS / f"{qual}.bio"


def guardar_cadastro(qual, vetores):
    bruto = json.dumps([[round(float(x), 6) for x in v] for v in vetores]).encode()
    if sys.platform == "win32":
        import win32crypt
        bruto = win32crypt.CryptProtectData(bruto, "EDITH", None, None, None, 0)
    guarda.DADOS.mkdir(exist_ok=True)
    _arquivo(qual).write_bytes(bruto)


def ler_cadastro(qual):
    try:
        bruto = _arquivo(qual).read_bytes()
        if sys.platform == "win32":
            import win32crypt
            bruto = win32crypt.CryptUnprotectData(bruto, None, None, None, 0)[1]
        return np.array(json.loads(bruto), dtype=np.float32)
    except FileNotFoundError:
        return None
    except Exception:
        log.exception("cadastro %s", qual)
        return None


def apagar_cadastro(qual):
    _arquivo(qual).unlink(missing_ok=True)


def _uni(v):
    v = np.asarray(v, dtype=np.float32).ravel()
    return v / (np.linalg.norm(v) or 1)


def voz_do_dono(vetor, cadastro):
    """True, False ou None (frase curta demais para saber)."""
    if vetor is None or cadastro is None:
        return None
    return float(_uni(vetor) @ _uni(np.mean([_uni(c) for c in cadastro], 0))) >= LIMITE_VOZ


# ---------------------------------------------------------------- rosto
class Rostos:
    def __init__(self):
        import cv2
        self.cv2 = cv2
        self.det = cv2.FaceDetectorYN.create(str(MODELOS / "face_detection_yunet_2023mar.onnx"), "", (320, 240), 0.8)
        self.rec = cv2.FaceRecognizerSF.create(str(MODELOS / "face_recognition_sface_2021dec.onnx"), "")

    def achar(self, quadro):
        e = 480 / max(quadro.shape[:2])
        q = self.cv2.resize(quadro, None, fx=e, fy=e)
        self.det.setInputSize((q.shape[1], q.shape[0]))
        _, rostos = self.det.detect(q)
        return [_uni(self.rec.feature(self.rec.alignCrop(q, r)).copy()) for r in (rostos if rostos is not None else [])]


def camera():
    import cv2
    c = cv2.VideoCapture(0, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    if not c.isOpened():
        c.release()
        return None
    c.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    c.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    return c


def cadastrar_rosto(avisar, abrir=camera, motor=None, prazo=25):
    """Junta 10 leituras do mesmo rosto, com uma pessoa só na frente da câmera."""
    motor = motor or Rostos()
    c = abrir()
    if c is None:
        raise RuntimeError("Não achei a câmera, ou outro programa está usando ela.")
    juntos, fim = [], time.monotonic() + prazo
    try:
        while len(juntos) < 10 and time.monotonic() < fim:
            ok, q = c.read()
            achados = motor.achar(q) if ok else []
            if len(achados) > 1:
                avisar("Só você na frente da câmera, por favor.")
            elif not achados:
                avisar("Olhe para a câmera, com luz no rosto.")
            elif juntos and float(achados[0] @ juntos[0]) < LIMITE_ROSTO:
                avisar("Continue olhando para a câmera.")
            else:
                juntos.append(achados[0])
                avisar(f"Aprendendo seu rosto: {len(juntos)} de 10. Vire um pouco a cabeça.")
            time.sleep(0.35)
    finally:
        c.release()
    if len(juntos) < 10:
        raise RuntimeError("Não consegui ver seu rosto direito. Tente com mais luz.")
    guardar_cadastro("rosto", juntos)


class Regra:
    """Só a decisão, sem câmera: fácil de testar."""

    def __init__(self, espera):
        self.espera, self.visto, self.livre_ate, self.estranhos, self.avisou = espera, None, 0.0, 0, False

    def ver(self, quem, agora):
        """None, 'avisar' ou 'bloquear'. Ao começar e a cada desbloqueio, 30 segundos de folga: dá tempo de desligar a sentinela se ela errar."""
        if self.visto is None:
            self.visto, self.livre_ate, self.estranhos, self.avisou = agora, agora + 30, 0, False
        if quem == "dono":
            self.visto, self.estranhos, self.avisou = agora, 0, False
            return None
        self.estranhos = self.estranhos + 1 if quem == "estranho" else 0
        falta = max(self.livre_ate, self.visto + self.espera) - agora
        if falta <= 0 or (self.estranhos >= 4 and agora >= self.livre_ate):
            return "bloquear"
        if falta <= 10 and not self.avisou:
            self.avisou = True
            return "avisar"
        return None


def tela_bloqueada():
    if sys.platform != "win32":
        return False
    u = ctypes.windll.user32
    u.OpenInputDesktop.restype = ctypes.c_void_p
    h = u.OpenInputDesktop(0, False, 0x0100)
    if not h:
        return True
    livre = u.SwitchDesktop(ctypes.c_void_p(h))
    u.CloseDesktop(ctypes.c_void_p(h))
    return not livre


class Sentinela:
    PASSO = 2.0

    def __init__(self, ao_evento, bloquear):
        self.avisar, self.bloquear = ao_evento, bloquear
        self._ligada = threading.Event()
        self.ativa = False
        threading.Thread(target=self._rodar, daemon=True).start()

    def ligar(self, sim):
        self._ligada.set() if sim else self._ligada.clear()

    def _rodar(self):
        motor = None
        while True:
            self._ligada.wait()
            dono = ler_cadastro("rosto")
            if dono is None:
                self._ligada.clear()
                self.avisar("sentinela", (False, "Cadastre seu rosto nos ajustes para ligar a sentinela."))
                continue
            try:
                motor = motor or Rostos()
                self._vigiar(motor, dono)
            except Exception:
                log.exception("sentinela")
                self.avisar("sentinela", (False, "A sentinela parou por um erro. O detalhe ficou no registro."))
                self._ligada.clear()
            self.ativa = False

    def _vigiar(self, motor, dono):
        cam, falhas, sem_camera = None, 0, False
        regra = Regra(guarda.config()["sentinela_segundos"])
        try:
            while self._ligada.is_set():
                if tela_bloqueada():  # solta a câmera enquanto está trancado
                    if cam:
                        cam.release()
                        cam = None
                    regra.visto = None
                    time.sleep(2)
                    continue
                if cam is None:
                    cam = camera()
                    if cam is None:
                        # câmera ocupada (uma chamada de vídeo, por exemplo) não tranca você para fora
                        if not sem_camera:
                            sem_camera, self.ativa = True, False
                            self.avisar("sentinela", (False, "A câmera está ocupada ou desligada. A sentinela volta sozinha quando ela voltar."))
                        regra.visto = None
                        self._ligada.wait(0)
                        time.sleep(8)
                        continue
                if sem_camera or not self.ativa:
                    sem_camera, self.ativa = False, True
                    self.avisar("sentinela", (True, ""))
                for _ in range(3):
                    cam.grab()  # descarta quadros velhos
                ok, q = cam.read()
                if not ok:
                    falhas += 1
                    if falhas >= 3:
                        cam.release()
                        cam, falhas = None, 0
                    time.sleep(1)
                    continue
                falhas = 0
                rostos = motor.achar(q)
                notas = [max(float(r @ d) for d in dono) for r in rostos]
                quem = "ninguem" if not notas else "dono" if max(notas) >= LIMITE_ROSTO else "estranho"
                self.avisar("rosto", quem)
                acao = regra.ver(quem, time.monotonic())
                if acao == "bloquear":
                    self.bloquear()
                    regra.visto = None
                    time.sleep(4)
                elif acao:
                    self.avisar("sumiu", None)
                time.sleep(self.PASSO)
        finally:
            if cam:
                cam.release()
            if not self._ligada.is_set():
                self.avisar("sentinela", (False, ""))
