"""The hardened session must deny every shortcut. No camera or real model is used."""
from types import SimpleNamespace

import pytest
from conftest import FakeFace, unit_vec

from faceid.session import BLINK, CHALLENGE, FAILED, SUCCESS, TURN, VERIFY, SecureSession

OWNER, OTHER = unit_vec(1), unit_vec(0, 1)
BOX = (0, 0, 100, 100)


class Rig:
    """One fake object plays detector, tracker, anti-spoof model and clock."""

    def __init__(self, challenge=BLINK, **kw):
        self.now, self.face, self.metrics, self.spoof = 0.0, None, None, (0.9, BOX)
        kw.setdefault("antispoof", self)
        self.s = SecureSession(self, self, kw["antispoof"], kw.get("templates", [OWNER]),
                               clock=lambda: self.now, challenge=challenge, rivals=kw.get("rivals", ()))

    def detect(self, _):
        return [self.face] if self.face else []

    def process(self, _):
        return self.metrics

    def score_with_box(self, _):
        return self.spoof

    def feed(self, who=OWNER, n=1, ear=0.3, yaw=0.0, box=BOX, dt=0.05, nose=None):
        for _ in range(n):
            self.now += dt
            self.face = None if who is None else FakeFace(who, bbox=box)
            if self.face:  # a real nose moves with the head; pass nose= to fake a flat picture
                self.face.kps[2][0] += 20 * (yaw * 0.0075 if nose is None else nose)
            self.metrics = SimpleNamespace(ear=ear, yaw_deg=yaw)
            self.s.feed(None)
        return self.s

    def blink(self, who=OWNER):
        self.feed(who, ear=0.05)
        self.feed(who, ear=0.3)

    def to_verify(self):
        self.feed(n=3)
        self.blink()
        self.blink()
        assert self.s.phase == VERIFY


def test_owner_blinks_and_unlocks():
    r = Rig()
    r.to_verify()
    assert r.feed(n=3).phase == SUCCESS


@pytest.mark.parametrize("yaw", [30, -30])
def test_owner_turns_and_unlocks(yaw):
    r = Rig(TURN)
    r.feed(n=3)
    r.feed(yaw=yaw)
    assert r.s.phase == VERIFY
    r.feed(yaw=yaw, n=5)
    assert r.s.phase == VERIFY, "must face the camera again"
    assert r.feed(n=3).phase == SUCCESS


def test_stranger_never_reaches_challenge():
    r = Rig()
    r.feed(OTHER, n=300)
    assert (r.s.phase, r.s.reason) == (FAILED, "timeout")


def test_still_photo_never_passes_challenge():
    r = Rig()
    r.feed(n=300)
    assert (r.s.phase, r.s.reason) == (FAILED, "timeout")


def test_stranger_cannot_do_the_challenge_for_the_owner():
    r = Rig()
    r.feed(n=3)
    for _ in range(3):
        r.blink(OTHER)
    assert (r.s.phase, r.s.reason) == (FAILED, "face_changed")
    assert r.s.blinks == 0


def test_covering_the_camera_fails():
    r = Rig()
    r.to_verify()
    r.feed(None, n=12)
    assert (r.s.phase, r.s.reason) == (FAILED, "face_lost")


def test_jump_to_another_place_fails():
    r = Rig()
    r.feed(n=3)
    r.feed(box=(300, 0, 400, 100))
    assert (r.s.phase, r.s.reason) == (FAILED, "face_changed")


def test_short_dropout_is_tolerated():
    r = Rig()
    r.feed(n=3)
    r.feed(None, n=2)
    assert r.s.phase == CHALLENGE


def test_spoof_is_rejected():
    r = Rig()
    r.to_verify()
    r.spoof = (0.1, BOX)
    r.feed(n=4)
    assert (r.s.phase, r.s.reason) == (FAILED, "spoof")


def test_photo_is_rejected_before_any_challenge():
    r = Rig()
    r.spoof = (0.1, BOX)
    r.feed(n=4)
    assert (r.s.phase, r.s.reason) == (FAILED, "spoof")


def test_isolated_bad_scores_do_not_reject_the_owner():
    r = Rig()
    for i in range(12):
        r.spoof = (0.1 if i % 4 == 0 else 0.9, BOX)
        r.feed()
    assert r.s.phase == CHALLENGE


@pytest.mark.parametrize("nose", [0.0, 0.3])
def test_tilting_a_flat_photo_is_not_a_head_turn(nose):
    r = Rig(TURN)
    r.feed(n=3, nose=nose)
    r.feed(n=300, yaw=40, nose=nose)
    assert (r.s.phase, r.s.reason) == (FAILED, "timeout")


@pytest.mark.parametrize("spoof", [None, (0.9, (300, 0, 400, 100)), (float("nan"), BOX)])
def test_inconclusive_antispoof_never_unlocks(spoof):
    r = Rig()
    r.to_verify()
    r.spoof = spoof
    assert r.feed(n=200).phase == FAILED


def test_identity_is_required_in_the_final_check():
    r = Rig()
    r.to_verify()
    assert r.feed(OTHER, n=200).phase == FAILED


@pytest.mark.parametrize("kw,reason", [({"antispoof": None}, "antispoof_unavailable"),
                                       ({"templates": []}, "not_enrolled")])
def test_missing_prerequisites_fail_closed(kw, reason):
    r = Rig(**kw)
    r.feed(n=5)
    assert (r.s.phase, r.s.reason) == (FAILED, reason)


def test_model_error_fails_closed():
    r = Rig()
    r.to_verify()
    r.s._antispoof = SimpleNamespace(score_with_box=lambda _: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        r.feed()
    assert r.feed(n=5).phase == FAILED


def test_half_closed_eye_jitter_is_not_a_blink():
    r = Rig()
    r.feed(n=3)
    for _ in range(10):
        r.feed(ear=0.15)
        r.feed(ear=0.17)
    assert r.s.blinks == 0


@pytest.mark.parametrize("rival,phase", [(unit_vec(1, 0.1), FAILED), (OTHER, SUCCESS)])
def test_owner_must_clearly_beat_other_enrolled_people(rival, phase):
    r = Rig(rivals=[rival])
    r.feed(n=3)
    for _ in range(120):
        r.blink()
    assert r.s.phase == phase
