"""Test window: enrol a face and try the unlock. It never touches the Windows sign-in.

Run from the repository root:  python -m faceid.demo [--camera N]
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import threading

from PySide6.QtCore import QRect, Qt, QThread, QTime, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
                               QWidget)

from face_hello import config
from face_hello.store import FaceStore

from .island import FAILED as I_FAILED
from .island import IDLE, SCANNING, SUCCESS as I_SUCCESS, Island
from .session import BLINK, CHALLENGE, IDENTIFY, SUCCESS, SecureSession

NAME = "demo"
STORE_PATH = config.DATA_DIR / "demo_faces.dat"  # separate from the store used for sign-in
SAMPLES = 8
CAMERA_LINGER_S = 20  # the webcam takes 4 to 7 s to start, so keep it on between attempts

ENROLL_HINTS = {
    "too_dark": "Está escuro. Acenda uma luz", "too_bright": "Muita luz no rosto",
    "too_close": "Afaste-se um pouco", "too_small": "Chegue mais perto",
    "off_center": "Centralize o rosto", "low_score": "Fique parado um instante",
    "face_straight": "Olhe de frente para a câmera", "turn_head": "Vire um pouco o rosto",
}
FAIL_TEXT = {
    "timeout": "Não reconhecido", "face_lost": "Seu rosto saiu da câmera",
    "face_changed": "O rosto mudou durante a verificação", "spoof": "Parece uma foto ou tela",
    "not_enrolled": "Cadastre seu rosto primeiro",
    "antispoof_unavailable": "Proteção contra fotos indisponível",
}


class Worker(QThread):
    """Owns the models and the camera. One long-lived thread, one job at a time."""

    ready = Signal()
    camera_on = Signal()
    frame = Signal(QImage)
    message = Signal(str)
    finished_job = Signal(bool, str)

    def __init__(self, camera: int):
        super().__init__()
        self._camera, self._job, self._cam = camera, None, None
        self._wake, self._cancel, self._quit = threading.Event(), threading.Event(), False

    def submit(self, job: str) -> None:
        self._cancel.clear()
        self._job = job
        self._wake.set()

    def cancel(self) -> None:
        self._cancel.set()

    def stop(self) -> None:
        self._quit = True
        self._cancel.set()
        self._wake.set()

    def run(self) -> None:
        try:
            from face_hello.antispoof import get_antispoof
            from face_hello.detector import FaceDetector
            from face_hello.liveness import FaceMeshTracker

            self._detector = FaceDetector()
            self._detector.load()
            self._tracker = FaceMeshTracker()  # reused: closing one blocks for about 40 s
            self._antispoof = get_antispoof()
        except Exception as e:  # noqa: BLE001
            logging.exception("model loading failed")
            self.message.emit(f"Erro ao carregar os modelos: {e}")
            return
        self.ready.emit()
        while True:
            if not self._wake.wait(CAMERA_LINGER_S if self._cam else None):
                self._release_camera()
                continue
            self._wake.clear()
            if self._quit:
                self._release_camera()
                return
            try:
                ok, text = self._run_job(self._job)
            except Exception as e:  # noqa: BLE001
                logging.exception("job failed")
                ok, text = False, f"Erro: {e}"
                self._release_camera()
            self.finished_job.emit(ok, text)

    def _run_job(self, job: str) -> tuple[bool, str]:
        from face_hello.camera import Camera

        store = FaceStore(STORE_PATH).load()
        if job == "unlock" and store.is_empty():
            return False, FAIL_TEXT["not_enrolled"]
        cam = self._open_camera()
        self.camera_on.emit()
        return self._enroll(cam, store) if job == "enroll" else self._unlock(cam, store)

    def _open_camera(self):
        from face_hello.camera import Camera

        if self._cam is None:
            self.message.emit("Ligando a câmera, aguarde…")
            cam = Camera(self._camera)
            try:
                cam.open(timeout_s=20)
            except RuntimeError as e:
                raise RuntimeError("a câmera não ligou. Feche outros programas que a usem "
                                   "ou reconecte o cabo USB") from e
            self._cam = cam
        else:
            for _ in range(5):  # drop frames buffered since the last attempt
                self._cam.read()
        return self._cam

    def _release_camera(self) -> None:
        if self._cam is not None:
            self._cam.release()
            self._cam = None

    def _frames(self, cam):
        while not self._cancel.is_set():
            frame = cam.read()
            view = frame[:, ::-1].copy()  # mirrored, for display only
            h, w = view.shape[:2]
            self.frame.emit(QImage(view.data, w, h, 3 * w, QImage.Format_BGR888).copy())
            yield frame

    def _enroll(self, cam, store) -> tuple[bool, str]:
        from face_hello.enroll import Enroller

        # A frontal template, then one with the head slightly turned.
        for step, (mode, title) in enumerate((("base", "Olhe para a câmera"),
                                              ("angle", "Agora vire um pouco o rosto"))):
            enroller = Enroller(SAMPLES)
            for frame in self._frames(cam):
                faces = self._detector.detect(frame)
                if len(faces) != 1:
                    self.message.emit("Só uma pessoa na câmera, por favor" if faces else "Procurando seu rosto…")
                    continue
                ok, why = enroller.evaluate(faces[0], frame, mode)
                if ok:
                    enroller.add(faces[0])
                    self.message.emit(f"{title}  {enroller.collected}/{SAMPLES}")
                else:
                    self.message.emit(ENROLL_HINTS.get(why, title))
                if enroller.done:
                    break
            if not enroller.done:
                return False, "Cadastro cancelado"
            store.add_profile(NAME, enroller.result(), replace=step == 0)
        store.save()  # only a complete enrolment replaces the previous one
        return True, "Rosto cadastrado"

    def _unlock(self, cam, store) -> tuple[bool, str]:
        session = SecureSession(self._detector, self._tracker, self._antispoof, store.embeddings())
        for frame in self._frames(cam):
            session.feed(frame)
            if session.done:
                break
            if session.phase == IDENTIFY:
                text = "Procurando seu rosto…"
            elif session.phase == CHALLENGE:
                text = (f"Pisque duas vezes  {session.blinks}/2" if session.challenge == BLINK
                        else "Vire o rosto para um lado")
            else:
                text = "Olhe para a câmera"
            self.message.emit(text)
        logging.info("result=%s reason=%s similarity=%.2f", session.phase, session.reason, session.similarity)
        if session.phase == SUCCESS:
            return True, "Reconhecido"
        return False, FAIL_TEXT.get(session.reason, "Cancelado")


class Preview(QWidget):
    """Round live view of the camera."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(230, 230)
        self._image = None

    def show_frame(self, image: QImage) -> None:
        self._image = image
        self.update()

    def paintEvent(self, _):
        if self._image is None:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        circle = self.rect().adjusted(3, 3, -3, -3)
        path = QPainterPath()
        path.addEllipse(circle)
        p.setClipPath(path)
        side = min(self._image.width(), self._image.height())
        p.drawImage(circle, self._image, QRect((self._image.width() - side) // 2,
                                               (self._image.height() - side) // 2, side, side))
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 200), 3))
        p.drawEllipse(circle)


class Window(QWidget):
    def __init__(self, worker: Worker):
        super().__init__()
        self.setWindowTitle("Face ID: janela de teste (não altera o login)")
        self.resize(960, 600)
        self._worker, self._busy = worker, True
        self.island = Island(self)
        self.clock = QLabel(alignment=Qt.AlignCenter, styleSheet="color:white;font:600 76px 'Segoe UI'")
        self.preview = Preview(self)
        self.preview.hide()
        self.status = QLabel("Carregando…", alignment=Qt.AlignCenter,
                             styleSheet="color:white;font:20px 'Segoe UI'")
        self.enroll_btn = QPushButton("Cadastrar rosto", clicked=self._enroll)
        self.unlock_btn = QPushButton("Testar desbloqueio", clicked=lambda: self._start("unlock"))
        self.cancel_btn = QPushButton("Cancelar", clicked=worker.cancel)
        self.delete_btn = QPushButton("Apagar cadastro", clicked=self._delete)
        self.setStyleSheet("QPushButton{color:white;background:rgba(255,255,255,38);border:0;"
                           "border-radius:18px;padding:10px 20px;font:15px 'Segoe UI'}"
                           "QPushButton:hover{background:rgba(255,255,255,64)}"
                           "QPushButton:focus{border:2px solid white}"
                           "QPushButton:disabled{color:rgba(255,255,255,90)}")
        buttons = QHBoxLayout()
        buttons.addStretch()
        for b in (self.enroll_btn, self.unlock_btn, self.cancel_btn, self.delete_btn):
            buttons.addWidget(b)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 200, 24, 32)
        layout.addWidget(self.clock)
        layout.addWidget(self.preview, alignment=Qt.AlignCenter)
        layout.addStretch()
        layout.addWidget(self.status)
        layout.addSpacing(20)
        layout.addLayout(buttons)

        self._collapse = QTimer(self, singleShot=True, interval=2200, timeout=lambda: self.island.set_state(IDLE))
        QTimer(self, interval=1000, timeout=self._tick).start()
        self._tick()
        self._refresh()
        worker.ready.connect(self._on_ready)
        worker.message.connect(self.status.setText)
        worker.camera_on.connect(self._on_camera_on)
        worker.frame.connect(self.preview.show_frame)
        worker.finished_job.connect(self._on_finished)

    def _tick(self) -> None:
        self.clock.setText(QTime.currentTime().toString("HH:mm"))

    def _refresh(self) -> None:
        enrolled = STORE_PATH.exists()
        self.enroll_btn.setDisabled(self._busy)
        self.unlock_btn.setDisabled(self._busy or not enrolled)
        self.delete_btn.setDisabled(self._busy or not enrolled)
        self.cancel_btn.setDisabled(not self._busy)

    def _on_ready(self) -> None:
        self._busy = False
        self.status.setText("Pronto para testar" if STORE_PATH.exists() else "Comece cadastrando seu rosto")
        self._refresh()

    def _enroll(self) -> None:
        if STORE_PATH.exists() and QMessageBox.question(
                self, "Cadastrar de novo", "Substituir o rosto já cadastrado?") != QMessageBox.Yes:
            return
        self._start("enroll")

    def _start(self, job: str) -> None:
        self._collapse.stop()
        self._busy = True
        self._refresh()
        self.island.set_state(IDLE)
        self._worker.submit(job)

    def _on_camera_on(self) -> None:
        self.clock.hide()
        self.preview.show()
        self.island.set_state(SCANNING)

    def _on_finished(self, ok: bool, text: str) -> None:
        self._busy = False
        self.status.setText(text)
        self.island.set_state(I_SUCCESS if ok else I_FAILED)
        self.preview.hide()
        self.clock.show()
        self._collapse.start()
        self._refresh()

    def _delete(self) -> None:
        if QMessageBox.question(self, "Apagar cadastro",
                                "Apagar os dados do seu rosto deste teste?") == QMessageBox.Yes:
            STORE_PATH.unlink(missing_ok=True)
            self.status.setText("Cadastro apagado")
            self._refresh()

    def resizeEvent(self, _):
        self.island.move((self.width() - self.island.width()) // 2, 6)

    def paintEvent(self, _):
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#1d3557"))
        g.setColorAt(1, QColor("#457b9d"))
        QPainter(self).fillRect(self.rect(), g)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--camera", type=int, default=0)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    app = QApplication(sys.argv[:1])
    worker = Worker(args.camera)
    window = Window(worker)
    window.show()
    worker.start()
    code = app.exec()
    worker.stop()
    worker.wait(3000)
    # MediaPipe's native shutdown blocks for about 40 s; the camera is already released.
    os._exit(code)


if __name__ == "__main__":
    main()
