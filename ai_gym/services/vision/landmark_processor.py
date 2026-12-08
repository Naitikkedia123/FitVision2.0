from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable

from ai_gym.detectors.squat import SquatDetector
from ai_gym.detectors.pushup import PushUpDetector
from ai_gym.detectors.biceps_curl import BicepsCurlDetector
from ai_gym.detectors.shoulder_press import ShoulderPressDetector
from ai_gym.detectors.lunges import LungesDetector
from ai_gym.detectors.calf_raise import CalfRaiseDetector
from ai_gym.detectors.march_in_place import MarchInPlaceDetector
from ai_gym.detectors.standing_knee_raise import StandingKneeRaiseDetector
from ai_gym.detectors.low_impact_jumping_jack import LowImpactJumpingJackDetector
from ai_gym.detectors.wall_sit import WallSitDetector
from ai_gym.detectors.standing_side_leg_raise import StandingSideLegRaiseDetector
from ai_gym.detectors.hamstring_curl import HamstringCurlDetector
from ai_gym.detectors.hip_extension import HipExtensionDetector
from ai_gym.detectors.glute_bridge import GluteBridgeDetector
from ai_gym.detectors.sit_to_stand import SitToStandDetector
from ai_gym.detectors.wall_push_up import WallPushUpDetector
from ai_gym.detectors.knee_push_up import KneePushUpDetector
from ai_gym.detectors.plank import PlankDetector

try:
    from shared.exercise_mapping import (
        EXERCISE_EXECUTION_MAP,
        get_trainer_exercise_type,
        is_trainer_supported,
    )
except ModuleNotFoundError:
    import sys
    from pathlib import Path

    project_root = Path(__file__).resolve().parents[3]

    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    from shared.exercise_mapping import (
        EXERCISE_EXECUTION_MAP,
        get_trainer_exercise_type,
        is_trainer_supported,
    )


@dataclass
class Landmark:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    visibility: float = 0.0
    presence: float = 0.0

    
class _LazyDetectorRegistry(dict):
    """
    Lazy detector dictionary preserving all 18 registered exercise keys on init
    while instantiating each detector object only when first accessed.
    """

    def __init__(self, factories: dict[str, Callable]):
        super().__init__({key: None for key in factories})
        self._factories = factories

    def _materialize(self, key: str):
        detector = super().__getitem__(key)
        if detector is None:
            factory = self._factories.get(key)
            if factory is None:
                raise KeyError(key)
            detector = factory()
            super().__setitem__(key, detector)
        return detector

    def __getitem__(self, key: str):
        return self._materialize(key)

    def get(self, key: str, default=None):
        if key not in self:
            return default
        return self._materialize(key)

    def is_instantiated(self, key: str) -> bool:
        return super().get(key) is not None


class LandmarkProcessor:
    """
    Backend-only exercise processor.

    The browser sends pose landmarks; this class never receives
    or processes camera frames.
    """

    _DETECTOR_FACTORIES: dict[str, Callable] = {
        "Squats": SquatDetector,
        "Push-ups": PushUpDetector,
        "Biceps Curls (Dumbbell)": BicepsCurlDetector,
        "Shoulder Press": ShoulderPressDetector,
        "Lunges": LungesDetector,
        "Calf Raises": CalfRaiseDetector,
        "March in Place": MarchInPlaceDetector,
        "Standing Knee Raises": StandingKneeRaiseDetector,
        "Low-Impact Jumping Jacks": LowImpactJumpingJackDetector,
        "Wall Sits": WallSitDetector,
        "Standing Side Leg Raises": StandingSideLegRaiseDetector,
        "Standing Hamstring Curls": HamstringCurlDetector,
        "Standing Hip Extensions": HipExtensionDetector,
        "Glute Bridges": GluteBridgeDetector,
        "Sit-to-Stands": SitToStandDetector,
        "Wall Push-Ups": WallPushUpDetector,
        "Knee Push-Ups": KneePushUpDetector,
        "Planks": PlankDetector,
    }

    def __init__(self):
        self._lock = threading.Lock()
        self._latest_metrics = None
        self._exercise_type = "Squats"

        # Lazy detector registry: keys are registered immediately, while
        # stateful detector instances are allocated only when first used.
        self._detectors = _LazyDetectorRegistry(self._DETECTOR_FACTORIES)
        self._paused = False

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self._paused = bool(paused)

    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    def set_exercise(self, exercise_type: str) -> None:
        if not isinstance(exercise_type, str):
            raise TypeError("exercise_type must be a string.")

        exercise_type = exercise_type.strip()

        if not exercise_type:
            raise ValueError("exercise_type cannot be empty.")

        if exercise_type in EXERCISE_EXECUTION_MAP:
            if not is_trainer_supported(exercise_type):
                raise ValueError(
                    f"Exercise '{exercise_type}' does not yet have "
                    "an AI GYM execution implementation."
                )

            trainer_exercise_type = get_trainer_exercise_type(
                exercise_type
            )

        elif exercise_type in self._detectors:
            trainer_exercise_type = exercise_type

        else:
            raise ValueError(
                f"Unsupported exercise: {exercise_type}"
            )

        if trainer_exercise_type not in self._detectors:
            raise ValueError(
                f"No detector registered for "
                f"'{trainer_exercise_type}'."
            )

        with self._lock:
            self._exercise_type = trainer_exercise_type

    def reset_current_exercise(self) -> None:
        """
        Reset the currently selected detector.

        This is called only when a new exercise/workout is
        actually configured. It must NOT be called on every
        0.25-second metrics update because detector state is
        required for rep counting.
        """

        with self._lock:
            detector = self._detectors.get(
                self._exercise_type
            )

            if detector is None:
                raise ValueError(
                    f"No detector registered for "
                    f"'{self._exercise_type}'."
                )

            reset_method = getattr(
                detector,
                "reset",
                None,
            )

            if callable(reset_method):
                reset_method()

            else:
                # Future-proof fallback:
                # if a newly added detector does not yet expose
                # reset(), create a fresh detector instance.
                factory = self._DETECTOR_FACTORIES.get(
                    self._exercise_type
                )

                if factory is None:
                    raise ValueError(
                        f"No detector factory registered for "
                        f"'{self._exercise_type}'."
                    )

                self._detectors[
                    self._exercise_type
                ] = factory()

            # The UI should not display metrics from the
            # previous exercise.
            self._latest_metrics = None

    def get_exercise(self) -> str:
        with self._lock:
            return self._exercise_type

    def set_latest_metrics(self, metrics: dict) -> None:
        with self._lock:
            self._latest_metrics = dict(metrics)

    def get_latest_metrics(self):
        with self._lock:
            if self._latest_metrics is None:
                return None

            return dict(self._latest_metrics)

    @staticmethod
    def _convert_landmarks(
        landmarks_data: list[dict],
    ):
        converted = []

        for item in landmarks_data:
            converted.append(
                Landmark(
                    x=float(item.get("x", 0.0)),
                    y=float(item.get("y", 0.0)),
                    z=float(item.get("z", 0.0)),
                    visibility=float(
                        item.get("visibility", 0.0)
                    ),
                    presence=float(
                        item.get("presence", 0.0)
                    ),
                )
            )

        return converted

    def process_landmarks(
        self,
        landmarks_data: list[dict] | None,
    ) -> dict:

        with self._lock:
            is_paused = self._paused

        if is_paused:
            metrics = {
                "pose_detected": bool(landmarks_data),
                "paused": True,
                "status": "Workout paused",
            }
            if self._latest_metrics:
                preserved = dict(self._latest_metrics)
                preserved.update(metrics)
                metrics = preserved
            self.set_latest_metrics(metrics)
            return metrics

        if not landmarks_data:
            metrics = {
                "pose_detected": False,
                "landmarks_visible": False,
                "tracking_state": "no_pose",
                "status": "Step into the camera view to begin tracking",
            }

            self.set_latest_metrics(metrics)

            return metrics

        landmarks = self._convert_landmarks(
            landmarks_data
        )

        exercise_type = self.get_exercise()

        detector = self._detectors.get(
            exercise_type
        )

        if detector is None:
            raise ValueError(
                f"No detector registered for "
                f"'{exercise_type}'."
            )

        metrics = dict(
            detector.process(landmarks) or {}
        )

        status_text = str(metrics.get("status") or "").strip().lower()
        body_hidden = any(
            marker in status_text
            for marker in (
                "not clearly visible",
                "unavailable",
                "invalid leg geometry",
            )
        )

        metrics["pose_detected"] = True
        metrics["landmarks_visible"] = not body_hidden
        metrics["tracking_state"] = (
            "body_not_visible" if body_hidden else "tracking"
        )

        self.set_latest_metrics(
            metrics
        )

        return metrics

    def process_landmark_batch(
        self,
        landmark_frames,
    ):

        latest_metrics = None

        if not landmark_frames:
            return self.process_landmarks(
                None
            )

        for frame in landmark_frames:

            landmarks = frame.get(
                "landmarks"
            )

            if landmarks:
                latest_metrics = (
                    self.process_landmarks(
                        landmarks
                    )
                )

            else:
                latest_metrics = (
                    self.process_landmarks(
                        None
                    )
                )

        return latest_metrics