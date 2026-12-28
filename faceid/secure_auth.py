"""SecureSession behind the interface the sign-in service expects."""
from __future__ import annotations

import logging
import time

from face_hello.auth import AuthResult
from face_hello.i18n import t

from .session import BLINK, CHALLENGE, IDENTIFY, SUCCESS, SecureSession

_log = logging.getLogger("facehello")


def _instruction(session: SecureSession, lang: str) -> str:
    if session.phase == IDENTIFY:
        return t("face_camera", lang)
    if session.phase == CHALLENGE:
        if session.challenge == BLINK:
            need = session.lim.blinks
            return t("blink_prompt", lang, need=need, cur=session.blinks, tot=need)
        return t("turn_any", lang)
    return t("face_camera", lang)


def authenticate_blocking(detector, store, on_instruction=None, camera_timeout_s: float = 8.0,
                          tracker=None, *, target_person_id=None, cancelled=None) -> AuthResult:
    """Drop-in for face_hello.auth.authenticate_blocking. The target must also beat everyone else."""
    from face_hello.antispoof import get_antispoof
    from face_hello.camera import Camera, camera_source

    settings = store.get_settings()
    lang = settings["language"]
    if target_person_id is None:
        return AuthResult(False, t("select_account", lang))
    everyone = store.list_profiles()
    profiles = [p for p in everyone if p.person_id == target_person_id]
    rivals = [p.embedding for p in everyone if p.person_id != target_person_id]
    if not profiles:
        return AuthResult(False, t("no_enrolled", lang))
    if tracker is None:  # without liveness there is no face sign-in
        return AuthResult(False, t("liveness_unavailable", lang))

    def stopped() -> bool:
        return cancelled is not None and cancelled.is_set()

    if stopped():
        return AuthResult(False, t("incomplete", lang))
    started = time.perf_counter()
    cam = Camera(camera_source(settings))
    try:
        cam.open(timeout_s=camera_timeout_s)
        opened = time.perf_counter()
        session = SecureSession(detector, tracker, get_antispoof(), [p.embedding for p in profiles],
                                rivals=rivals)
        last = None
        while not session.done:
            frame = cam.read()
            if stopped():
                return AuthResult(False, t("incomplete", lang))
            session.feed(frame)
            text = _instruction(session, lang)
            if on_instruction is not None and not session.done and text != last:
                last = text
                on_instruction(text)
    finally:
        cam.release()
    _log.info("secure session: %s %s, camera %.1fs, scan %.1fs", session.phase, session.reason,
              opened - started, time.perf_counter() - opened)
    if session.phase == SUCCESS:
        return AuthResult(True, t("auth_pass", lang), profiles[0].name, session.similarity,
                          biometric=True, person_id=target_person_id)
    infrastructure = session.reason in ("antispoof_unavailable", "not_enrolled", "error")
    return AuthResult(False, t("secure_" + session.reason, lang), None, session.similarity,
                      biometric=not infrastructure)
