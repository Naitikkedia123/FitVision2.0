from pathlib import Path
from typing import Any
import gc
import logging
import os
import threading

import psutil
import joblib

from ml.prediction import DosagePrediction, Week1DosagePredictor
from models.user_profile import UserProfile
from model_downloader import ensure_model_available

logger = logging.getLogger(__name__)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


SETS_MODEL_PATH = (
    PROJECT_ROOT / "models" / "sets_model_uncompressed.joblib"
)

REPS_MODEL_PATH = (
    PROJECT_ROOT / "models" / "reps_model_uncompressed.joblib"
)

DURATION_MODEL_PATH = (
    PROJECT_ROOT / "models" / "duration_model.joblib"
)


class MLDosagePredictor(Week1DosagePredictor):
    """
    Production dosage predictor using the trained ML models.

    Models are downloaded from Hugging Face only when they
    are actually needed.

    The predictor produces raw continuous predictions.
    DosageValidator remains responsible for enforcing the
    final dosage constraints.

    For production plan generation, predict_batch() is used
    so that only one large ML model is resident in memory
    at a time.
    """

    def __init__(
        self,
        sets_model_path: str | Path = SETS_MODEL_PATH,
        reps_model_path: str | Path = REPS_MODEL_PATH,
        duration_model_path: str | Path = DURATION_MODEL_PATH,
    ):
        self.sets_model_path = Path(sets_model_path)
        self.reps_model_path = Path(reps_model_path)
        self.duration_model_path = Path(duration_model_path)

        # Models are loaded lazily for single-exercise `predict()` calls.
        # Concurrent calls share this guard so model lazy-loading stays safe.
        self.sets_bundle: dict[str, Any] | None = None
        self.reps_bundle: dict[str, Any] | None = None
        self.duration_bundle: dict[str, Any] | None = None
        self._predict_lock = threading.RLock()

        logger.debug("MLDosagePredictor initialized")

    @staticmethod
    def _load_model(
        model_path: str | Path,
        model_name: str,
    ) -> dict[str, Any]:
        """
        Download the requested model if necessary and load it.

        IMPORTANT:
        The model must be downloaded BEFORE checking whether
        the local file exists.

        mmap_mode="r" is used so uncompressed joblib models
        can be memory-mapped instead of fully copied into RAM.
        """

        path = Path(model_path)
        logger.debug("Ensuring model is available: %s (%s)", model_name, path)

        resolved_path = ensure_model_available(
            path.name,
            target_dir=path.parent,
        )

        if not resolved_path.exists():
            raise FileNotFoundError(
                f"{model_name} model not found: {resolved_path}"
            )

        file_size_mb = resolved_path.stat().st_size / (1024 ** 2)
        process = psutil.Process(os.getpid())
        rss_gb = process.memory_info().rss / (1024 ** 3)
        logger.info(
            "Loading %s model (%.1f MB, RSS=%.2f GB)",
            model_name,
            file_size_mb,
            rss_gb,
        )

        bundle = joblib.load(
            resolved_path,
            mmap_mode="r",
        )

        required_keys = {
            "model",
            "preprocessor",
            "feature_columns",
        }

        missing_keys = required_keys - set(bundle.keys())
        if missing_keys:
            raise ValueError(
                f"{model_name} model is missing keys: "
                f"{sorted(missing_keys)}"
            )

        return bundle

    @staticmethod
    def _build_features(
        user: UserProfile,
        exercise: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Build the feature dictionary expected by the ML models.
        """

        if not user.user_id:
            # user_id is not an ML feature, but this helps catch
            # accidentally incomplete production profiles.
            pass

        height_m = user.height_cm / 100.0

        bmi = user.weight_kg / (height_m ** 2)

        features = {
            "age": user.age,
            "height_cm": user.height_cm,
            "weight_kg": user.weight_kg,
            "bmi": bmi,
            "fitness_level": user.fitness_level,
            "activity_level": user.activity_level,
            "workout_time_min": user.workout_time_min,
            "difficulty": exercise["difficulty"],
            "impact_level": exercise["impact_level"],
            "knee_flexion_level": exercise[
                "knee_flexion_level"
            ],
            "hip_load_level": exercise["hip_load_level"],
            "shoulder_overhead_required": int(
                exercise["shoulder_overhead_required"]
            ),
            "wrist_weight_bearing": int(
                exercise["wrist_weight_bearing"]
            ),
            "back_load_level": exercise["back_load_level"],
            "ankle_load_level": exercise["ankle_load_level"],
            "floor_required": int(
                exercise["floor_required"]
            ),
            "single_leg": int(
                exercise["single_leg"]
            ),
            "goal": user.goal,
            "exercise_id": exercise["id"],
            "measurement_type": exercise["measurement_type"],
        }

        return features

    @staticmethod
    def _predict_batch_values(
        bundle: dict[str, Any],
        feature_rows: list[dict[str, Any]],
    ) -> list[float]:
        """Run vectorized preprocessing and model prediction for one or more rows."""
        if not feature_rows:
            return []

        import pandas as pd

        feature_columns = bundle["feature_columns"]
        dataframe = pd.DataFrame(feature_rows)[feature_columns]
        encoded = bundle["preprocessor"].transform(dataframe)
        raw_predictions = bundle["model"].predict(encoded)

        if len(raw_predictions) != len(feature_rows):
            raise RuntimeError(
                "ML model returned an unexpected number of predictions."
            )

        return [float(value) for value in raw_predictions]

    @classmethod
    def _predict(
        cls,
        bundle: dict[str, Any],
        features: dict[str, Any],
    ) -> float:
        """
        Run preprocessing and prediction using a loaded model bundle.
        """
        return cls._predict_batch_values(bundle, [features])[0]

    def predict_batch(
        self,
        user: UserProfile,
        exercises: list[dict[str, Any]],
    ) -> list[DosagePrediction]:
        """
        Predict dosage for all exercises while keeping only one
        large ML model resident in memory at a time.

        Flow:

            1. Build all features.
            2. Load SETS and predict all exercises.
            3. Release SETS.
            4. Load REPS and predict rep-based exercises.
            5. Release REPS.
            6. Load DURATION and predict time-based exercises.
            7. Release DURATION.
            8. Combine predictions in original exercise order.

        The trained models themselves are not modified.
        """

        if not isinstance(user, UserProfile):
            raise TypeError(
                "user must be a UserProfile."
            )

        if not isinstance(exercises, list):
            raise TypeError(
                "exercises must be a list."
            )

        if not exercises:
            return []

        logger.info("Batch prediction start (%d exercises)", len(exercises))

        # ---------------------------------------------------------
        # BUILD FEATURES ONCE
        # ---------------------------------------------------------
        feature_data = []

        for exercise in exercises:
            exercise_id = exercise.get("id")

            if not exercise_id:
                raise ValueError(
                    "Exercise is missing its id."
                )

            measurement_type = exercise.get(
                "measurement_type"
            )

            if measurement_type not in {
                "reps",
                "time",
            }:
                raise ValueError(
                    f"Unsupported measurement_type: "
                    f"{measurement_type!r}"
                )

            features = self._build_features(
                user=user,
                exercise=exercise,
            )

            feature_data.append(
                {
                    "exercise": exercise,
                    "features": features,
                }
            )

        # Keep model bundles local inside predict_batch() so concurrent requests
        # never overwrite each other's in-flight bundle references.
        # PHASE 1: SETS (vectorized single-call batch inference)
        sets_bundle = self._load_model(
            self.sets_model_path,
            "sets",
        )
        sets_values = self._predict_batch_values(
            bundle=sets_bundle,
            feature_rows=[item["features"] for item in feature_data],
        )
        sets_predictions = {
            item["exercise"]["id"]: val
            for item, val in zip(feature_data, sets_values)
        }
        del sets_bundle
        gc.collect()

        # PHASE 2: REPS (only if any exercise is rep-based)
        reps_predictions = {}
        rep_items = [
            item
            for item in feature_data
            if item["exercise"]["measurement_type"] == "reps"
        ]
        if rep_items:
            reps_bundle = self._load_model(
                self.reps_model_path,
                "reps",
            )
            reps_values = self._predict_batch_values(
                bundle=reps_bundle,
                feature_rows=[item["features"] for item in rep_items],
            )
            reps_predictions = {
                item["exercise"]["id"]: val
                for item, val in zip(rep_items, reps_values)
            }
            del reps_bundle
            gc.collect()

        # PHASE 3: DURATION (only if any exercise is time-based)
        duration_predictions = {}
        time_items = [
            item
            for item in feature_data
            if item["exercise"]["measurement_type"] == "time"
        ]
        if time_items:
            duration_bundle = self._load_model(
                self.duration_model_path,
                "duration",
            )
            duration_values = self._predict_batch_values(
                bundle=duration_bundle,
                feature_rows=[item["features"] for item in time_items],
            )
            duration_predictions = {
                item["exercise"]["id"]: val
                for item, val in zip(time_items, duration_values)
            }
            del duration_bundle
            gc.collect()

        # BUILD FINAL PREDICTIONS
        predictions = []
        for item in feature_data:
            exercise = item["exercise"]
            exercise_id = exercise["id"]
            measurement_type = exercise["measurement_type"]

            if measurement_type == "reps":
                predictions.append(
                    DosagePrediction(
                        exercise_id=exercise_id,
                        sets=sets_predictions[exercise_id],
                        reps=reps_predictions[exercise_id],
                        duration_seconds=None,
                    )
                )
            else:
                predictions.append(
                    DosagePrediction(
                        exercise_id=exercise_id,
                        sets=sets_predictions[exercise_id],
                        reps=None,
                        duration_seconds=duration_predictions[exercise_id],
                    )
                )

        logger.info("Batch prediction complete (%d exercises)", len(predictions))
        return predictions

    def predict(
        self,
        user: UserProfile,
        exercise: dict[str, Any],
    ) -> DosagePrediction:
        """
        Predict dosage for a single exercise.

        Kept for compatibility with existing code.

        For full plan generation, Week1DosageService now uses
        predict_batch() so large models are not retained
        simultaneously.
        """

        exercise_id = exercise.get("id")

        if not isinstance(user, UserProfile):
            raise TypeError(
                "user must be a UserProfile."
            )

        if not isinstance(exercise, dict):
            raise TypeError(
                "exercise must be a dictionary."
            )

        if not exercise_id:
            raise ValueError(
                "Exercise is missing its id."
            )

        measurement_type = exercise.get(
            "measurement_type"
        )

        if measurement_type not in {
            "reps",
            "time",
        }:
            raise ValueError(
                f"Unsupported measurement_type: "
                f"{measurement_type!r}"
            )

        features = self._build_features(
            user=user,
            exercise=exercise,
        )

        with self._predict_lock:
            if self.sets_bundle is None:
                self.sets_bundle = self._load_model(
                    self.sets_model_path,
                    "sets",
                )

            sets_prediction = self._predict(
                bundle=self.sets_bundle,
                features=features,
            )

            if measurement_type == "reps":
                if self.reps_bundle is None:
                    self.reps_bundle = self._load_model(
                        self.reps_model_path,
                        "reps",
                    )

                reps_prediction = self._predict(
                    bundle=self.reps_bundle,
                    features=features,
                )

                return DosagePrediction(
                    exercise_id=exercise_id,
                    sets=sets_prediction,
                    reps=reps_prediction,
                    duration_seconds=None,
                )

            if self.duration_bundle is None:
                self.duration_bundle = self._load_model(
                    self.duration_model_path,
                    "duration",
                )

            duration_prediction = self._predict(
                bundle=self.duration_bundle,
                features=features,
            )

            return DosagePrediction(
                exercise_id=exercise_id,
                sets=sets_prediction,
                reps=None,
                duration_seconds=duration_prediction,
            )