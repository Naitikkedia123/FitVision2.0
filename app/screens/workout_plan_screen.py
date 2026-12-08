"""Interactive 4-Week Workout Plan screen isolated inside @st.fragment with st.form popovers and multi-stage status."""

from __future__ import annotations

from datetime import date
from typing import Any

import streamlit as st

from app.components.sidebar import render_product_sidebar
from app.utils.assets import get_exercise_catalog_item
from app.utils.session import (
    generate_and_save_plan,
    launch_persisted_exercise_workout,
    load_active_plan,
    load_profile_and_limitations,
    render_html,
    ui_action_is_locked,
)
from database.repositories.workout_plan_repository import WorkoutPlanRepository
from integration.workout_adapter import is_workout_exercise_executable
from services.analytics_service import (
    build_user_profile_from_db,
    compute_plan_analytics,
    estimate_day_minutes,
    get_safe_replacement_candidates,
)
from services.session_cache import invalidate_plan_cache


@st.fragment
def _render_plan_workspace_fragment(
    user_id: str,
    profile: dict[str, Any] | None,
    limitations: list[str],
    initial_plan: dict[str, Any],
) -> None:
    """Interactive Week 1-4 explorer, exercise swaps, rest/skip, and rescheduling without full-app reruns."""
    toast_msg = st.session_state.pop("_plan_fragment_toast", None)
    if toast_msg:
        st.toast(toast_msg, icon="✅")

    # Reload fresh plan inside fragment only after mutations invalidated session cache
    if st.session_state.pop("_plan_fragment_needs_refresh", False):
        with st.spinner("Refreshing updated workout schedule..."):
            plan = load_active_plan(user_id, refresh=True) or initial_plan
    else:
        plan = load_active_plan(user_id) or initial_plan

    user_obj = build_user_profile_from_db(profile, limitations, user_id=user_id) if profile else None
    analytics = compute_plan_analytics(plan)
    days = sorted(plan.get("days") or [], key=lambda d: int(d.get("day_number") or 0))
    repo = WorkoutPlanRepository()

    week_labels = ["Week 1", "Week 2", "Week 3", "Week 4"]
    default_week = f"Week {max(1, min(4, (analytics['current_day_number'] - 1) // 7 + 1))}"
    chosen_week_label = st.segmented_control(
        "Select Week",
        options=week_labels,
        default=st.session_state.get("selected_plan_week", default_week),
        key="plan_week_pills",
        label_visibility="collapsed",
    )
    if not chosen_week_label:
        chosen_week_label = default_week
    st.session_state["selected_plan_week"] = chosen_week_label
    week_num = int(chosen_week_label.split()[-1])

    week_stats = next(
        (w for w in analytics["weekly_breakdown"] if w["week_number"] == week_num),
        {"days_completed": 0, "days_total": 7, "sets_completed": 0, "sets_planned": 0, "estimated_minutes": 0},
    )

    render_html(
        f"""
        <div class="fv-week-summary-bar">
            <span><strong>Week {week_num} Summary</strong></span>
            <span>{week_stats['days_completed']}/{week_stats['days_total']} Days Completed</span>
            <span>{week_stats['sets_completed']}/{week_stats['sets_planned']} Sets Logged</span>
            <span>~ {week_stats['estimated_minutes']} total active min</span>
        </div>
        """
    )

    week_days = [
        d for d in days
        if int(d.get("week_number") or ((int(d.get("day_number") or 1) - 1) // 7 + 1)) == week_num
    ]

    for day in week_days:
        day_id = str(day.get("id"))
        day_num = int(day.get("day_number") or 1)
        day_date_raw = str(day.get("workout_date") or "")[:10]
        day_state = str(day.get("workout_state") or "available").lower()
        exercises = sorted(day.get("exercises") or [], key=lambda e: int(e.get("order_index") or 0))
        est_min = estimate_day_minutes(day)
        is_current = day_num == analytics["current_day_number"]

        if bool(day.get("is_partial")) and day_state != "completed":
            done_ex = int(day.get("completed_exercises") or 0)
            tot_ex = int(day.get("total_exercises") or len(exercises))
            status_tag = f"Partial · {done_ex}/{tot_ex} done"
        else:
            status_tag = {
                "completed": "Completed",
                "available": "Today · Available" if is_current else "Available",
                "locked": "Upcoming (Locked)",
                "missed": "Missed (Can Start or Skip)",
                "rest": "Rest Day",
                "skipped": "Skipped",
            }.get(day_state, day_state.title())

        with st.expander(
            f"Day {day_num} · {day_date_raw} · {status_tag} · ~{est_min} min ({len(exercises)} exercises)",
            expanded=is_current,
        ):
            existing_ex_ids = {str(ex.get("exercise_id")) for ex in exercises}

            for ex in exercises:
                ex_row_id = str(ex.get("id"))
                ex_id = str(ex.get("exercise_id"))
                meta = get_exercise_catalog_item(ex_id)
                sets = int(ex.get("sets") or 1)
                done_sets = int(ex.get("completed_sets") or 0)
                target_str = (
                    f"{sets} sets × {ex['target_reps']} reps"
                    if ex.get("target_reps")
                    else f"{sets} sets × {ex.get('target_duration_seconds', 30)}s"
                )
                ex_done = str(ex.get("status") or "").lower() == "completed" or done_sets >= sets

                c_img, c_info, c_act = st.columns([0.52, 2.45, 1.53], gap="small", vertical_alignment="center")
                with c_img:
                    if meta["image_uri"]:
                        st.image(meta["image_uri"], width=72)
                with c_info:
                    st.markdown(f"**{meta['name']}** — {target_str}")
                    st.caption(
                        f"Status: {'Completed ✓' if ex_done else f'{done_sets}/{sets} sets done'} · "
                        f"Muscles: {meta['muscles']}"
                    )
                with c_act:
                    with st.container(horizontal=True):
                        if not ex_done and day_state not in {"locked", "rest", "skipped"}:
                            if is_workout_exercise_executable(ex):
                                if st.button(
                                    "Start →",
                                    key=f"plan_start_{ex_row_id}",
                                    type="primary",
                                    width="stretch",
                                ):
                                    with st.spinner("Launching AI Gym..."):
                                        launch_persisted_exercise_workout(ex, day_number=day_num)
                                    return

                        if not ex_done and day_state not in {"completed", "rest", "skipped"}:
                            with st.popover("Swap", width="stretch"):
                                candidates = get_safe_replacement_candidates(
                                    ex_id,
                                    user_obj,
                                    limitations=limitations,
                                    existing_day_exercise_ids=existing_ex_ids,
                                )
                                if not candidates:
                                    st.caption("No alternative safe exercises match your limitations.")
                                else:
                                    choice_map = {
                                        f"{c['name']} ({c['sets']}x {str(c['target_reps']) + ' reps' if c['target_reps'] else str(c['target_duration_seconds']) + 's'})": c
                                        for c in candidates
                                    }
                                    with st.form(f"swap_form_{ex_row_id}", border=False):
                                        chosen_label = st.selectbox(
                                            "Safe replacement",
                                            options=list(choice_map.keys()),
                                            key=f"swap_sel_{ex_row_id}",
                                        )
                                        swap_submitted = st.form_submit_button(
                                            "Confirm Swap",
                                            type="primary",
                                            width="stretch",
                                        )
                                    if swap_submitted:
                                        chosen = choice_map[chosen_label]
                                        try:
                                            with st.spinner(f"Swapping in {chosen['name']}..."):
                                                repo.replace_day_exercise(
                                                    ex_row_id,
                                                    chosen["id"],
                                                    sets=chosen["sets"],
                                                    target_reps=chosen["target_reps"],
                                                    target_duration_seconds=chosen["target_duration_seconds"],
                                                )
                                                invalidate_plan_cache(user_id)
                                                st.session_state.pop("dashboard_plan_cache", None)
                                                st.session_state["_plan_fragment_needs_refresh"] = True
                                                st.session_state["_plan_fragment_toast"] = f"Swapped in {chosen['name']}."
                                            st.rerun(scope="fragment")
                                        except Exception as exc:
                                            st.error(f"Could not swap exercise: {exc}")

            # Day-level adjustments batched inside a form for date reschedule
            st.divider()
            d_c1, d_c2 = st.columns([1.8, 1.0], gap="small", vertical_alignment="center")
            with d_c1:
                parsed_date = date.today()
                try:
                    if day_date_raw:
                        parsed_date = date.fromisoformat(day_date_raw)
                except Exception:
                    pass
                with st.form(f"reschedule_form_{day_id}", border=False):
                    r_col1, r_col2 = st.columns([1.3, 1.0], gap="small")
                    with r_col1:
                        new_date = st.date_input(
                            "Reschedule date",
                            value=parsed_date,
                            key=f"reschedule_date_{day_id}",
                            label_visibility="collapsed",
                        )
                    with r_col2:
                        resched_submitted = st.form_submit_button(
                            "Move to Date",
                            width="stretch",
                        )
                if resched_submitted:
                    try:
                        with st.spinner("Updating schedule date..."):
                            repo.reschedule_day(day_id, new_date.isoformat())
                            invalidate_plan_cache(user_id)
                            st.session_state.pop("dashboard_plan_cache", None)
                            st.session_state["_plan_fragment_needs_refresh"] = True
                            st.session_state["_plan_fragment_toast"] = f"Moved Day {day_num} to {new_date.isoformat()}."
                        st.rerun(scope="fragment")
                    except Exception as exc:
                        st.error(f"Could not reschedule day: {exc}")

            with d_c2:
                if day_state in {"rest", "skipped"}:
                    if st.button("Restore Day", key=f"restore_day_{day_id}", width="stretch"):
                        try:
                            with st.spinner("Restoring workout day..."):
                                repo.update_day_status(day_id, "available")
                                invalidate_plan_cache(user_id)
                                st.session_state.pop("dashboard_plan_cache", None)
                                st.session_state["_plan_fragment_needs_refresh"] = True
                                st.session_state["_plan_fragment_toast"] = f"Restored Day {day_num}."
                            st.rerun(scope="fragment")
                        except Exception as exc:
                            st.error(f"Could not restore day: {exc}")
                elif day_state != "completed":
                    target_status = "rest" if day_state == "available" else "skipped"
                    btn_txt = "Mark Rest Day" if target_status == "rest" else "Skip Missed Day"
                    if st.button(btn_txt, key=f"status_day_{day_id}", width="stretch"):
                        try:
                            with st.spinner("Saving day status..."):
                                repo.update_day_status(day_id, target_status)
                                invalidate_plan_cache(user_id)
                                st.session_state.pop("dashboard_plan_cache", None)
                                st.session_state["_plan_fragment_needs_refresh"] = True
                                st.session_state["_plan_fragment_toast"] = f"Updated Day {day_num} to {target_status}."
                            st.rerun(scope="fragment")
                        except Exception as exc:
                            st.error(f"Could not update day status: {exc}")


def render_workout_plan() -> None:
    render_product_sidebar("Workout Plan")

    user_id = st.session_state.get("user_id")
    if not user_id:
        st.error("Your session is unavailable.")
        return

    with st.spinner("Loading your 4-week workout plan..."):
        plan = load_active_plan(user_id)
        if plan is None:
            st.warning("No active workout plan found.")
            return
        profile, limitations = load_profile_and_limitations(user_id)

    regen_busy = bool(st.session_state.get("_plan_regen_busy", False))
    top_l, top_r = st.columns([0.74, 0.26], gap="medium", vertical_alignment="bottom")
    with top_l:
        render_html(
            """
            <div class="fv-eyebrow">FITVISION / 28-DAY PROGRAM</div>
            <h1 class="fv-page-heading">Your 4-Week Workout Plan</h1>
            <p class="fv-muted">
                Browse each week, mark recovery days, swap exercises safely within your limitations, or start any session.
            </p>
            """
        )
    with top_r:
        regen_clicked = st.button(
            "↻ REGENERATE PLAN",
            type="secondary",
            width="stretch",
            key="plan_regenerate_btn",
            disabled=regen_busy,
            help="Build a fresh 28-day plan using your current profile and limitations.",
        )

    if regen_clicked and not ui_action_is_locked("plan_regenerate_btn", cooldown_seconds=1.5):
        st.session_state["_plan_regen_busy"] = True
        try:
            with st.status("Rebuilding your personalized 28-day plan...", expanded=True) as status:
                def _on_stage(msg: str) -> None:
                    status.update(label=msg, state="running")
                    status.write(f"• {msg}")

                plan = generate_and_save_plan(
                    user_id, archive_existing=True, stage_callback=_on_stage
                )
                status.update(label="New 28-day plan saved ✓", state="complete", expanded=False)
            st.toast("28-day workout plan regenerated!", icon="✅")
        except Exception as exc:
            st.error(f"Could not regenerate plan: {exc}")
        finally:
            st.session_state["_plan_regen_busy"] = False

    _render_plan_workspace_fragment(user_id, profile, limitations, plan)
