"""Shared Streamlit session, auth, plan-loading, and callback navigation helpers."""

from __future__ import annotations

from datetime import date
from textwrap import dedent
import time
from typing import Any, Callable

import streamlit as st

from ai_gym.services.execution.workout_controller import WorkoutCommand
from database.client import clear_authenticated_session, set_authenticated_session
from integration.workout_adapter import (
    adapt_workout_exercise,
    is_workout_exercise_executable,
)
from models.user_profile import UserProfile
from rules.eligibility import EligibilityService
from services.analytics_service import compute_age_from_dob
from services.dashboard_service import DashboardService
from services.fitness_profile_service import FitnessProfileService
from services.four_week_plan_service import FourWeekPlanService
from services.plan_persistence_service import PlanPersistenceService
from services.session_cache import (
    clear_all_session_caches,
    invalidate_plan_cache,
)
from services.user_limitation_service import UserLimitationService


def render_html(html: str) -> None:
    """Render trusted markup through Streamlit's native st.html API."""
    st.html(dedent(html))


def ui_action_is_locked(
    action_key: str,
    cooldown_seconds: float = 0.8,
) -> bool:
    """Prevent duplicate rapid clicks across fast Streamlit reruns."""
    now = time.monotonic()
    last_actions = st.session_state.setdefault("_ui_action_last_at", {})
    previous = float(last_actions.get(action_key, 0.0))
    if now - previous < cooldown_seconds:
        return True
    last_actions[action_key] = now
    return False


def clear_warmup_setup_state() -> None:
    """Clear temporary trial warm-up configuration."""
    for key in (
        "warmup_mode",
        "warmup_exercise",
        "warmup_target_sets",
        "warmup_target_reps",
        "warmup_target_duration_seconds",
    ):
        st.session_state.pop(key, None)


def clear_active_workout_state() -> None:
    """Clear in-progress trainer session keys without deleting persisted DB state."""
    for key in (
        "active_workout_command",
        "active_workout_exercise_id",
        "active_workout_exercise",
        "_active_workout_command",
        "_progress_loaded_for_exercise",
        "_persisted_completed_sets",
        "last_saved_sets_completed",
        "_last_local_camera_packet",
        "pending_voice_cue",
        "_live_voice_coach",
        "coach_feedback",
        "audio_to_play",
        "_ending_workout_in_progress",
        "_workout_end_phase",
        "_workout_end_requested_at",
        "_workout_end_finalize_started",
        "_camera_cleanup_warning",
        "_camera_cleanup_warning_for_summary",
    ):
        st.session_state.pop(key, None)
    st.session_state["workout_started"] = False
    st.session_state["workout_paused"] = False
    st.session_state["rest_until_ts"] = 0.0
    st.session_state["_camera_session_nonce"] = int(
        st.session_state.get("_camera_session_nonce") or 1
    ) + 1


def set_screen(screen: str, *, sidebar_page: str | None = None) -> None:
    """Callback-safe navigation switcher that avoids duplicate switches and reruns."""
    current_screen = st.session_state.get("screen")
    if current_screen == screen and (
        sidebar_page is None or st.session_state.get("sidebar_page") == sidebar_page
    ):
        return

    if current_screen == "trainer" and screen not in {"trainer", "workout_summary"}:
        st.session_state["_force_camera_cleanup_once"] = True
        st.session_state.pop("pending_voice_cue", None)

    if current_screen == "warmup" and screen != "warmup":
        clear_warmup_setup_state()
        st.session_state["workout_started"] = False

    st.session_state["screen"] = screen
    if sidebar_page is not None:
        st.session_state["sidebar_page"] = sidebar_page
    if screen != "dashboard":
        st.session_state["returning_from_workout"] = False


def navigate_screen(screen: str, *, sidebar_page: str | None = None) -> None:
    """Switch screens inside a fragment or imperative flow with clean app-level transition."""
    set_screen(screen, sidebar_page=sidebar_page)
    try:
        st.rerun(scope="app")
    except TypeError:
        st.rerun()


def build_execution_command(workout_exercise: dict[str, Any]) -> WorkoutCommand:
    """Convert a persisted FitVision workout exercise row into a WorkoutCommand."""
    if not is_workout_exercise_executable(workout_exercise):
        raise ValueError(
            f"Exercise '{workout_exercise.get('exercise_id')}' "
            "cannot currently be executed by AI GYM."
        )
    config = adapt_workout_exercise(workout_exercise)
    return WorkoutCommand(
        exercise_id=config.exercise_id,
        sets=config.sets,
        target_reps=config.target_reps,
        target_duration_seconds=config.target_duration_seconds,
        workout_exercise_id=config.workout_exercise_id,
        workout_day_id=config.workout_day_id,
    )


def prepare_persisted_exercise_workout(
    workout_exercise: dict[str, Any],
    *,
    day_number: int | None = None,
) -> None:
    """Configure session state to enter AI Gym live workout without forcing an extra rerun."""
    clear_warmup_setup_state()
    clear_active_workout_state()
    command = build_execution_command(workout_exercise)
    st.session_state["active_workout_command"] = command
    st.session_state["active_workout_exercise_id"] = workout_exercise["id"]
    st.session_state["active_workout_exercise"] = dict(workout_exercise)
    st.session_state["workout_started"] = True
    st.session_state["_camera_release_confirmed"] = False
    st.session_state["_force_camera_cleanup_once"] = False
    st.session_state["sidebar_page"] = "Workout Plan"
    st.session_state["returning_from_workout"] = False
    if day_number is not None:
        st.session_state["dashboard_selected_day_number"] = int(day_number)
    st.session_state["screen"] = "trainer"


def launch_persisted_exercise_workout(
    workout_exercise: dict[str, Any],
    *,
    day_number: int | None = None,
) -> None:
    """Configure workout session and switch to the AI Gym screen."""
    prepare_persisted_exercise_workout(workout_exercise, day_number=day_number)
    st.rerun()


def get_display_name() -> str:
    """Resolve friendly greeting name from stored user profile or email."""
    full_name = str(st.session_state.get("user_full_name") or "").strip()
    if full_name:
        return full_name.split()[0]
    email = str(st.session_state.get("user_email") or "").strip()
    if email and "@" in email:
        raw = email.split("@")[0]
        return raw.replace(".", " ").replace("_", " ").replace("-", " ").title()
    return "Athlete"


def user_has_fitness_profile(user_id: str) -> bool:
    profile = FitnessProfileService().get_profile(user_id)
    return profile is not None


def user_has_workout_plan(user_id: str) -> bool:
    return DashboardService().has_active_plan(user_id)


def load_active_plan(user_id: str, *, refresh: bool = False) -> dict[str, Any] | None:
    """Load the user's decorated active plan with fast in-session cache across page switches."""
    now = time.monotonic()
    cached = st.session_state.get("dashboard_plan_cache")
    cached_uid = st.session_state.get("_dashboard_plan_cache_uid")
    cached_at = float(st.session_state.get("_dashboard_plan_cache_ts") or 0.0)

    if (
        not refresh
        and cached is not None
        and cached_uid == user_id
        and (
            st.session_state.get("returning_from_workout")
            or (now - cached_at) < 90.0
        )
    ):
        return cached

    plan = DashboardService().get_active_plan(user_id, refresh=refresh)
    if plan is not None:
        st.session_state["dashboard_plan_cache"] = plan
        st.session_state["_dashboard_plan_cache_uid"] = user_id
        st.session_state["_dashboard_plan_cache_ts"] = now
    return plan


def load_profile_and_limitations(user_id: str) -> tuple[dict[str, Any] | None, list[str]]:
    """Fetch user's profile row and active limitations cleanly using session cache."""
    profile = FitnessProfileService().get_profile(user_id)
    limitations = UserLimitationService().get_limitations(user_id)
    return profile, limitations


def build_user_profile(user_id: str) -> UserProfile:
    """Build a validated UserProfile dataclass from saved DB state."""
    profile, limitations = load_profile_and_limitations(user_id)
    if profile is None:
        raise ValueError("Fitness profile could not be found for this user.")

    age = compute_age_from_dob(profile.get("date_of_birth"))
    user = UserProfile(
        age=age,
        sex=profile["sex"],
        height_cm=float(profile["height_cm"]),
        weight_kg=float(profile["weight_kg"]),
        fitness_level=int(profile["fitness_level"]),
        activity_level=int(profile["activity_level"]),
        goal=profile["goal"],
        workout_time_min=int(profile["workout_time_min"]),
        limitations=limitations,
        user_id=user_id,
    )
    user.validate()
    return user


def generate_and_save_plan(
    user_id: str,
    *,
    archive_existing: bool = False,
    stage_callback: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run eligibility + ML dosage + 4-week schedule generation and persist cleanly."""
    if stage_callback:
        stage_callback("Preparing your personalized workout...")
    user = build_user_profile(user_id)

    if stage_callback:
        stage_callback("Checking exercise eligibility...")
    eligible_exercises = EligibilityService().get_eligible_exercises(user)
    if not eligible_exercises:
        raise ValueError(
            "No suitable exercises match your current profile and joint limitations."
        )

    four_week_plan = FourWeekPlanService().generate(
        user=user,
        eligible_exercises=eligible_exercises,
        progress_callback=stage_callback,
    )

    if stage_callback:
        stage_callback("Saving your plan...")
    saved_plan = PlanPersistenceService().save_plan(
        user=user,
        four_week_plan=four_week_plan,
        start_date=date.today(),
        archive_existing=archive_existing,
    )
    invalidate_plan_cache(user_id)
    st.session_state.pop("dashboard_plan_cache", None)
    return saved_plan


def handle_authenticated_user(result: dict[str, Any], *, do_rerun: bool = True) -> None:
    """Establish isolated session auth and enter the application flow."""
    session = result.get("session")
    if session is not None:
        set_authenticated_session(
            session.access_token,
            session.refresh_token,
        )

    clear_all_session_caches()
    st.session_state["authenticated"] = True
    st.session_state["user_id"] = result["user_id"]
    st.session_state["user_email"] = result["email"]
    if result.get("full_name"):
        st.session_state["user_full_name"] = result["full_name"]
    st.session_state["sidebar_page"] = "Dashboard"
    for key in (
        "dashboard_selected_day_number",
        "dashboard_plan_cache",
        "onboarding_step",
        "pending_confirmation_email",
        "confirmation_resend_available_at",
        "coach_messages",
    ):
        st.session_state.pop(key, None)
    st.session_state["screen"] = "dashboard"
    if do_rerun:
        st.rerun()


def sign_out_user(*, do_rerun: bool = False) -> None:
    """Sign user out cleanly from Supabase and wipe local session state."""
    clear_authenticated_session()
    clear_all_session_caches()
    clear_warmup_setup_state()
    clear_active_workout_state()

    for key in (
        "authenticated",
        "dashboard_plan_cache",
        "user_id",
        "user_email",
        "user_full_name",
        "sidebar_page",
        "screen",
        "onboarding_step",
        "returning_from_workout",
        "coach_messages",
        "last_workout_summary",
    ):
        st.session_state.pop(key, None)

    st.session_state["auth_mode"] = "signin"
    if do_rerun:
        st.rerun()
