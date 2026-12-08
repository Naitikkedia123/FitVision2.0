"""Stage 3 performance, caching, concurrency, and payload optimization tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import joblib
import pytest
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from ai_gym.services.vision.landmark_processor import LandmarkProcessor
from data.exercise_catalog import EXERCISES
from integration.workout_adapter import filter_executable_exercises
from ml.ml_predictor import MLDosagePredictor
import model_downloader
from models.user_profile import UserProfile
from planning.weekly_scheduler import generate_four_week_schedule
from services.four_week_plan_service import FourWeekPlanService
from services.plan_persistence_service import PlanPersistenceService
from services.session_cache import (
    get_cached_value,
    invalidate_plan_cache,
    invalidate_profile_cache,
)


def _sample_user(user_id: str = "stage3-user") -> UserProfile:
    return UserProfile(
        user_id=user_id,
        age=28,
        sex="male",
        height_cm=174.0,
        weight_kg=72.0,
        fitness_level=2,
        activity_level=3,
        goal="general_fitness",
        workout_time_min=30,
    )


def _create_dummy_bundle(target_path: Path, constant_value: float) -> Path:
    feature_columns = [
        "age",
        "height_cm",
        "weight_kg",
        "bmi",
        "fitness_level",
        "activity_level",
        "workout_time_min",
        "difficulty",
        "impact_level",
        "knee_flexion_level",
        "hip_load_level",
        "shoulder_overhead_required",
        "wrist_weight_bearing",
        "back_load_level",
        "ankle_load_level",
        "floor_required",
        "single_leg",
        "goal",
        "exercise_id",
        "measurement_type",
    ]
    num_cols = [c for c in feature_columns if c not in {"goal", "exercise_id", "measurement_type"}]
    cat_cols = ["goal", "exercise_id", "measurement_type"]

    import pandas as pd

    df = pd.DataFrame(
        [
            {
                "age": 28,
                "height_cm": 174.0,
                "weight_kg": 72.0,
                "bmi": 23.78,
                "fitness_level": 2,
                "activity_level": 3,
                "workout_time_min": 30,
                "difficulty": 1,
                "impact_level": 0,
                "knee_flexion_level": 1,
                "hip_load_level": 1,
                "shoulder_overhead_required": 0,
                "wrist_weight_bearing": 0,
                "back_load_level": 0,
                "ankle_load_level": 0,
                "floor_required": 0,
                "single_leg": 0,
                "goal": "general_fitness",
                "exercise_id": "march_in_place",
                "measurement_type": "time",
            }
        ]
    )

    preprocessor = ColumnTransformer(
        transformers=[
            ("num", StandardScaler(), num_cols),
            ("cat", OneHotEncoder(handle_unknown="ignore"), cat_cols),
        ]
    )
    X_enc = preprocessor.fit_transform(df[feature_columns])
    reg = DummyRegressor(strategy="constant", constant=constant_value)
    reg.fit(X_enc, [constant_value])

    bundle = {
        "model": reg,
        "preprocessor": preprocessor,
        "feature_columns": feature_columns,
    }
    joblib.dump(bundle, target_path)
    return target_path


def test_model_downloader_concurrent_dedup_and_error_cleanup():
    calls = {"count": 0}

    def fake_hf_download(**kwargs):
        calls["count"] += 1
        time.sleep(0.05)
        dest = Path(kwargs["local_dir"]) / kwargs["filename"]
        dest.write_bytes(b"valid-model-bytes")
        return str(dest)

    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as td:
        tmp_dir = Path(td)
        with patch.object(model_downloader, "hf_hub_download", side_effect=fake_hf_download):
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(
                    pool.map(
                        lambda _: model_downloader.ensure_model_available(
                            "test_model.joblib",
                            target_dir=tmp_dir,
                        ),
                        range(6),
                    )
                )

        assert calls["count"] == 1
        assert all(p.exists() and p.read_bytes() == b"valid-model-bytes" for p in results)

        # Simulate broken HF failure leaving empty file -> wrapped error + no zero-byte leftover
        broken_file = "broken.joblib"

        def failing_hf_download(**kwargs):
            dest = Path(kwargs["local_dir"]) / kwargs["filename"]
            dest.write_bytes(b"")
            raise ConnectionError("network unreachable")

        with patch.object(model_downloader, "hf_hub_download", side_effect=failing_hf_download):
            with pytest.raises(RuntimeError, match="Failed to download"):
                model_downloader.ensure_model_available(broken_file, target_dir=tmp_dir)

        assert not (tmp_dir / broken_file).exists()


def test_ml_predictor_batch_vectorized_and_concurrent():
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as td:
        tmp_dir = Path(td)
        sets_p = _create_dummy_bundle(tmp_dir / "sets.joblib", 3.0)
        reps_p = _create_dummy_bundle(tmp_dir / "reps.joblib", 12.0)
        dur_p = _create_dummy_bundle(tmp_dir / "duration.joblib", 45.0)

        predictor = MLDosagePredictor(
            sets_model_path=sets_p,
            reps_model_path=reps_p,
            duration_model_path=dur_p,
        )
        exercises = filter_executable_exercises(EXERCISES)
        user = _sample_user()

        def run_once(idx: int):
            u = _sample_user(f"user-{idx}")
            preds = predictor.predict_batch(u, exercises)
            assert len(preds) == len(exercises)
            # Ensure predict_batch does not retain bundle references on self.
            assert predictor.sets_bundle is None
            assert predictor.reps_bundle is None
            assert predictor.duration_bundle is None
            return preds

        with ThreadPoolExecutor(max_workers=4) as pool:
            runs = list(pool.map(run_once, range(4)))

        for run in runs:
            for pred in run:
                assert pred.sets == pytest.approx(3.0)
                if pred.reps is not None:
                    assert pred.reps == pytest.approx(12.0)
                else:
                    assert pred.duration_seconds == pytest.approx(45.0)


def test_four_week_plan_predicts_only_scheduled_exercises():
    class SpyDosageService:
        def __init__(self):
            self.called_ids = []

        def generate(self, user, exercises):
            self.called_ids = [ex["id"] for ex in exercises]
            from rules.dosage_validator import ValidatedDosage

            return [
                ValidatedDosage(
                    exercise_id=ex["id"],
                    sets=3,
                    reps=10 if ex["measurement_type"] == "reps" else None,
                    duration_seconds=30 if ex["measurement_type"] == "time" else None,
                )
                for ex in exercises
            ]

    spy = SpyDosageService()
    service = FourWeekPlanService(dosage_service=spy)
    user = UserProfile(
        user_id="short-workout",
        age=45,
        sex="female",
        height_cm=168.0,
        weight_kg=80.0,
        fitness_level=1,
        activity_level=2,
        goal="general_fitness",
        workout_time_min=15,
    )
    executable = filter_executable_exercises(EXERCISES)
    plan = service.generate(user, executable)

    scheduled_ids = {
        ex["id"]
        for week in plan.values()
        for day_exs in week.values()
        for ex in day_exs
    }
    assert set(spy.called_ids) == scheduled_ids
    assert len(spy.called_ids) <= len(executable)


def test_plan_persistence_uses_batched_inserts():
    class BatchSpyRepo:
        def __init__(self):
            self.calls = []

        def create_plan(self, **kwargs):
            self.calls.append("create_plan")
            return {"id": "plan-1", **kwargs}

        def create_days_batch(self, days):
            self.calls.append(f"create_days_batch:{len(days)}")
            return [{"id": f"day-{d['day_number']}", **d} for d in days]

        def create_exercises_batch(self, exercises):
            self.calls.append(f"create_exercises_batch:{len(exercises)}")
            return [{"id": f"ex-{i}", **row} for i, row in enumerate(exercises, 1)]

        def deactivate_active_plans(self, user_id):
            self.calls.append("deactivate_active_plans")

    repo = BatchSpyRepo()
    service = PlanPersistenceService(repository=repo)
    user = _sample_user()
    executable = filter_executable_exercises(EXERCISES)
    schedule = generate_four_week_schedule(executable, total_exercises=4, activity_level=3)
    four_week_plan = {
        w: {
            d: [
                {
                    **ex,
                    "sets": 3,
                    "reps": 10 if ex["measurement_type"] == "reps" else None,
                    "duration_seconds": 30 if ex["measurement_type"] == "time" else None,
                }
                for ex in schedule[w][d]
            ]
            for d in range(1, 8)
        }
        for w in range(1, 5)
    }

    saved = service.save_plan(user, four_week_plan, date(2026, 12, 1), archive_existing=True)
    assert len(saved["days"]) == 28
    assert repo.calls == [
        "deactivate_active_plans",
        "create_plan",
        "create_days_batch:28",
        "create_exercises_batch:112",
    ]


def test_landmark_processor_lazy_detector_instantiation():
    processor = LandmarkProcessor()
    assert len(processor._detectors) == 18
    assert not any(processor._detectors.is_instantiated(k) for k in processor._detectors)

    processor.set_exercise("bodyweight_squat")
    processor.process_landmarks([{"x": 0.5, "y": 0.5, "visibility": 0.9} for _ in range(33)])
    assert processor._detectors.is_instantiated("Squats")
    assert not processor._detectors.is_instantiated("Planks")

    # Paused state preserves tracking without advancing exercise state
    processor.set_paused(True)
    paused_metrics = processor.process_landmarks(
        [{"x": 0.5, "y": 0.5, "visibility": 0.9} for _ in range(33)]
    )
    assert paused_metrics["paused"] is True
    assert "paused" in paused_metrics["status"].lower()


def test_session_cache_no_global_mutation_outside_streamlit():
    loads = {"count": 0}

    def loader():
        loads["count"] += 1
        return {"v": loads["count"]}

    # Outside Streamlit ScriptRunContext, loader must run uncached every time
    # so different threads/users never cross-contaminate.
    assert get_cached_value("user_plan", "u1", loader)["v"] == 1
    assert get_cached_value("user_plan", "u1", loader)["v"] == 2
    invalidate_plan_cache("u1")
    invalidate_profile_cache("u1")
