"""AI Gym live trainer screen: camera view, scoped fragment updates (no app-wide flicker), pause/resume, and completion summary."""

from __future__ import annotations

from html import escape
import time
from typing import Any

import streamlit as st

from ai_gym.services.coaching.voice_pipeline import autoplay_audio
from ai_gym.services.config.workout_config import METRIC_META, METRICS_FIELDS
from ai_gym.services.execution.workout_runner import render_workout_runner
from ai_gym.services.tracking.metrics import sync_metrics_update
from app.utils.assets import get_exercise_catalog_item
from app.utils.session import (
    clear_active_workout_state,
    clear_warmup_setup_state,
    load_active_plan,
    prepare_persisted_exercise_workout,
    render_html,
    set_screen,
    ui_action_is_locked,
)
from services.analytics_service import compute_plan_analytics


def _skip_rest_timer() -> None:
    """Clear active inter-set recovery countdown cleanly inside live session fragment."""
    st.session_state["rest_until_ts"] = 0.0


def _toggle_pause() -> None:
    """Toggle pause flag before render without extra explicit st.rerun()."""
    st.session_state["workout_paused"] = not bool(st.session_state.get("workout_paused", False))


def _toggle_voice() -> None:
    """Toggle live spoken feedback preference cleanly via button callback."""
    next_val = not bool(st.session_state.get("voice_feedback_enabled", True))
    st.session_state["voice_feedback_enabled"] = next_val
    if not next_val:
        st.session_state.pop("pending_voice_cue", None)


def _resolve_day_completion_from_cache(
    workout_day_id: str | None,
    current_ex_id: str | None,
    order_index: int,
    completed_now: bool,
) -> tuple[bool, dict[str, Any] | None, bool]:
    """Resolve next incomplete exercise & day completion from in-memory cache cleanly without extra HTTP roundtrips."""
    plan = st.session_state.get("dashboard_plan_cache")
    if not isinstance(plan, dict) or not workout_day_id:
        return False, None, False
    for day in plan.get("days") or []:
        if str(day.get("id")) != str(workout_day_id):
            continue
        exercises = sorted(
            day.get("exercises") or [],
            key=lambda e: int(e.get("order_index") or 0),
        )
        incomplete = [
            ex for ex in exercises
            if str(ex.get("status") or "").lower() != "completed"
            and not (completed_now and str(ex.get("id")) == str(current_ex_id))
        ]
        if not incomplete:
            return True, None, True
        after = [ex for ex in incomplete if int(ex.get("order_index") or 0) > order_index]
        return True, (after[0] if after else incomplete[0]), False
    return False, None, False


def _end_active_workout() -> None:
    """Request a two-phase shutdown; do not block the button callback with DB work."""
    if st.session_state.get("_ending_workout_in_progress"):
        return
    if ui_action_is_locked("end_workout_btn", cooldown_seconds=1.2):
        return

    st.session_state["_ending_workout_in_progress"] = True
    st.session_state["_workout_end_phase"] = "stopping_camera"
    st.session_state["_workout_end_requested_at"] = time.monotonic()
    st.session_state["_workout_end_finalize_started"] = False
    st.session_state["_camera_release_confirmed"] = False
    st.session_state.pop("pending_voice_cue", None)


def _finalize_active_workout() -> None:
    """Persist the final confirmed workout state after browser camera release."""
    if st.session_state.get("_workout_end_finalize_started"):
        return

    st.session_state["_workout_end_finalize_started"] = True
    st.session_state["_workout_end_phase"] = "saving_progress"

    cmd = st.session_state.get("active_workout_command")
    active_ex = st.session_state.get("active_workout_exercise") or {}
    warmup_mode = bool(st.session_state.get("warmup_mode"))
    ex_id = getattr(cmd, "exercise_id", None) or st.session_state.get("exercise_id")
    workout_ex_id = (
        getattr(cmd, "workout_exercise_id", None)
        or st.session_state.get("workout_exercise_id")
    )
    workout_day_id = (
        getattr(cmd, "workout_day_id", None)
        or st.session_state.get("workout_day_id")
    )

    sets_completed = max(0, int(st.session_state.get("sets_completed") or 0))
    last_saved = max(0, int(st.session_state.get("last_saved_sets_completed") or 0))
    persisted_base = max(0, int(st.session_state.get("_persisted_completed_sets") or 0))
    target_sets = max(0, int(getattr(cmd, "sets", 0) or st.session_state.get("target_sets") or 0))
    total_reps = max(0, int(st.session_state.get("reps") or 0))
    total_duration = max(0.0, float(st.session_state.get("total_duration") or 0.0))
    started_ts = float(st.session_state.get("exercise_started_at") or time.time())
    session_sets_done = max(0, sets_completed - persisted_base)
    completed_now = target_sets > 0 and sets_completed >= target_sets

    save_error: str | None = None
    repo = None

    # Completed sets are already persisted incrementally by metrics.py. This
    # final write only catches a last confirmed set that has not yet been saved.
    if not warmup_mode and workout_ex_id and sets_completed > last_saved:
        try:
            from fitness_predictor.database.repositories.workout_plan_repository import (
                WorkoutPlanRepository,
            )
            from ai_gym.services.tracking.metrics import update_dashboard_plan_cache

            repo = WorkoutPlanRepository()
            repo.update_exercise_progress(
                workout_exercise_id=str(workout_ex_id),
                completed_sets=sets_completed,
            )
            update_dashboard_plan_cache(
                workout_exercise_id=workout_ex_id,
                completed_sets=sets_completed,
            )
        except Exception as exc:
            save_error = f"Your workout was captured, but progress could not sync to the server: {exc}"

    # Show an honest summary for every normal workout, including a session
    # stopped before its first full set. Warm-up remains a non-persisted trial.
    show_summary = (not warmup_mode) and bool(ex_id)
    next_ex: dict[str, Any] | None = None
    day_completed = False

    if show_summary and workout_ex_id:
        order_index = int(active_ex.get("order_index") or 1)
        if completed_now:
            found_cached, next_ex, day_completed = _resolve_day_completion_from_cache(
                workout_day_id=str(workout_day_id) if workout_day_id else None,
                current_ex_id=str(workout_ex_id),
                order_index=order_index,
                completed_now=True,
            )
            if workout_day_id and (not found_cached or day_completed):
                try:
                    if repo is None:
                        from fitness_predictor.database.repositories.workout_plan_repository import (
                            WorkoutPlanRepository,
                        )
                        repo = WorkoutPlanRepository()
                    if not found_cached:
                        next_ex = repo.get_next_exercise(
                            workout_day_id=str(workout_day_id),
                            current_order_index=order_index,
                        )
                        day_completed = next_ex is None
                    if day_completed and save_error is None:
                        repo.mark_day_completed(str(workout_day_id))
                except Exception as exc:
                    if save_error is None:
                        save_error = f"Workout saved, but day completion could not be refreshed: {exc}"
        else:
            # The current exercise was not completed: offer it as the resume
            # action rather than incorrectly suggesting the following exercise.
            next_ex = dict(active_ex) if active_ex else None

    if show_summary:
        try:
            meta = get_exercise_catalog_item(str(ex_id)) if ex_id else {"name": "Exercise"}
        except Exception:
            meta = {"name": "Exercise"}
        st.session_state["last_workout_summary"] = {
            "exercise_id": str(ex_id or ""),
            "exercise_name": active_ex.get("name") or meta.get("name", "Exercise"),
            "workout_day_id": str(workout_day_id or ""),
            "sets_completed": sets_completed,
            "session_sets_completed": session_sets_done,
            "target_sets": max(1, target_sets),
            "total_reps": total_reps,
            "total_duration": total_duration,
            "elapsed_seconds": max(1, int(time.time() - started_ts)),
            "next_exercise": next_ex,
            "day_completed": day_completed,
            "session_status": "completed" if completed_now else (
                "partial" if sets_completed or total_reps or total_duration else "not_started"
            ),
        }

    if save_error:
        st.session_state["_workout_save_error"] = save_error

    camera_warning = st.session_state.pop("_camera_cleanup_warning", None)

    clear_active_workout_state()
    clear_warmup_setup_state()
    # Preserve the timeout warning after the general workout-state cleanup.
    if camera_warning:
        st.session_state["_camera_cleanup_warning_for_summary"] = camera_warning
    st.session_state["_camera_release_confirmed"] = not bool(camera_warning)
    st.session_state["_force_camera_cleanup_once"] = bool(camera_warning)
    st.session_state["returning_from_workout"] = True
    st.session_state["_ending_workout_in_progress"] = False
    st.session_state.pop("_workout_end_phase", None)
    st.session_state.pop("_workout_end_requested_at", None)
    st.session_state.pop("_workout_end_finalize_started", None)

    if show_summary:
        set_screen("workout_summary", sidebar_page="Workout Plan")
    else:
        set_screen("dashboard", sidebar_page="Dashboard")


def _rerun_app_after_workout_end() -> None:
    try:
        st.rerun(scope="app")
    except TypeError:
        st.rerun()


def _return_summary_to_dashboard() -> None:
    """Return from completion summary while preserving quick return cache hint."""
    st.session_state["returning_from_workout"] = True
    set_screen("dashboard", sidebar_page="Dashboard")


def _format_metric_value(key: str, raw_value: Any) -> str:
    """Format detector metric accurately without putting degree signs on non-angles."""
    if raw_value is None:
        return "—"
    meta = METRIC_META.get(key)
    unit = meta[1] if meta else ""
    if isinstance(raw_value, bool):
        return "Yes" if raw_value else "No"
    if isinstance(raw_value, (int, float)):
        if unit == "°":
            return f"{int(round(float(raw_value)))}°"
        if unit:
            return f"{round(float(raw_value), 2)}{unit}"
        return f"{round(float(raw_value), 2)}" if isinstance(raw_value, float) else str(raw_value)
    return str(raw_value).replace("_", " ").title()


def _render_metrics_panel(context: Any, meta: dict[str, Any]) -> None:
    """Render live workout metrics & framing guidance synchronously after packet sync."""
    if not context or not hasattr(context, "state") or not context.state.playing:
        render_html(
            f"""
            <div class="fv-tracking-banner waiting">
                <strong>STARTING CAMERA & POSE AI</strong>
                <span>Allow camera access in your browser. Position at a {escape(meta['camera_view'])} angle ({escape(', '.join(meta.get('required_landmarks', [])))} in frame).</span>
            </div>
            """
        )
        return

    sync_metrics_update(context)

    tracking_state = str(st.session_state.get("tracking_state") or "waiting")
    form_status_msg = str(st.session_state.get("form_status_message") or "")
    target_duration_seconds = st.session_state.get("target_duration_seconds")
    is_time_based = target_duration_seconds is not None and int(target_duration_seconds) > 0

    sets_completed = int(st.session_state.get("sets_completed", 0))
    target_sets = int(st.session_state.get("target_sets", 0))

    if is_time_based:
        target_dur = int(target_duration_seconds)
        total_dur = max(0.0, float(st.session_state.get("total_duration", 0.0)))
        current_set_dur = max(0.0, float(st.session_state.get("current_set_duration", 0.0)))
        primary_label = "CURRENT SET"
        primary_value = f"{current_set_dur:.1f} / {target_dur}s"
        progress_ratio = current_set_dur / max(1, target_dur)
        total_label = "TOTAL HOLD"
        total_value = f"{total_dur:.1f}s"
    else:
        total_reps = int(st.session_state.get("reps", 0))
        current_set_reps = int(st.session_state.get("current_set_reps", 0))
        reps_per_set = int(st.session_state.get("reps_per_set", 0))
        primary_label = "CURRENT SET"
        primary_value = f"{current_set_reps} / {reps_per_set}"
        progress_ratio = current_set_reps / max(1, reps_per_set)
        total_label = "TOTAL REPS"
        total_value = str(total_reps)

    set_ratio = max(0.0, min(1.0, sets_completed / max(1, target_sets)))
    progress_ratio = max(0.0, min(1.0, progress_ratio))

    rest_until = float(st.session_state.get("rest_until_ts") or 0.0)
    rest_remaining = max(0, int(round(rest_until - time.time())))
    if rest_remaining > 0:
        render_html(
            f"""
            <div class="fv-rest-timer-card">
                <div>
                    <span>RECOVERY REST</span>
                    <strong>{rest_remaining}s remaining</strong>
                </div>
                <small>Catch your breath before Set {min(target_sets, sets_completed + 1)}</small>
            </div>
            """
        )
        st.button(
            "Skip Rest →",
            key="skip_rest_btn",
            width="stretch",
            on_click=_skip_rest_timer,
        )

    req_landmarks = ", ".join(meta.get("required_landmarks", [])) or "full body"
    reposition_hint = (
        f"{form_status_msg + ' ' if form_status_msg else ''}"
        f"Step back so {req_landmarks} stay clearly in frame ({meta['camera_view']} view)."
    )

    status_badge_map = {
        "tracking": ("TRACKING", "live", "Pose locked · Move smoothly with controlled tempo."),
        "body_not_visible": ("REPOSITION BODY", "warn", reposition_hint),
        "no_pose": ("NO POSE DETECTED", "warn", f"Step in front of the camera so {req_landmarks} are clearly visible."),
        "paused": ("PAUSED", "paused", "Workout paused. Click Resume when ready."),
        "waiting": ("CALIBRATING", "paused", "Waiting for your first camera pose frames..."),
    }
    badge_text, badge_cls, default_hint = status_badge_map.get(
        tracking_state,
        ("CALIBRATING", "paused", "Initializing pose landmarks..."),
    )

    render_html(
        f"""
        <div class="fv-live-heading">
            <div>
                <div class="fv-live-kicker">WORKOUT PROGRESS</div>
                <div class="fv-live-subtitle">Real-time rep & form analysis</div>
            </div>
            <div class="fv-live-status {badge_cls}">
                <span></span>
                {escape(badge_text)}
            </div>
        </div>

        <div class="fv-progress-stat-grid">
            <div class="fv-progress-stat">
                <div class="fv-progress-stat-label">{escape(total_label)}</div>
                <div class="fv-progress-stat-value">{escape(total_value)}</div>
            </div>
            <div class="fv-progress-stat">
                <div class="fv-progress-stat-label">{escape(primary_label)}</div>
                <div class="fv-progress-stat-value">{escape(primary_value)}</div>
                <div class="fv-mini-progress"><span style="width:{progress_ratio * 100:.1f}%"></span></div>
            </div>
            <div class="fv-progress-stat">
                <div class="fv-progress-stat-label">SETS</div>
                <div class="fv-progress-stat-value">{sets_completed}<span class="fv-progress-target"> / {target_sets}</span></div>
                <div class="fv-mini-progress"><span style="width:{set_ratio * 100:.1f}%"></span></div>
            </div>
        </div>

        <div class="fv-tracking-banner {badge_cls}">
            <strong>{escape(badge_text)}</strong>
            <span>{escape(default_hint)}</span>
        </div>

        <div class="fv-form-heading">
            <span>FORM METRICS</span>
            <span>{escape("LIVE" if tracking_state == "tracking" else "WAITING")}</span>
        </div>
        """
    )

    exercise_type = st.session_state.get("exercise_type")
    fields = METRICS_FIELDS.get(exercise_type, {})
    cards_html = []
    for key in fields:
        label = METRIC_META.get(key, (key.replace("_", " ").title(), ""))[0]
        if tracking_state == "tracking":
            val_text = _format_metric_value(key, st.session_state.get(key))
            state_lbl = "ACTIVE" if val_text != "—" else "STANDBY"
            state_cls = "active" if val_text != "—" else "waiting"
        else:
            val_text = "—"
            state_lbl = "WAITING"
            state_cls = "waiting"

        cards_html.append(
            f"""
            <div class="fv-metric-chip">
                <span class="fv-metric-chip-label">{escape(label)}</span>
                <strong class="fv-metric-chip-val">{escape(val_text)}</strong>
                <small class="fv-metric-chip-state {state_cls}">● {escape(state_lbl)}</small>
            </div>
            """
        )

    if cards_html:
        render_html(f'<div class="fv-metric-chip-grid">{"".join(cards_html)}</div>')

    coach_feedback = str(st.session_state.get("coach_feedback") or "").strip()
    if coach_feedback:
        render_html(
            f"""
            <div class="fv-coach-live-cue">
                <span>AI COACH CUE</span>
                <p>{escape(coach_feedback)}</p>
            </div>
            """
        )

    if st.session_state.get("audio_to_play"):
        autoplay_audio(st.session_state.pop("audio_to_play"))


@st.fragment(run_every=1.0)
def _render_live_trainer_workspace(active_command: Any, meta: dict[str, Any]) -> None:
    """Keep camera updates scoped and coordinate camera-stop acknowledgement."""
    with st.container(key="live-trainer-workspace"):
        cam_col, info_col = st.columns([1.3, 1.0], gap="medium")
        with cam_col:
            context = render_workout_runner(active_command)
        ending = bool(st.session_state.get("_ending_workout_in_progress"))
        if ending:
            render_html(
                """
                <div class="fv-workout-ending-overlay" role="status" aria-live="polite">
                    <div class="fv-workout-ending-card">
                        <div class="fv-workout-ending-brand">FITVISION</div>
                        <div class="fv-workout-ending-spinner" aria-hidden="true"><span></span><span></span><span></span></div>
                        <h2>Finishing your workout...</h2>
                        <p>Stopping your camera and saving your progress.</p>
                    </div>
                </div>
                """
            )
            camera_released = bool(st.session_state.get("_camera_release_confirmed"))
            requested_at = float(st.session_state.get("_workout_end_requested_at") or time.monotonic())
            timed_out = (time.monotonic() - requested_at) >= 6.0

            if camera_released or timed_out:
                if camera_released:
                    try:
                        # One final sync consumes the last buffered camera frames
                        # after the browser has stopped all MediaStream tracks.
                        sync_metrics_update(context, allow_stopping=True)
                    except Exception as exc:
                        st.session_state["_workout_save_error"] = (
                            f"The final camera metrics could not be synchronized: {exc}"
                        )
                else:
                    st.session_state["_camera_cleanup_warning"] = (
                        "The camera stop acknowledgement timed out. The browser cleanup was requested; "
                        "please confirm the webcam indicator is off."
                    )
                _finalize_active_workout()
                _rerun_app_after_workout_end()
            return

        with info_col:
            _render_metrics_panel(context, meta)


def render_workout_summary() -> None:
    """Rich completion screen shown when an exercise finishes, offering Next Exercise or Dashboard."""
    render_html('<div class="fv-screen-marker fv-narrow-shell"></div>')

    summary = st.session_state.get("last_workout_summary")
    if not summary:
        st.info("No recent completed workout summary is available.")
        st.button(
            "Back to Dashboard",
            type="primary",
            on_click=set_screen,
            args=("dashboard",),
            kwargs={"sidebar_page": "Dashboard"},
        )
        return

    save_err = st.session_state.pop("_workout_save_error", None)
    if save_err:
        st.warning(save_err)
    camera_warning = st.session_state.pop("_camera_cleanup_warning_for_summary", None)
    if camera_warning:
        st.warning(camera_warning)

    user_id = st.session_state.get("user_id")
    plan = load_active_plan(user_id, refresh=False) if user_id else None
    analytics = compute_plan_analytics(plan)
    ex_name = summary.get("exercise_name") or "Exercise"
    elapsed = int(summary.get("elapsed_seconds") or 0)
    elapsed_str = f"{elapsed // 60}m {elapsed % 60}s" if elapsed >= 60 else f"{elapsed}s"
    volume_val = (
        f"{int(round(summary.get('total_duration', 0)))}s total hold"
        if summary.get("total_duration", 0) > 0
        else f"{int(summary.get('total_reps', 0))} total reps"
    )
    streak_txt = f"{analytics['current_streak']}d" if analytics["current_streak"] > 0 else "Day 1"

    render_html(
        f"""
        <section class="fv-summary-hero">
            <div class="fv-eyebrow">FITVISION / WORKOUT COMPLETE</div>
            <h1 class="fv-page-heading">Well Done on <span class="fv-auth-title-accent">{escape(ex_name)}</span></h1>
            <p class="fv-muted">
                {"Day complete! Every planned movement for today is finished." if summary.get("day_completed") else ("Your completed sets have been saved securely to your plan." if int(summary.get("sets_completed") or 0) > 0 else "Session ended before a full set was completed. Your recorded activity is shown below.")}
            </p>
            <div class="fv-kpi-grid" style="margin-top:18px;">
                <div class="fv-kpi-card"><span>SETS COMPLETED</span><strong>{summary.get('sets_completed')}/{summary.get('target_sets')}</strong></div>
                <div class="fv-kpi-card"><span>VOLUME</span><strong>{escape(volume_val)}</strong></div>
                <div class="fv-kpi-card"><span>SESSION TIME</span><strong>{escape(elapsed_str)}</strong></div>
                <div class="fv-kpi-card"><span>ACTIVE STREAK</span><strong>{escape(streak_txt)}</strong></div>
            </div>
        </section>
        """
    )

    next_ex = summary.get("next_exercise")
    c1, c2, c3 = st.columns(3, gap="small")
    with c1:
        if next_ex:
            next_meta = get_exercise_catalog_item(str(next_ex.get("exercise_id")))
            action_label = (
                "RESUME: " if summary.get("session_status") in {"partial", "not_started"}
                else "NEXT: "
            )
            st.button(
                f"{action_label}{next_meta['name'].upper()} →",
                type="primary",
                width="stretch",
                key="summary_next_ex_btn",
                on_click=prepare_persisted_exercise_workout,
                args=(next_ex,),
            )
        else:
            st.button(
                "VIEW PROGRESS & BADGES →",
                type="primary",
                width="stretch",
                key="summary_progress_btn",
                on_click=set_screen,
                args=("progress",),
                kwargs={"sidebar_page": "Progress"},
            )
    with c2:
        st.button(
            "BACK TO DASHBOARD",
            width="stretch",
            key="summary_dash_btn",
            on_click=_return_summary_to_dashboard,
        )
    with c3:
        st.button(
            "OPEN WORKOUT PLAN",
            width="stretch",
            key="summary_plan_btn",
            on_click=set_screen,
            args=("workout_plan",),
            kwargs={"sidebar_page": "Workout Plan"},
        )


def render_trainer() -> None:
    st.session_state["_fitvision_app_mode"] = True

    render_html('<div class="fv-screen-marker fv-trainer-screen"></div>')

    active_command = st.session_state.get("active_workout_command")
    active_exercise = st.session_state.get("active_workout_exercise") or {}
    warmup_mode = bool(st.session_state.get("warmup_mode"))

    if active_command is None:
        st.warning("No active exercise session was found.")
        st.button(
            "Return to Dashboard",
            type="primary",
            width="stretch",
            on_click=set_screen,
            args=("dashboard",),
            kwargs={"sidebar_page": "Dashboard"},
        )
        return

    ex_id = active_command.exercise_id
    meta = get_exercise_catalog_item(ex_id)
    exercise_name = active_exercise.get("name") or meta["name"]
    target_sets = int(active_command.sets)
    current_set = min(target_sets, int(st.session_state.get("sets_completed", 0)) + 1)

    is_paused = bool(st.session_state.get("workout_paused", False))
    voice_on = bool(st.session_state.get("voice_feedback_enabled", True))
    end_lbl = "END WARM-UP" if warmup_mode else "END WORKOUT"

    h_left, h_pause, h_voice, h_end = st.columns(
        [2.2, 0.85, 0.95, 1.05],
        gap="small",
        vertical_alignment="center",
    )
    with h_left:
        render_html(
            f"""
            <div class="fv-session-header">
                <div class="fv-session-brand">FITVISION · AI GYM</div>
                <div class="fv-session-title">{escape(exercise_name)}</div>
                <div class="fv-session-subtitle">
                    {"Trial warm-up (not saved)" if warmup_mode else "Live plan workout"} · Set {current_set} of {target_sets}
                </div>
            </div>
            """
        )
    with h_pause:
        st.button(
            "RESUME" if is_paused else "PAUSE",
            key="trainer_pause_btn",
            type="secondary",
            width="stretch",
            on_click=_toggle_pause,
            disabled=bool(st.session_state.get("_ending_workout_in_progress", False)),
        )
    with h_voice:
        st.button(
            "VOICE: ON" if voice_on else "VOICE: OFF",
            key="trainer_voice_btn",
            type="secondary",
            width="stretch",
            on_click=_toggle_voice,
            disabled=bool(st.session_state.get("_ending_workout_in_progress", False)),
        )
    with h_end:
        st.button(
            end_lbl,
            type="primary",
            width="stretch",
            key="end_ai_gym_workout",
            disabled=bool(st.session_state.get("_ending_workout_in_progress", False)),
            on_click=_end_active_workout,
        )

        if ex_id:
            from ai_gym.services.coaching.exercise_instructions import get_exercise_coaching_text

            if not st.session_state.get("coach_feedback"):
                st.session_state["coach_feedback"] = get_exercise_coaching_text(
                    ex_id,
                    "exercise_started",
                    set_num=int(st.session_state.get("sets_completed", 0)) + 1,
                    target_sets=int(active_command.sets),
                )

    render_html(
        f"""
        <div class="fv-camera-guide-bar">
            <span><strong>TARGET:</strong> {target_sets} sets × {str(active_command.target_reps) + ' reps' if active_command.target_reps else str(active_command.target_duration_seconds) + 's'}</span>
            <span><strong>CAMERA VIEW:</strong> {escape(meta['camera_view'].title())} ({escape(', '.join(meta.get('required_landmarks', [])))})</span>
            <span><strong>TIP:</strong> {escape(meta['camera_tip'])}</span>
        </div>
        """
    )

    _render_live_trainer_workspace(active_command, meta)
