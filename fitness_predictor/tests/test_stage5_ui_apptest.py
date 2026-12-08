"""Stage 5 Streamlit AppTest verification across all redesigned FitVision 2.0 screens."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from ai_gym.services.execution.workout_controller import WorkoutCommand
import app.screens.trainer_screen  # noqa: F401 - ensure submodule attribute is bound for mock.patch

MAIN_APP_PATH = str(Path(__file__).resolve().parents[2] / "app" / "main.py")


def _fake_profile():
    return {
        "user_id": "ui-user-1",
        "date_of_birth": "1998-04-12",
        "sex": "male",
        "height_cm": 175.0,
        "weight_kg": 72.0,
        "fitness_level": 3,
        "activity_level": 3,
        "goal": "strength",
        "workout_time_min": 30,
    }


def _fake_plan():
    today = date.today()
    days = []
    for i in range(1, 29):
        d_date = today + timedelta(days=i - 2)
        is_done = i == 1
        days.append(
            {
                "id": f"day-{i}",
                "day_number": i,
                "week_number": (i - 1) // 7 + 1,
                "workout_date": d_date.isoformat(),
                "status": "completed" if is_done else "available",
                "is_completed": is_done,
                "workout_state": "completed" if is_done else ("available" if i == 2 else "locked"),
                "exercises": [
                    {
                        "id": f"we-{i}-1",
                        "workout_day_id": f"day-{i}",
                        "exercise_id": "march_in_place",
                        "order_index": 1,
                        "sets": 2,
                        "completed_sets": 2 if is_done else 0,
                        "target_reps": None,
                        "target_duration_seconds": 30,
                        "status": "completed" if is_done else "pending",
                    },
                    {
                        "id": f"we-{i}-2",
                        "workout_day_id": f"day-{i}",
                        "exercise_id": "bodyweight_squat",
                        "order_index": 2,
                        "sets": 2,
                        "completed_sets": 2 if is_done else 0,
                        "target_reps": 12,
                        "target_duration_seconds": None,
                        "status": "completed" if is_done else "pending",
                    },
                ],
            }
        )
    return {
        "id": "plan-ui-1",
        "user_id": "ui-user-1",
        "start_date": (today - timedelta(days=1)).isoformat(),
        "end_date": (today + timedelta(days=26)).isoformat(),
        "total_days": 28,
        "status": "active",
        "days": days,
    }


def _run_authenticated_screen(screen: str, extra_state: dict | None = None) -> AppTest:
    fake_profile = _fake_profile()
    fake_plan = _fake_plan()

    with (
        patch("services.auth_service.AuthService.get_google_oauth_url", return_value="https://example.com/oauth"),
        patch("services.fitness_profile_service.FitnessProfileService.get_profile", return_value=fake_profile),
        patch("services.user_limitation_service.UserLimitationService.get_limitations", return_value=["wrist"]),
        patch("services.dashboard_service.DashboardService.has_active_plan", return_value=True),
        patch("services.dashboard_service.DashboardService.get_active_plan", return_value=fake_plan),
        patch("app.screens.trainer_screen.render_workout_runner", return_value=None),
    ):
        at = AppTest.from_file(MAIN_APP_PATH, default_timeout=20)
        at.session_state["authenticated"] = True
        at.session_state["user_id"] = "ui-user-1"
        at.session_state["user_email"] = "athlete@example.com"
        at.session_state["screen"] = screen
        if extra_state:
            for k, v in extra_state.items():
                at.session_state[k] = v
        at.run()
        assert not at.exception, f"Screen '{screen}' raised exception: {at.exception}"
        return at


def test_auth_screen_renders_cleanly_and_switches_modes():
    with patch(
        "services.auth_service.AuthService.get_google_oauth_url",
        return_value="https://accounts.example.com/oauth",
    ):
        at = AppTest.from_file(MAIN_APP_PATH, default_timeout=20)
        at.run()
        assert not at.exception
        assert len(at.button) >= 2

        signup_btn = [b for b in at.button if b.key in {"auth_switch_signup", "landing_cta_get_started", "auth_signup_mode"}]
        assert signup_btn
        signup_btn[0].click()
        at.run()
        assert not at.exception
        assert at.session_state["auth_mode"] == "signup"


def test_email_confirmation_screen_renders_cleanly():
    with patch(
        "services.auth_service.AuthService.get_google_oauth_url",
        return_value="https://accounts.example.com/oauth",
    ):
        at = AppTest.from_file(MAIN_APP_PATH, default_timeout=20)
        at.session_state["screen"] = "email_confirmation"
        at.session_state["pending_confirmation_email"] = "athlete@example.com"
        at.run()
        assert not at.exception
        assert any(b.key == "confirmation_back_to_signin" for b in at.button)


@pytest.mark.parametrize("step", [1, 2, 3])
def test_onboarding_steps_render_without_exceptions(step: int):
    fake_profile = None if step == 1 else _fake_profile()
    with (
        patch("services.fitness_profile_service.FitnessProfileService.get_profile", return_value=fake_profile),
        patch("services.user_limitation_service.UserLimitationService.get_limitations", return_value=[]),
        patch("services.dashboard_service.DashboardService.has_active_plan", return_value=False),
        patch("services.dashboard_service.DashboardService.get_active_plan", return_value=None),
    ):
        at = AppTest.from_file(MAIN_APP_PATH, default_timeout=20)
        at.session_state["authenticated"] = True
        at.session_state["user_id"] = "ui-user-1"
        at.session_state["user_email"] = "athlete@example.com"
        at.session_state["onboarding_step"] = step
        at.run()
        assert not at.exception


@pytest.mark.parametrize(
    "screen_name",
    [
        "dashboard",
        "workout_plan",
        "warmup",
        "library",
        "progress",
        "coach",
        "settings",
        "trainer",
    ],
)
def test_all_authenticated_screens_render_without_exceptions(screen_name: str):
    at = _run_authenticated_screen(screen_name)
    assert len(at.button) >= 1


def test_trainer_screen_callbacks_toggle_without_error():
    cmd = WorkoutCommand(
        exercise_id="bodyweight_squat",
        sets=2,
        target_reps=12,
        target_duration_seconds=None,
        workout_exercise_id="we-2-2",
        workout_day_id="day-2",
    )
    at = _run_authenticated_screen(
        "trainer",
        extra_state={
            "active_workout_command": cmd,
            "active_workout_exercise": {"name": "Bodyweight Squat"},
            "workout_started": True,
        },
    )
    pause_btn = [b for b in at.button if b.key == "trainer_pause_btn"]
    assert pause_btn
    with (
        patch("services.fitness_profile_service.FitnessProfileService.get_profile", return_value=_fake_profile()),
        patch("services.user_limitation_service.UserLimitationService.get_limitations", return_value=["wrist"]),
        patch("services.dashboard_service.DashboardService.has_active_plan", return_value=True),
        patch("services.dashboard_service.DashboardService.get_active_plan", return_value=_fake_plan()),
        patch("app.screens.trainer_screen.render_workout_runner", return_value=None),
    ):
        pause_btn[0].click()
        at.run()
    assert not at.exception
    assert at.session_state["workout_paused"] is True


def test_workout_summary_screen_and_dashboard_callback():
    summary = {
        "exercise_id": "bodyweight_squat",
        "exercise_name": "Bodyweight Squat",
        "workout_day_id": "day-2",
        "sets_completed": 2,
        "target_sets": 2,
        "total_reps": 24,
        "total_duration": 0.0,
        "elapsed_seconds": 95,
        "next_exercise": None,
        "day_completed": True,
    }
    at = _run_authenticated_screen(
        "workout_summary",
        extra_state={"last_workout_summary": summary},
    )
    dash_btn = [b for b in at.button if b.key == "summary_dash_btn"]
    assert dash_btn
    with (
        patch("services.fitness_profile_service.FitnessProfileService.get_profile", return_value=_fake_profile()),
        patch("services.user_limitation_service.UserLimitationService.get_limitations", return_value=["wrist"]),
        patch("services.dashboard_service.DashboardService.has_active_plan", return_value=True),
        patch("services.dashboard_service.DashboardService.get_active_plan", return_value=_fake_plan()),
    ):
        dash_btn[0].click()
        at.run()
    assert not at.exception
    assert at.session_state["screen"] == "dashboard"


def test_dashboard_sidebar_navigation_and_coach_quick_prompt():
    at = _run_authenticated_screen("dashboard")
    warmup_nav = [b for b in at.button if "Warm-up" in b.label]
    assert warmup_nav
    with (
        patch("services.fitness_profile_service.FitnessProfileService.get_profile", return_value=_fake_profile()),
        patch("services.user_limitation_service.UserLimitationService.get_limitations", return_value=["wrist"]),
        patch("services.dashboard_service.DashboardService.has_active_plan", return_value=True),
        patch("services.dashboard_service.DashboardService.get_active_plan", return_value=_fake_plan()),
    ):
        warmup_nav[0].click()
        at.run()
    assert not at.exception
    assert at.session_state["screen"] == "warmup"

    at_coach = _run_authenticated_screen("coach")
    quick_btn = [b for b in at_coach.button if b.key == "coach_quick_0"]
    assert quick_btn
    with (
        patch("services.fitness_profile_service.FitnessProfileService.get_profile", return_value=_fake_profile()),
        patch("services.user_limitation_service.UserLimitationService.get_limitations", return_value=["wrist"]),
        patch("services.dashboard_service.DashboardService.has_active_plan", return_value=True),
        patch("services.dashboard_service.DashboardService.get_active_plan", return_value=_fake_plan()),
        patch(
            "services.coach_service.FitVisionCoachService.reply",
            return_value={"text": "Mock offline advice", "audio_bytes": None},
        ),
    ):
        quick_btn[0].click()
        at_coach.run()
    assert not at_coach.exception
    assert len(at_coach.session_state["coach_messages"]) == 3


def test_no_public_version_strings_and_all_18_exercise_images_resolve():
    app_root = Path(__file__).resolve().parents[2] / "app"
    for pyf in sorted(app_root.rglob("*.py")):
        txt = pyf.read_text(encoding="utf-8")
        for forbidden in ("FitVision 2.0", "FITVISION 2.0", "AI Gym 2.0", "AI GYM 2.0"):
            assert forbidden not in txt, f"Found {forbidden} in {pyf.name}"

    from app.utils.assets import get_exercise_catalog_item
    from data.exercise_catalog import EXERCISES

    assert len(EXERCISES) == 18
    for ex in EXERCISES:
        item = get_exercise_catalog_item(ex["id"])
        assert item["image_uri"].startswith("data:image/webp;base64,"), f"Missing WebP for {ex['id']}"


def test_partial_day_progress_consistency_and_route_switch_library_to_progress():
    from services.analytics_service import compute_plan_analytics
    from services.workout_state_service import WorkoutStateService

    today = date.today()
    raw_plan = {
        "id": "plan-partial-check",
        "start_date": (today - timedelta(days=1)).isoformat(),
        "days": [
            {
                "id": "d1",
                "day_number": 1,
                "week_number": 1,
                "workout_date": (today - timedelta(days=1)).isoformat(),
                "status": "available",
                "exercises": [
                    {"id": "e1", "exercise_id": "march_in_place", "order_index": 1, "sets": 2, "completed_sets": 2, "target_reps": None, "target_duration_seconds": 30, "status": "completed"},
                    {"id": "e2", "exercise_id": "bodyweight_squat", "order_index": 2, "sets": 3, "completed_sets": 0, "target_reps": 10, "target_duration_seconds": None, "status": "pending"},
                ],
            }
        ],
    }
    decorated = WorkoutStateService().decorate_plan(raw_plan, today=today)
    day1 = decorated["days"][0]
    assert day1["is_completed"] is False
    assert day1["is_partial"] is True
    assert day1["completed_exercises"] == 1
    assert day1["completed_sets"] == 2

    analytics = compute_plan_analytics(decorated, today=today)
    assert analytics["days_completed"] == 0
    assert analytics["days_partial"] == 1
    assert analytics["total_exercises_completed"] == 1
    assert analytics["total_sets_completed"] == 2

    at = _run_authenticated_screen("library")
    prog_nav = [b for b in at.button if b.key == "sidebar_progress"]
    assert prog_nav
    with (
        patch("services.fitness_profile_service.FitnessProfileService.get_profile", return_value=_fake_profile()),
        patch("services.user_limitation_service.UserLimitationService.get_limitations", return_value=["wrist"]),
        patch("services.dashboard_service.DashboardService.has_active_plan", return_value=True),
        patch("services.dashboard_service.DashboardService.get_active_plan", return_value=_fake_plan()),
    ):
        prog_nav[0].click()
        at.run()
    assert not at.exception
    assert at.session_state["screen"] == "progress"
    assert not any(b.key.startswith("lib_try_") for b in at.button)
