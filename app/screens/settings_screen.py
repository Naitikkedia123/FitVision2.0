"""Profile & Settings screen: update metrics/limitations, rebuild plan, tune camera & rest preferences, change password."""

from __future__ import annotations

import streamlit as st

from app.components.sidebar import render_product_sidebar
from app.utils.session import (
    generate_and_save_plan,
    load_profile_and_limitations,
    render_html,
    sign_out_user,
)
from services.auth_service import AuthService
from services.fitness_profile_service import FitnessProfileService
from services.session_cache import invalidate_profile_cache
from services.user_limitation_service import UserLimitationService


_ALL_LIMITATIONS = ["knee", "hip", "shoulder", "wrist", "back", "ankle"]


def render_settings() -> None:
    render_product_sidebar("Profile & Settings")
    render_html('<div class="fv-screen-marker fv-narrow-shell"></div>')

    user_id = st.session_state.get("user_id")
    if not user_id:
        st.error("Your session is unavailable.")
        return

    profile, limitations = load_profile_and_limitations(user_id)
    if profile is None:
        st.warning("Complete onboarding to unlock settings.")
        return

    render_html(
        """
        <div class="fv-eyebrow">FITVISION / ACCOUNT & PREFERENCES</div>
        <h1 class="fv-page-heading">Profile & Settings</h1>
        <p class="fv-muted">
            Adjust your fitness profile, joint safety filters, live AI Gym camera cadence, rest timers, or account security.
        </p>
        """
    )

    tab_profile, tab_trainer, tab_security = st.tabs(
        ["Fitness Profile & Plan", "AI Gym & Voice", "Account & Security"],
        on_change="rerun",
    )

    if tab_profile.open:
        with tab_profile:
            goal_options = {
                "General fitness": "general_fitness",
                "Weight management": "weight_management",
                "Strength": "strength",
                "Endurance": "endurance",
            }
            goal_labels = list(goal_options.keys())
            current_goal = str(profile.get("goal") or "general_fitness")
            default_idx = next(
                (i for i, k in enumerate(goal_labels) if goal_options[k] == current_goal),
                0,
            )

            with st.form("settings_profile_form", clear_on_submit=False):
                st.subheader("Update Fitness Profile")
                c1, c2 = st.columns(2, gap="medium")
                with c1:
                    height_cm = st.number_input(
                        "Height (cm)",
                        min_value=100.0,
                        max_value=250.0,
                        value=float(profile.get("height_cm") or 170.0),
                        step=0.5,
                        key="settings_height",
                    )
                    weight_kg = st.number_input(
                        "Weight (kg)",
                        min_value=30.0,
                        max_value=300.0,
                        value=float(profile.get("weight_kg") or 70.0),
                        step=0.5,
                        key="settings_weight",
                    )
                    fitness_level = st.select_slider(
                        "Fitness level",
                        options=[1, 2, 3, 4, 5],
                        value=int(profile.get("fitness_level") or 3),
                        key="settings_fitness",
                    )
                with c2:
                    activity_level = st.select_slider(
                        "Activity level",
                        options=[1, 2, 3, 4, 5],
                        value=int(profile.get("activity_level") or 3),
                        key="settings_activity",
                    )
                    selected_goal_label = st.selectbox(
                        "Primary goal",
                        options=goal_labels,
                        index=default_idx,
                        key="settings_goal",
                    )
                    workout_time_min = st.slider(
                        "Preferred session duration (min)",
                        min_value=10,
                        max_value=120,
                        value=int(profile.get("workout_time_min") or 30),
                        step=5,
                        key="settings_time",
                    )

                st.subheader("Physical / Joint Limitations")
                selected_lims = st.pills(
                    "Select any joint areas requiring conservative exercise filtering",
                    options=_ALL_LIMITATIONS,
                    default=[lim for lim in limitations if lim in _ALL_LIMITATIONS],
                    selection_mode="multi",
                    format_func=str.title,
                    key="settings_limitations",
                )
                selected_lims = list(selected_lims or [])

                regenerate_after_save = st.checkbox(
                    "Rebuild my 28-day workout plan automatically after saving changes",
                    value=False,
                    key="settings_regen_checkbox",
                )

                save_submitted = st.form_submit_button(
                    "SAVE PROFILE CHANGES",
                    type="primary",
                    width="stretch",
                    key="save_profile_btn",
                )

            if save_submitted:
                if st.session_state.get("_settings_save_busy"):
                    st.info("Saving changes...")
                else:
                    st.session_state["_settings_save_busy"] = True
                    try:
                        if regenerate_after_save:
                            with st.status("Saving profile & rebuilding 28-day plan...", expanded=True) as status:
                                status.write("• Updating fitness metrics & joint safety filters...")
                                FitnessProfileService().update_profile(
                                    user_id=user_id,
                                    updates={
                                        "height_cm": height_cm,
                                        "weight_kg": weight_kg,
                                        "fitness_level": fitness_level,
                                        "activity_level": activity_level,
                                        "goal": goal_options[selected_goal_label],
                                        "workout_time_min": workout_time_min,
                                    },
                                )
                                UserLimitationService().set_limitations(
                                    user_id=user_id,
                                    limitations=selected_lims,
                                )
                                invalidate_profile_cache(user_id)
                                generate_and_save_plan(
                                    user_id,
                                    archive_existing=True,
                                    stage_callback=lambda msg: status.write(f"• {msg}"),
                                )
                                status.update(
                                    label="Profile saved & 28-day plan rebuilt ✓",
                                    state="complete",
                                    expanded=False,
                                )
                            st.toast("Profile saved and 28-day plan rebuilt.")
                            st.success("Profile updated and your new 28-day plan is active.")
                        else:
                            with st.spinner("Saving fitness profile & limitations..."):
                                FitnessProfileService().update_profile(
                                    user_id=user_id,
                                    updates={
                                        "height_cm": height_cm,
                                        "weight_kg": weight_kg,
                                        "fitness_level": fitness_level,
                                        "activity_level": activity_level,
                                        "goal": goal_options[selected_goal_label],
                                        "workout_time_min": workout_time_min,
                                    },
                                )
                                UserLimitationService().set_limitations(
                                    user_id=user_id,
                                    limitations=selected_lims,
                                )
                                invalidate_profile_cache(user_id)
                            st.toast("Profile & limitations saved.")
                            st.success("Profile & limitations saved successfully.")
                    except Exception as exc:
                        st.error(f"Could not save changes: {exc}")
                    finally:
                        st.session_state["_settings_save_busy"] = False

    if tab_trainer.open:
        with tab_trainer:
            cadence_map = {
                "Responsive (150ms · faster feedback, higher CPU)": 150,
                "Balanced (250ms · recommended)": 250,
                "Battery Saver (400ms · lower CPU/battery)": 400,
            }
            cur_ms = int(st.session_state.get("camera_inference_interval_ms", 250))
            cadence_keys = list(cadence_map.keys())
            default_cad_idx = next(
                (i for i, k in enumerate(cadence_keys) if cadence_map[k] == cur_ms),
                1,
            )

            with st.form("settings_trainer_form", clear_on_submit=False):
                st.subheader("AI Gym Camera & Coaching Preferences")
                voice_enabled = st.toggle(
                    "Enable spoken voice coaching during live sets (Browser Voice / gTTS)",
                    value=bool(st.session_state.get("voice_feedback_enabled", True)),
                    key="settings_voice_toggle",
                )
                rest_choice = st.select_slider(
                    "Default rest timer between completed sets (seconds)",
                    options=[0, 15, 30, 45, 60, 90],
                    value=int(st.session_state.get("rest_duration_seconds", 45)),
                    format_func=lambda s: "Off" if s == 0 else f"{s}s",
                    key="settings_rest_slider",
                )
                chosen_cadence = st.selectbox(
                    "Browser pose analysis frame interval",
                    options=cadence_keys,
                    index=default_cad_idx,
                    key="settings_cadence_select",
                )
                prefs_submitted = st.form_submit_button(
                    "SAVE AI GYM PREFERENCES",
                    type="primary",
                    width="stretch",
                    key="save_trainer_prefs_btn",
                )

            if prefs_submitted:
                st.session_state["voice_feedback_enabled"] = voice_enabled
                st.session_state["rest_duration_seconds"] = int(rest_choice)
                st.session_state["camera_inference_interval_ms"] = cadence_map[chosen_cadence]
                st.toast("AI Gym preferences saved.")
                st.success("AI Gym preferences updated and active for your next session.")

    if tab_security.open:
        with tab_security:
            st.subheader("Account Information")
            st.text_input(
                "Signed-in Email",
                value=str(st.session_state.get("user_email") or ""),
                disabled=True,
                key="settings_email_readonly",
            )

            with st.form("settings_password_form", clear_on_submit=True):
                st.subheader("Change Password")
                new_pw = st.text_input(
                    "New Password",
                    type="password",
                    placeholder="Minimum 6 characters",
                    key="settings_new_pw",
                )
                confirm_pw = st.text_input(
                    "Confirm New Password",
                    type="password",
                    placeholder="Repeat new password",
                    key="settings_confirm_pw",
                )
                pw_submitted = st.form_submit_button(
                    "Update Password",
                    type="primary",
                    key="settings_update_pw_btn",
                )

            if pw_submitted:
                if st.session_state.get("_settings_pw_busy"):
                    st.info("Updating password...")
                elif len(new_pw) < 6:
                    st.error("Password must contain at least 6 characters.")
                elif new_pw != confirm_pw:
                    st.error("Passwords do not match.")
                else:
                    st.session_state["_settings_pw_busy"] = True
                    try:
                        with st.spinner("Updating your FitVision password..."):
                            AuthService().update_password(new_pw)
                        st.toast("Password updated.")
                        st.success("Your password has been updated.")
                    except Exception as exc:
                        st.error(f"Could not update password: {exc}")
                    finally:
                        st.session_state["_settings_pw_busy"] = False

            st.divider()
            st.button(
                "SIGN OUT OF FITVISION",
                type="secondary",
                width="stretch",
                key="settings_signout_btn",
                on_click=sign_out_user,
            )
