"""Onboarding workflow using st.form steps and real multi-stage st.status plan generation."""

from __future__ import annotations

from datetime import date

import streamlit as st

from app.utils.assets import asset_data_uri
from app.utils.session import generate_and_save_plan, render_html, sign_out_user
from services.fitness_profile_service import FitnessProfileService
from services.user_limitation_service import UserLimitationService


def _render_onboarding_banner(
    step: int,
    bg_rel_path: str,
    eyebrow: str,
    title_prefix: str,
    title_accent: str,
    subtitle: str,
) -> None:
    bg_uri = asset_data_uri(bg_rel_path)
    bg_css = (
        f"background-image: linear-gradient(125deg, rgba(10,12,15,0.93) 40%, rgba(10,12,15,0.70) 100%), url('{bg_uri}'); "
        "background-size: cover; background-position: center;"
        if bg_uri
        else ""
    )
    render_html(
        f"""
        <div class="fv-onboarding-shell" aria-hidden="true"></div>
        <div class="fv-onboarding-banner" style="{bg_css}">
            <div class="fv-onboarding-steps">
                <span class="{'active' if step == 1 else 'done' if step > 1 else ''}">01 · PROFILE</span>
                <span class="{'active' if step == 2 else 'done' if step > 2 else ''}">02 · MOVEMENT SAFETY</span>
                <span class="{'active' if step == 3 else ''}">03 · 28-DAY PLAN</span>
            </div>
            <div class="fv-eyebrow">{eyebrow}</div>
            <h1 class="fv-onboarding-title">
                {title_prefix}
                <span class="fv-auth-title-accent">{title_accent}</span>
            </h1>
            <div class="fv-accent-line"></div>
            <p class="fv-muted">{subtitle}</p>
        </div>
        """
    )


def _render_limitations() -> None:
    body_parts = [
        ("Knee", "knee"),
        ("Hip", "hip"),
        ("Shoulder", "shoulder"),
        ("Wrist", "wrist"),
        ("Back", "back"),
        ("Ankle", "ankle"),
    ]
    concern_options = [
        "Good",
        "Slight concern",
        "Moderate concern",
        "Significant concern",
    ]

    _render_onboarding_banner(
        2,
        "onboarding/limitations_background.webp",
        "FITVISION / SAFETY",
        "Let's understand your",
        "movement needs.",
        "Tell us how each joint feels so we automatically filter out high-risk exercises.",
    )

    render_html(
        """
        <div class="fv-assessment-guide">
            <div class="fv-assessment-guide-title">HOW TO ANSWER</div>
            <div class="fv-assessment-guide-grid">
                <div><strong>Good</strong><span>No pain or movement restriction.</span></div>
                <div><strong>Slight concern</strong><span>Minor discomfort without major restriction.</span></div>
                <div><strong>Moderate concern</strong><span>Noticeable tightness; conservative selection helps.</span></div>
                <div><strong>Significant concern</strong><span>Excludes high-stress movements on this joint automatically.</span></div>
            </div>
        </div>
        """
    )

    saved_concerns = st.session_state.get("onboarding_limitation_concerns") or {}
    user_id = st.session_state.get("user_id")
    db_limitations: set[str] = set()
    if user_id:
        try:
            db_limitations = set(UserLimitationService().get_limitations(user_id))
        except Exception:
            db_limitations = set()

    with st.form("onboarding_safety_form"):
        selections = {}
        for row_idx in range(0, len(body_parts), 2):
            cols = st.columns(2, gap="medium")
            for col, (label, lim_val) in zip(cols, body_parts[row_idx : row_idx + 2]):
                with col:
                    default_concern = saved_concerns.get(
                        lim_val,
                        "Significant concern" if lim_val in db_limitations else "Good",
                    )
                    if default_concern not in concern_options:
                        default_concern = "Good"
                    render_html(f'<div class="fv-assessment-question-title">{label}</div>')
                    selections[lim_val] = st.segmented_control(
                        label,
                        options=concern_options,
                        format_func=lambda opt: opt.replace(" concern", ""),
                        default=default_concern,
                        key=f"onboarding_{lim_val}_concern",
                        label_visibility="collapsed",
                        width="stretch",
                    )

        st.write("")
        submitted = st.form_submit_button(
            "SAVE & CONTINUE →",
            type="primary",
            width="stretch",
            disabled=bool(st.session_state.get("_safety_saving_busy", False)),
        )

    if submitted:
        if not user_id:
            st.error("Your session has expired. Please sign in again.")
            return

        st.session_state["_safety_saving_busy"] = True
        try:
            with st.spinner("Saving your joint safety preferences..."):
                st.session_state["onboarding_limitation_concerns"] = dict(selections)
                significant_limitations = [
                    lim_val
                    for lim_val, concern in selections.items()
                    if concern == "Significant concern"
                ]
                UserLimitationService().set_limitations(
                    user_id=user_id,
                    limitations=significant_limitations,
                )
            st.session_state["onboarding_step"] = 3
            st.rerun()
        except Exception as exc:
            st.error(str(exc))
        finally:
            st.session_state["_safety_saving_busy"] = False


def _render_onboarding_complete() -> None:
    is_generating_plan = bool(st.session_state.get("generating_plan", False))
    _render_onboarding_banner(
        3,
        "onboarding/plan_generation_background.webp"
        if is_generating_plan
        else "onboarding/profile_ready_background.webp",
        "FITVISION / PROFILE READY",
        "Your profile is",
        "ready.",
        "Your fitness metrics and safety assessment are saved. Build your personalized 28-day plan next.",
    )

    st.write("")
    if not is_generating_plan:
        if st.button(
            "GENERATE MY 28-DAY PLAN →",
            type="primary",
            width="stretch",
            key="onboarding_complete_continue",
        ):
            st.session_state["generating_plan"] = True
            st.rerun()
        return

    user_id = st.session_state.get("user_id")
    if not user_id:
        st.session_state["generating_plan"] = False
        st.error("Your session has expired. Please sign in again.")
        return

    try:
        with st.status("Creating your 28-day training plan...", expanded=True) as status:
            def _on_stage(msg: str) -> None:
                status.update(label=msg, state="running")
                status.write(f"• {msg}")

            generate_and_save_plan(user_id, stage_callback=_on_stage)
            status.update(
                label="Your 28-day workout plan is ready ✓",
                state="complete",
                expanded=False,
            )

        st.session_state.pop("generating_plan", None)
        st.session_state.pop("onboarding_step", None)
        st.session_state[f"_verified_ready_{user_id}"] = True
        st.session_state["screen"] = "dashboard"
        st.rerun()
    except Exception as exc:
        st.session_state["generating_plan"] = False
        st.error(f"Your training plan could not be created: {exc}")


def render_onboarding() -> None:
    top_l, top_r = st.columns([0.78, 0.22])
    with top_r:
        st.button(
            "Sign out",
            key="onboarding_signout_btn",
            width="stretch",
            on_click=sign_out_user,
        )

    onboarding_step = st.session_state.get("onboarding_step", 1)
    if onboarding_step == 2:
        _render_limitations()
        return
    if onboarding_step == 3:
        _render_onboarding_complete()
        return

    _render_onboarding_banner(
        1,
        "onboarding/profile_setup_background.webp",
        "FITVISION / PROFILE SETUP",
        "Let's build your",
        "training profile.",
        "Fill out your profile below and submit once—no page reloads while you adjust values.",
    )

    today = date.today()
    fitness_level_labels = {
        1: "Beginner",
        2: "Lightly trained",
        3: "Moderate",
        4: "Well trained",
        5: "Highly trained",
    }
    activity_level_labels = {
        1: "Mostly inactive",
        2: "Lightly active",
        3: "Moderately active",
        4: "Very active",
        5: "Highly active",
    }
    goal_options = {
        "General fitness": "general_fitness",
        "Weight management": "weight_management",
        "Strength": "strength",
        "Endurance": "endurance",
    }

    with st.form("onboarding_profile_form"):
        col1, col2 = st.columns(2, gap="medium")
        with col1:
            date_of_birth = st.date_input(
                "Date of birth",
                value=today.replace(year=today.year - 22),
                min_value=date(today.year - 100, today.month, today.day),
                max_value=date(today.year - 10, today.month, today.day),
                key="onboarding_date_of_birth",
            )
            sex = st.selectbox(
                "Sex",
                options=["Male", "Female", "Other", "Prefer not to say"],
                key="onboarding_sex",
            )
        with col2:
            height_cm = st.number_input(
                "Height (cm)",
                min_value=100.0,
                max_value=250.0,
                value=170.0,
                step=0.5,
                key="onboarding_height_cm",
            )
            weight_kg = st.number_input(
                "Weight (kg)",
                min_value=30.0,
                max_value=300.0,
                value=70.0,
                step=0.5,
                key="onboarding_weight_kg",
            )

        sl1, sl2 = st.columns(2, gap="medium")
        with sl1:
            fitness_level = st.select_slider(
                "Fitness level (1 = beginner, 5 = highly trained)",
                options=[1, 2, 3, 4, 5],
                value=3,
                key="onboarding_fitness_level",
                format_func=lambda v: f"{v} · {fitness_level_labels[v]}",
            )
        with sl2:
            activity_level = st.select_slider(
                "Daily activity level (1 = sedentary, 5 = very active)",
                options=[1, 2, 3, 4, 5],
                value=3,
                key="onboarding_activity_level",
                format_func=lambda v: f"{v} · {activity_level_labels[v]}",
            )

        col3, col4 = st.columns(2, gap="medium")
        with col3:
            goal_label = st.selectbox(
                "Primary goal",
                options=list(goal_options.keys()),
                key="onboarding_goal",
            )
        with col4:
            workout_time_min = st.slider(
                "Preferred workout duration",
                min_value=10,
                max_value=120,
                value=30,
                step=5,
                key="onboarding_workout_time",
                format="%d min",
            )

        submitted = st.form_submit_button(
            "SAVE PROFILE & CONTINUE →",
            type="primary",
            width="stretch",
            disabled=bool(st.session_state.get("_profile_saving_busy", False)),
        )

    if submitted:
        user_id = st.session_state.get("user_id")
        if not user_id:
            st.error("Your session has expired. Please sign in again.")
            return

        st.session_state["_profile_saving_busy"] = True
        try:
            with st.spinner("Saving your fitness profile..."):
                FitnessProfileService().create_profile(
                    user_id=user_id,
                    date_of_birth=date_of_birth,
                    sex=sex,
                    height_cm=height_cm,
                    weight_kg=weight_kg,
                    fitness_level=fitness_level,
                    activity_level=activity_level,
                    goal=goal_options[goal_label],
                    workout_time_min=workout_time_min,
                )
            st.session_state["onboarding_step"] = 2
            st.rerun()
        except Exception as exc:
            st.error(str(exc))
        finally:
            st.session_state["_profile_saving_busy"] = False
