"""Stage 6 multi-user concurrency & session-isolation load tests (10 -> 25 -> 50 virtual users)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from types import SimpleNamespace
import threading
import time

import pytest

from ai_gym.services.vision.landmark_processor import LandmarkProcessor
from data.exercise_catalog import EXERCISES
from database import client as db_client
from integration.workout_adapter import filter_executable_exercises
from ml.baseline_predictor import BaselineDosagePredictor
from models.user_profile import UserProfile
from services.analytics_service import compute_plan_analytics
from services.coach_service import FitVisionCoachService
from services.four_week_plan_service import FourWeekPlanService
from services.week1_dosage_service import Week1DosageService


def _make_fake_client_factory():
    class FakeAuth:
        def __init__(self):
            self.session = None
            self.signed_out = False

        def set_session(self, access_token: str, refresh_token: str):
            self.session = (access_token, refresh_token)
            return SimpleNamespace(
                session=SimpleNamespace(
                    access_token=access_token,
                    refresh_token=refresh_token,
                    expires_at=time.time() + 3600,
                )
            )

        def sign_out(self):
            self.signed_out = True
            self.session = None

    class FakeClient:
        def __init__(self):
            self.auth = FakeAuth()

    return FakeClient


def _simulate_user_session(user_idx: int, barrier: threading.Barrier) -> dict:
    """Run one isolated virtual user workflow concurrently in its own thread context."""
    db_client.reset_context_client()
    client = db_client.set_authenticated_session(
        f"tok-{user_idx}",
        f"ref-{user_idx}",
        expires_at=time.time() + 3600,
    )
    barrier.wait(timeout=15)

    # Verify thread-isolated client survives concurrent logins from 9..49 other threads
    assert db_client.get_supabase_client() is client
    assert client.auth.session == (f"tok-{user_idx}", f"ref-{user_idx}")

    goals = ["general_fitness", "strength", "endurance", "weight_management"]
    user = UserProfile(
        user_id=f"load-user-{user_idx}",
        age=20 + (user_idx % 35),
        sex="male" if user_idx % 2 == 0 else "female",
        height_cm=165.0 + (user_idx % 20),
        weight_kg=60.0 + (user_idx % 25),
        fitness_level=(user_idx % 5) + 1,
        activity_level=(user_idx % 5) + 1,
        goal=goals[user_idx % len(goals)],
        workout_time_min=20 + (user_idx % 3) * 10,
    )
    user.validate()

    executable = filter_executable_exercises(EXERCISES)
    plan_service = FourWeekPlanService(
        dosage_service=Week1DosageService(predictor=BaselineDosagePredictor())
    )
    four_week = plan_service.generate(user, executable)
    assert len(four_week) == 4

    today = date.today()
    days = []
    for i in range(1, 29):
        w = (i - 1) // 7 + 1
        d = (i - 1) % 7 + 1
        done = i <= (user_idx % 5)
        days.append(
            {
                "id": f"d-{user_idx}-{i}",
                "day_number": i,
                "week_number": w,
                "workout_date": (today + timedelta(days=i - 2)).isoformat(),
                "is_completed": done,
                "workout_state": "completed" if done else "available",
                "exercises": [
                    {
                        "id": f"e-{user_idx}-{i}-{j}",
                        "exercise_id": ex["id"],
                        "sets": ex["sets"],
                        "completed_sets": ex["sets"] if done else 0,
                        "target_reps": ex["reps"],
                        "target_duration_seconds": ex["duration_seconds"],
                        "status": "completed" if done else "pending",
                    }
                    for j, ex in enumerate(four_week[w][d], start=1)
                ],
            }
        )
    analytics = compute_plan_analytics({"id": f"p-{user_idx}", "days": days}, today=today)
    assert analytics["days_completed"] == (user_idx % 5)

    coach = FitVisionCoachService(groq_client=False)
    coach.client = None
    reply = coach.reply(
        "How is my streak?",
        profile={"goal": user.goal},
        analytics=analytics,
    )
    assert f"{analytics['days_completed']}/28" in reply["text"]

    processor = LandmarkProcessor()
    processor.set_exercise("bodyweight_squat")
    frame = [
        {"x": 0.45 + 0.02 * (i % 2), "y": 0.25 + 0.02 * i, "visibility": 0.95}
        for i in range(33)
    ]
    metrics = processor.process_landmarks(frame)
    assert metrics["pose_detected"] is True

    db_client.clear_authenticated_session()
    return {"user_idx": user_idx, "days_completed": analytics["days_completed"]}


@pytest.mark.parametrize("concurrency_level", [10, 25, 50])
def test_concurrent_user_sessions_isolated_and_reliable(monkeypatch, concurrency_level: int):
    monkeypatch.setattr(db_client, "create_supabase_client", _make_fake_client_factory())
    monkeypatch.setattr(db_client, "_get_streamlit_session_state", lambda: None)

    barrier = threading.Barrier(concurrency_level)
    with ThreadPoolExecutor(max_workers=concurrency_level) as pool:
        futures = [
            pool.submit(_simulate_user_session, idx, barrier)
            for idx in range(concurrency_level)
        ]
        results = [f.result(timeout=30) for f in futures]

    assert len(results) == concurrency_level
    for idx, res in enumerate(results):
        assert res["user_idx"] == idx
        assert res["days_completed"] == idx % 5
