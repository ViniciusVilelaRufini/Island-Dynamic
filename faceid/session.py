"""Hardened authentication state machine.

Upstream runs the liveness challenge without checking whose face performs it, and skips
anti-spoofing after a run of frames without a face. Here identity is checked before, during
and after the challenge, and every uncertain outcome is a denial.

    identify -> challenge -> verify -> success
    (any phase) -> failed
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass

from face_hello.auth import _same_face_region
from face_hello.enroll import _yaw_ratio
from face_hello.matcher import best_match

IDENTIFY, CHALLENGE, VERIFY, SUCCESS, FAILED = "identify", "challenge", "verify", "success", "failed"
BLINK, TURN = "blink", "turn"


@dataclass(frozen=True)
class Limits:
    match: float = 0.45
    # A turned head scores lower against frontal templates.
    match_turned: float = 0.30
    # The owner must beat every other enrolled person by this much.
    margin: float = 0.05
    spoof: float = 0.55
    frames: int = 3
    ear_closed: float = 0.16
    # Eyes must be clearly open between blinks, so jitter around one value is not a blink.
    ear_open: float = 0.21
    blinks: int = 2
    yaw_turn: float = 25.0
    yaw_front: float = 15.0
    # How far the nose must slide between the eyes. Tilting a flat photo changes its apparent
    # angle but not this ratio; a real head at 25 degrees moves it by about 0.19.
    parallax: float = 0.17
    identify_s: float = 10.0
    challenge_s: float = 8.0
    verify_s: float = 5.0
    face_gap_s: float = 0.4
    max_spoof_fails: int = 4


class SecureSession:
    """Feed frames until `done`. detector/tracker/antispoof are injected for testing."""

    def __init__(self, detector, tracker, antispoof, templates, limits=Limits(), clock=time.monotonic,
                 challenge=None, rivals=()):
        self._detector, self._tracker, self._antispoof = detector, tracker, antispoof
        self._templates, self.lim, self._clock = templates, limits, clock
        self._rivals = list(rivals)
        self.challenge = challenge or random.choice([BLINK, TURN])
        self.phase = IDENTIFY
        self.reason = ""
        self.similarity = 0.0
        self.blinks = 0
        self._since = self._last_face = clock()
        self._good = self._spoof_fails = 0
        self._box = None
        self._closed = False
        self._ratio = 0.0
        if not templates:
            self._fail("not_enrolled")
        elif antispoof is None:
            self._fail("antispoof_unavailable")

    @property
    def done(self) -> bool:
        return self.phase in (SUCCESS, FAILED)

    def _fail(self, reason: str) -> None:
        self.phase, self.reason = FAILED, reason

    def _enter(self, phase: str) -> None:
        self.phase, self._since, self._good = phase, self._clock(), 0

    def feed(self, frame) -> None:
        if self.done:
            return
        try:
            self._feed(frame)
        except Exception:  # noqa: BLE001 an unexpected error must never unlock
            self._fail("error")
            raise

    def _feed(self, frame) -> None:
        now = self._clock()
        limit = {IDENTIFY: self.lim.identify_s, CHALLENGE: self.lim.challenge_s, VERIFY: self.lim.verify_s}
        if now - self._since > limit[self.phase]:
            self._fail("timeout")
            return

        faces = self._detector.detect(frame)
        if not faces:
            self._good = 0
            if self.phase != IDENTIFY and now - self._last_face > self.lim.face_gap_s:
                self._fail("face_lost")
            return
        face = max(faces, key=lambda f: f.area)
        box = tuple(face.bbox)
        moved = self._box is not None and not _same_face_region(self._box, box)
        self._box, self._last_face = box, now
        if moved:
            if self.phase != IDENTIFY:
                self._fail("face_changed")
                return
            self._good = 0

        metrics = self._tracker.process(frame)
        _, self.similarity = best_match(face.embedding, self._templates)
        if self._rivals and self.similarity - best_match(face.embedding, self._rivals)[1] < self.lim.margin:
            self.similarity = 0.0  # looks at least as much like someone else
        frontal = metrics is not None and abs(metrics.yaw_deg) <= self.lim.yaw_front
        genuine = frontal and self._is_genuine(frame, box)  # the model only suits frontal faces
        if self.done:
            return
        if self.phase == IDENTIFY:
            self._good = self._good + 1 if genuine and self.similarity >= self.lim.match else 0
            if self._good >= self.lim.frames:
                self._ratio = _yaw_ratio(face)
                self._enter(CHALLENGE)
        elif self.phase == CHALLENGE:
            self._feed_challenge(metrics, face)
        elif frontal:  # otherwise still turning back; the phase timeout bounds this
            self._good = self._good + 1 if genuine and self.similarity >= self.lim.match else 0
            if self._good >= self.lim.frames:
                self.phase = SUCCESS

    def _is_genuine(self, frame, box) -> bool:
        """Checked in every phase. Repeated photo-like frames in a row end the attempt."""
        scored = self._antispoof.score_with_box(frame)
        if scored is None or not _same_face_region(scored[1], box):
            return False
        if self.lim.spoof <= scored[0] <= 1.0:
            self._spoof_fails = 0
            return True
        self._spoof_fails += 1
        if self._spoof_fails >= self.lim.max_spoof_fails:
            self._fail("spoof")
        return False

    def _feed_challenge(self, m, face) -> None:
        turned = m is None or abs(m.yaw_deg) > self.lim.yaw_front
        if self.similarity < (self.lim.match_turned if turned else self.lim.match):
            self._good += 1  # consecutive frames that do not look like the owner
            if self._good >= self.lim.frames:
                self._fail("face_changed")
            return
        self._good = 0
        if m is None:
            return
        if self.challenge == TURN:
            if (abs(m.yaw_deg) >= self.lim.yaw_turn
                    and abs(_yaw_ratio(face) - self._ratio) >= self.lim.parallax):
                self._enter(VERIFY)
            return
        if m.ear < self.lim.ear_closed:
            self._closed = True
        elif self._closed and m.ear > self.lim.ear_open:
            self._closed = False
            self.blinks += 1
            if self.blinks >= self.lim.blinks:
                self._enter(VERIFY)
