"""Stage 4 detector visibility, tracking state, analytics, and AI coach tests."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from ai_gym.services.config.workout_config import METRIC_META, METRICS_FIELDS
from ai_gym.services.vision.landmark_processor import LandmarkProcessor
from data.exercise_catalog import EXERCISES
from integration.workout_adapter import filter_executable_exercises
from models.user_profile import UserProfile
from services.analytics_service import (
    build_user_profile_from_db,
    compute_plan_analytics,
    estimate_day_minutes,
    get_safe_replacement_candidates,
    select_focus_day,
)
from services.coach_service import FitVisionCoachService


def _blank_landmarks(vis: float = 0.0):
    return [SimpleNamespace(x=0.5, y=0.5, z=0.0, visibility=vis) for _ in range(33)]


@pytest.mark.parametrize(
    "exercise_id,visible_hip_idx,missing_idxs",
    [
        ("reverse_lunge", [23, 24], [25, 26, 27, 28]),
        ("hamstring_curl", [23, 24], [25, 26, 27, 28]),
        ("hip_extension", [23, 24], [27, 28]),
        ("standing_knee_raise", [23, 24], [25, 26, 27, 28]),
        ("standing_side_leg_raise", [23, 24], [27, 28]),
    ],
)
def test_lower_body_detectors_reject_half_visible_hip_only_poses(
    exercise_id, visible_hip_idx, missing_idxs
):
    processor = LandmarkProcessor()
    processor.set_exercise(exercise_id)

    # Simulate user sitting at a desk: upper body & hip top barely visible,
    # knees and ankles completely out of camera frame (visibility=0.0).
    landmarks = _blank_landmarks(vis=0.0)
    for i in range(13):
        landmarks[i].visibility = 0.95
    for i in visible_hip_idx:
        landmarks[i].visibility = 0.85
    for i in missing_idxs:
        landmarks[i].visibility = 0.05

    metrics = processor.process_landmarks(
        [{"x": lm.x, "y": lm.y, "visibility": lm.visibility} for lm in landmarks]
    )

    assert metrics["tracking_state"] == "body_not_visible"
    assert metrics["landmarks_visible"] is False
    assert "visible" in metrics["status"].lower()


def _standing_landmarks():
    lm = [{"x": 0.5, "y": 0.5, "visibility": 0.95} for _ in range(33)]
    # Left & right shoulders, elbows, wrists, hips, knees, ankles with valid non-zero leg geometry
    coords = {
        11: (0.42, 0.25), 12: (0.58, 0.25),
        13: (0.38, 0.36), 14: (0.62, 0.36),
        15: (0.36, 0.46), 16: (0.64, 0.46),
        23: (0.44, 0.50), 24: (0.56, 0.50),
        25: (0.44, 0.70), 26: (0.56, 0.70),
        27: (0.44, 0.90), 28: (0.56, 0.90),
    }
    for idx, (x, y) in coords.items():
        lm[idx] = {"x": x, "y": y, "visibility": 0.95}
    return lm


def test_metrics_fields_align_with_real_detector_outputs():
    processor = LandmarkProcessor()
    landmarks = _standing_landmarks()

    for ex in filter_executable_exercises(EXERCISES):
        processor.set_exercise(ex["id"])
        trainer_type = processor.get_exercise()
        assert trainer_type in METRICS_FIELDS
        metrics = processor.process_landmarks(landmarks)
        for field_key in METRICS_FIELDS[trainer_type]:
            assert field_key in METRIC_META, f"Missing METRIC_META for {field_key}"
            assert field_key in metrics, (
                f"METRICS_FIELDS key '{field_key}' missing from '{trainer_type}' output: {list(metrics.keys())}"
            )


def test_analytics_day_focus_streak_duration_and_safe_swaps():
    today = date.today()
    days = []
    for i in range(1, 29):
        day_date = today + timedelta(days=i - 2)
        status = "completed" if i == 1 else "available"
        ex_status = "completed" if i == 1 else "pending"
        done_sets = 2 if i == 1 else 0
        days.append(
            {
                "id": f"day-{i}",
                "day_number": i,
                "week_number": (i - 1) // 7 + 1,
                "workout_date": day_date.isoformat(),
                "status": status,
                "is_completed": i == 1,
                "workout_state": "completed" if i == 1 else ("available" if i == 2 else "locked"),
                "exercises": [
                    {
                        "id": f"we-{i}-1",
                        "exercise_id": "march_in_place",
                        "sets": 2,
                        "completed_sets": done_sets,
                        "target_reps": None,
                        "target_duration_seconds": 30,
                        "status": ex_status,
                    },
                    {
                        "id": f"we-{i}-2",
                        "exercise_id": "wall_push_up",
                        "sets": 2,
                        "completed_sets": done_sets,
                        "target_reps": 10,
                        "target_duration_seconds": None,
                        "status": ex_status,
                    },
                ],
            }
        )

    plan = {"id": "p1", "days": days}
    focus = select_focus_day(plan, today=today)
    assert focus is not None
    assert focus["day_number"] == 2
    assert estimate_day_minutes(focus) >= 3

    analytics = compute_plan_analytics(plan, today=today)
    assert analytics["days_completed"] == 1
    assert analytics["current_day_number"] == 2
    assert analytics["current_streak"] == 1
    assert analytics["total_sets_completed"] == 4
    assert any(b["id"] == "first_session" and b["earned"] for b in analytics["badges"])

    user = build_user_profile_from_db(
        {
            "date_of_birth": "1996-05-10",
            "sex": "male",
            "height_cm": 175,
            "weight_kg": 70,
            "fitness_level": 3,
            "activity_level": 3,
            "goal": "strength",
            "workout_time_min": 30,
        },
        limitations=["knee"],
        user_id="u-knee",
    )
    swaps = get_safe_replacement_candidates(
        "wall_push_up",
        user,
        limitations=["knee"],
        existing_day_exercise_ids={"march_in_place"},
    )
    swap_ids = {s["id"] for s in swaps}
    assert "bodyweight_squat" not in swap_ids
    assert "reverse_lunge" not in swap_ids
    assert "wall_push_up" not in swap_ids
    assert len(swap_ids) >= 3


def test_coach_service_grounded_local_and_mock_groq():
    coach = FitVisionCoachService(groq_client=False)
    coach.client = None
    coach.using_live_llm = False

    profile = {"goal": "strength", "fitness_level": 3, "activity_level": 3, "workout_time_min": 30}
    analytics = {"days_completed": 3, "current_day_number": 4, "current_streak": 3, "total_sets_completed": 24}

    res = coach.reply(
        "What is my progress so far?",
        profile=profile,
        limitations=["wrist"],
        analytics=analytics,
    )
    assert res["source"] == "local"
    assert "3/28" in res["text"]
    assert "24" in res["text"]

    insight = coach.generate_daily_insight(
        profile=profile,
        limitations=["wrist"],
        analytics=analytics,
    )
    assert "3-day streak" in insight
