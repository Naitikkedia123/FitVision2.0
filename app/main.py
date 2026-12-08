"""
FitVision application entrypoint and clean multi-screen router.
"""

from __future__ import annotations

from pathlib import Path
import sys

import streamlit as st

APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent
FITNESS_PREDICTOR_DIR = PROJECT_ROOT / "fitness_predictor"

for _path in (PROJECT_ROOT, FITNESS_PREDICTOR_DIR):
    _path_str = str(_path)
    if _path_str not in sys.path:
        sys.path.insert(0, _path_str)

from app.components.sidebar import (
    mark_sidebar_mounted,
    render_product_sidebar,
    reset_sidebar_mounted,
)
from app.screens.auth_screen import (
    render_auth_home,
    render_email_confirmation,
    render_password_recovery,
)
from app.screens.coach_screen import render_coach
from app.screens.dashboard_screen import render_dashboard
from app.screens.library_screen import render_exercise_library
from app.screens.onboarding_screen import render_onboarding
from app.screens.progress_screen import render_progress
from app.screens.settings_screen import render_settings
from app.screens.trainer_screen import render_trainer, render_workout_summary
from app.screens.warmup_screen import render_warmup
from app.screens.workout_plan_screen import render_workout_plan
from app.utils.assets import THEME_PATH, load_brand_icon
from app.utils.session import user_has_fitness_profile, user_has_workout_plan


@st.cache_data(ttl=3600, show_spinner=False)
def _read_theme_css(mtime: float) -> str:
    """Cache CSS disk read per file modification timestamp."""
    return THEME_PATH.read_text(encoding="utf-8")


def load_theme() -> None:
    mtime = THEME_PATH.stat().st_mtime if THEME_PATH.exists() else 0.0
    css = _read_theme_css(mtime)
    st.html(f"<style>{css}</style>")


def _emit_camera_shutdown_fallback_if_needed(active_screen: str) -> None:
    """Ensure active browser MediaStream tracks and queued voice stop cleanly outside Trainer."""
    if active_screen == "trainer":
        return
    needs_stop = bool(st.session_state.pop("_force_camera_cleanup_once", False)) or (
        st.session_state.get("_camera_release_confirmed") is False
    )
    if needs_stop:
        st.session_state["_camera_release_confirmed"] = True
        st.html(
            "<script>try{window.__fitvisionStopAllCameras&&window.__fitvisionStopAllCameras();"
            "window.__fitvisionVoice&&window.__fitvisionVoice.clear(true);}catch(_e){}</script>"
        )


def _render_with_persistent_sidebar(
    *,
    route_key: str,
    active_label: str,
    handler,
    navigation_locked: bool = False,
) -> None:
    """Keep sidebar mounted in a stable outer key so route switches never flash/remount it."""
    with st.container(key="fv-persistent-sidebar"):
        render_product_sidebar(active_label, navigation_locked=navigation_locked)

    tok = mark_sidebar_mounted(True)
    try:
        with st.container(key=route_key):
            handler()
    finally:
        reset_sidebar_mounted(tok)


def main() -> None:
    st.set_page_config(
        page_title="FitVision · AI Gym Trainer",
        page_icon=load_brand_icon(),
        layout="wide",
        initial_sidebar_state="collapsed",
    )

    load_theme()

    if st.session_state.get("authenticated", False):
        if st.session_state.get("password_recovery_mode", False):
            _emit_camera_shutdown_fallback_if_needed("password_recovery")
            with st.container(key="fv-route-password_recovery"):
                render_password_recovery()
            return

        active_screen = st.session_state.get("screen", "dashboard")
        _emit_camera_shutdown_fallback_if_needed(active_screen)

        if (
            st.session_state.get("returning_from_workout", False)
            and active_screen != "workout_summary"
        ):
            _render_with_persistent_sidebar(
                route_key="fv-route-dashboard",
                active_label="Dashboard",
                handler=render_dashboard,
            )
            return

        if active_screen == "trainer":
            _render_with_persistent_sidebar(
                route_key="fv-route-trainer",
                active_label="Workout Plan",
                handler=render_trainer,
                navigation_locked=True,
            )
            return

        if active_screen == "workout_summary":
            _render_with_persistent_sidebar(
                route_key="fv-route-workout_summary",
                active_label="Workout Plan",
                handler=render_workout_summary,
            )
            return

        if active_screen == "warmup":
            _render_with_persistent_sidebar(
                route_key="fv-route-warmup",
                active_label="Warm-up",
                handler=render_warmup,
            )
            return

        user_id = st.session_state.get("user_id")
        if st.session_state.get("onboarding_step") in {1, 2, 3}:
            with st.container(key="fv-route-onboarding"):
                render_onboarding()
            return

        if user_id:
            if not st.session_state.get(f"_verified_ready_{user_id}"):
                with st.spinner("Loading your FitVision workspace..."):
                    has_profile = user_has_fitness_profile(user_id)
                    if not has_profile:
                        st.session_state["onboarding_step"] = 1
                        with st.container(key="fv-route-onboarding-profile"):
                            render_onboarding()
                        return

                    has_plan = user_has_workout_plan(user_id)
                    if not has_plan:
                        st.session_state["onboarding_step"] = 2
                        with st.container(key="fv-route-onboarding-plan"):
                            render_onboarding()
                        return

                    st.session_state[f"_verified_ready_{user_id}"] = True

            screen_routes = {
                "dashboard": ("Dashboard", render_dashboard),
                "workout_plan": ("Workout Plan", render_workout_plan),
                "library": ("Exercise Library", render_exercise_library),
                "progress": ("Progress", render_progress),
                "coach": ("AI Coach", render_coach),
                "settings": ("Profile & Settings", render_settings),
            }
            resolved_key = active_screen if active_screen in screen_routes else "dashboard"
            active_label, handler = screen_routes[resolved_key]
            _render_with_persistent_sidebar(
                route_key=f"fv-route-{resolved_key}",
                active_label=active_label,
                handler=handler,
            )
            return

        st.session_state["onboarding_step"] = 1
        with st.container(key="fv-route-onboarding-fallback"):
            render_onboarding()
        return

    if st.session_state.get("screen") == "email_confirmation":
        with st.container(key="fv-route-email_confirmation"):
            render_email_confirmation()
        return

    with st.container(key="fv-route-auth"):
        render_auth_home()


if __name__ == "__main__":
    main()
