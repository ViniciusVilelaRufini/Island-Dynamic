"""The service must use the hardened session, scoped to the selected account."""
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import FakeFace, unit_vec

import face_hello.antispoof as antispoof
import face_hello.camera as camera
from face_hello import i18n, service
from face_hello.store import FaceStore
from faceid import secure_auth
from faceid.session import BLINK

OWNER, OTHER = unit_vec(1), unit_vec(0, 1)


class Cam:
    released = 0

    def __init__(self, _):
        pass

    def open(self, timeout_s):
        pass

    def read(self):
        return np.zeros((4, 4, 3), np.uint8)

    def release(self):
        Cam.released += 1


@pytest.fixture
def rig(monkeypatch, tmp_path):
    Cam.released = 0
    store = FaceStore(tmp_path / "f.dat")
    store.add_profile("pessoa", OWNER)
    store.add_profile("outra", OTHER)
    store.update_settings(language="pt")
    monkeypatch.setattr(camera, "Camera", Cam)
    state = SimpleNamespace(face=OWNER, n=0, spoof=(0.9, (0, 0, 10, 10)))

    def process(_):
        state.n += 1
        return SimpleNamespace(ear=0.05 if state.n % 4 == 0 else 0.3, yaw_deg=0.0)

    model = SimpleNamespace(score_with_box=lambda _: state.spoof)
    monkeypatch.setattr(antispoof, "get_antispoof", lambda: model)
    real = secure_auth.SecureSession
    monkeypatch.setattr(secure_auth, "SecureSession", lambda *a, **k: real(*a, challenge=BLINK, **k))
    state.detector = SimpleNamespace(detect=lambda _: [FakeFace(state.face)])
    state.tracker, state.store = SimpleNamespace(process=process), store
    state.ids = {p.name: p.person_id for p in store.list_profiles()}
    return state


def run(rig, **kw):
    kw.setdefault("tracker", rig.tracker)
    kw.setdefault("target_person_id", rig.ids["pessoa"])
    return secure_auth.authenticate_blocking(rig.detector, rig.store, **kw)


def test_service_uses_the_hardened_path():
    assert service.authenticate_blocking is secure_auth.authenticate_blocking


def test_owner_unlocks_own_account(rig):
    seen = []
    r = run(rig, on_instruction=seen.append)
    assert r.success and r.name == "pessoa" and r.person_id == rig.ids["pessoa"]
    assert any("Pisque" in s for s in seen) and Cam.released == 1


def test_other_enrolled_person_cannot_open_the_owner_account(rig, monkeypatch):
    from faceid.session import Limits
    real = secure_auth.SecureSession
    monkeypatch.setattr(secure_auth, "SecureSession",
                        lambda *a, **k: _short(real(*a, **k), Limits(identify_s=0.05)))
    rig.face = OTHER
    r = run(rig)
    assert not r.success and r.biometric


def _short(session, limits):
    session.lim = limits
    return session


def test_photo_counts_towards_lockout(rig):
    rig.spoof = (0.1, (0, 0, 10, 10))
    r = run(rig)
    assert not r.success and r.biometric and "foto" in r.reason


@pytest.mark.parametrize("kw", [{"tracker": None}, {"target_person_id": None}, {"target_person_id": "x"}])
def test_missing_requirements_never_open_the_camera(rig, kw):
    r = run(rig, **kw)
    assert not r.success and not r.biometric and Cam.released == 0


def test_missing_antispoof_model_denies(rig, monkeypatch):
    monkeypatch.setattr(antispoof, "get_antispoof", lambda: None)
    r = run(rig)
    assert not r.success and not r.biometric


def test_every_failure_has_portuguese_text():
    for reason in ("timeout", "face_lost", "face_changed", "spoof", "antispoof_unavailable",
                   "not_enrolled", "error"):
        assert "secure_" + reason in i18n._CATALOG["pt"]
