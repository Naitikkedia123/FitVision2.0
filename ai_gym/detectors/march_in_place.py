import math
import time

from ai_gym.core.base_exercise import BaseExercise


class MarchInPlaceDetector(BaseExercise):
    """Tracks marching from adaptive knee lift without depending on foot landmarks."""

    MIN_VISIBILITY = 0.40
    RAISE_THRESHOLD = 0.15
    RELEASE_THRESHOLD = 0.06
    STEP_COOLDOWN_SECONDS = 0.20
    MARCH_TIMEOUT_SECONDS = 1.50

    def __init__(self):
        super().__init__(measurement_type="time")
        self.stage = "not_marching"
        self.duration_seconds = 0.0
        self._start_time = None
        self._accumulated_duration = 0.0
        self._left = False
        self._right = False
        self._baseline = {"left": None, "right": None}
        self._last_step_time = None
        self._last_knee = None
        self._last_valid_time = None

    def _lift(self, landmarks, side):
        hip_idx, knee_idx = (23, 25) if side == "left" else (24, 26)
        if min(getattr(landmarks[i], "visibility", 1.0) for i in (hip_idx, knee_idx)) < self.MIN_VISIBILITY:
            return None
        return landmarks[hip_idx].y - landmarks[knee_idx].y

    def _update(self, side, lift, scale):
        state = self._left if side == "left" else self._right
        normalized = lift / scale
        baseline = self._baseline[side]

        if baseline is None:
            # Cap initial baseline at 0.0 so a knee that is already lifted above
            # hip level on the very first frame still triggers marching detection.
            baseline = min(normalized, 0.0)
            self._baseline[side] = baseline
        elif not state and normalized < baseline + 0.10 and normalized <= 0.05:
            baseline = 0.98 * baseline + 0.02 * normalized
            self._baseline[side] = baseline

        change = max(0.0, normalized - baseline)
        event = False
        if not state and change >= self.RAISE_THRESHOLD:
            state = True
            event = True
        elif state and change <= self.RELEASE_THRESHOLD:
            state = False

        if side == "left":
            self._left = state
        else:
            self._right = state

        return event, change

    def process(self, landmarks):
        now = time.monotonic()
        if landmarks is None or len(landmarks) < 27:
            self._handle_missing_frame(now)
            return {
                "duration_seconds": round(self.duration_seconds, 2),
                "stage": self.stage,
                "status": "Landmarks unavailable",
            }

        left = self._lift(landmarks, "left")
        right = self._lift(landmarks, "right")
        if left is None and right is None:
            self._handle_missing_frame(now)
            return {
                "duration_seconds": round(self.duration_seconds, 2),
                "stage": self.stage,
                "status": "Knees not clearly visible",
            }

        scale = 0.25
        if len(landmarks) > 11 and min(getattr(landmarks[i], "visibility", 1.0) for i in (11, 23)) >= self.MIN_VISIBILITY:
            scale = max(
                math.hypot(landmarks[11].x - landmarks[23].x, landmarks[11].y - landmarks[23].y),
                0.08,
            )

        events = []
        changes = {}
        if left is not None:
            event, change = self._update("left", left, scale)
            changes["left"] = change
            if event:
                events.append("left")
        if right is not None:
            event, change = self._update("right", right, scale)
            changes["right"] = change
            if event:
                events.append("right")

        if events and (self._last_step_time is None or now - self._last_step_time >= self.STEP_COOLDOWN_SECONDS):
            knee = events[0]
            self._last_step_time = now
            self._last_knee = knee
            self._last_valid_time = now
            if self._start_time is None:
                self._start_time = now
            self.stage = "marching"
        elif self._last_valid_time is None and self._start_time is not None:
            self._last_valid_time = now

        if self._start_time is not None:
            if self._last_step_time is not None and now - self._last_step_time <= self.MARCH_TIMEOUT_SECONDS:
                self.duration_seconds = self._accumulated_duration + now - self._start_time
                self.stage = "marching"
            else:
                self._pause(now)

        return {
            "duration_seconds": round(self.duration_seconds, 2),
            "stage": self.stage,
            "left_knee_lift": round(changes.get("left", 0.0), 3),
            "right_knee_lift": round(changes.get("right", 0.0), 3),
            "knee_lift": round(max(changes.values()) if changes else 0.0, 3),
            "last_knee": self._last_knee,
            "status": "Keep marching" if self.stage == "marching" else "Lift your knees and march",
        }

    def _handle_missing_frame(self, now):
        if self._start_time is None:
            return
        if self._last_step_time is not None and now - self._last_step_time <= self.MARCH_TIMEOUT_SECONDS:
            self.duration_seconds = self._accumulated_duration + now - self._start_time
            return
        self._pause(now)

    def _pause(self, now):
        if self._start_time is not None:
            self._accumulated_duration += now - self._start_time
        self._start_time = None
        self.duration_seconds = self._accumulated_duration
        self.stage = "not_marching"

    def reset(self):
        self.reset_common_state()
        self.stage = "not_marching"
        self.duration_seconds = 0.0
        self._start_time = None
        self._accumulated_duration = 0.0
        self._left = False
        self._right = False
        self._baseline = {"left": None, "right": None}
        self._last_step_time = None
        self._last_knee = None
        self._last_valid_time = None
