"""Dashboard screen using @st.fragment and on_click callbacks so day switches never reload the whole app."""

from __future__ import annotations

from datetime import date, datetime
from html import escape
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from app.components.sidebar import render_product_sidebar
from app.utils.assets import asset_data_uri, get_exercise_catalog_item
from app.utils.session import (
    get_display_name,
    launch_persisted_exercise_workout,
    load_active_plan,
    load_profile_and_limitations,
    render_html,
    set_screen,
    ui_action_is_locked,
)
from integration.workout_adapter import is_workout_exercise_executable
from services.analytics_service import (
    compute_plan_analytics,
    estimate_day_minutes,
    select_focus_day,
)
from services.coach_service import FitVisionCoachService


def _time_greeting() -> str:
    hour = datetime.now().hour
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def _select_dashboard_day(day_number: int) -> None:
    st.session_state["dashboard_selected_day_number"] = int(day_number)


@st.fragment
def _render_dashboard_workout_fragment(
    days: list[dict[str, Any]],
    focus_day: dict[str, Any],
    analytics: dict[str, Any],
) -> None:
    """Isolated fragment for interactive 28-day rail + selected day workout list."""
    ordered_days = sorted(days, key=lambda x: int(x.get("day_number") or 0))
    valid_day_numbers = {int(d.get("day_number") or 0) for d in ordered_days}
    default_day_num = int(focus_day.get("day_number") or 1)
    selected_day_num = int(
        st.session_state.get("dashboard_selected_day_number") or default_day_num
    )
    if selected_day_num not in valid_day_numbers:
        selected_day_num = default_day_num
        st.session_state["dashboard_selected_day_number"] = selected_day_num

    # Let user pick Week 1..4 cleanly or jump straight across any day in that week
    default_week = max(1, min(4, (selected_day_num - 1) // 7 + 1))
    week_options = ["Week 1", "Week 2", "Week 3", "Week 4"]
    chosen_week = st.segmented_control(
        "Plan Week",
        options=week_options,
        default=week_options[default_week - 1],
        key="dash_week_selector",
        label_visibility="collapsed",
    )
    active_week = int(chosen_week.split()[-1]) if chosen_week else default_week
    week_days = [
        d for d in ordered_days
        if max(1, min(4, int(d.get("week_number") or ((int(d.get("day_number") or 1) - 1) // 7 + 1)))) == active_week
    ]
    if week_days and selected_day_num not in {int(d.get("day_number") or 0) for d in week_days}:
        # Keep currently inspected day visible in that week when switching week tabs
        selected_day_num = int(week_days[0].get("day_number") or 1)
        st.session_state["dashboard_selected_day_number"] = selected_day_num

    with st.container(key="dashboard-day-rail"):
        for d_item in week_days:
            d_num = int(d_item.get("day_number") or 1)
            d_state = str(d_item.get("workout_state") or "available").lower()
            is_partial = bool(d_item.get("is_partial"))
            is_sel = d_num == selected_day_num
            if is_partial and d_state != "completed":
                state_badge = "Part"
            else:
                state_badge = {
                    "completed": "Done",
                    "rest": "Rest",
                    "skipped": "Skip",
                    "missed": "Miss",
                    "locked": "Lock",
                }.get(d_state, "Today" if d_num == analytics["current_day_number"] else "Open")
            st.button(
                f"D{d_num} · {state_badge}",
                key=f"dash_rail_day_{d_num}",
                type="primary" if is_sel else "secondary",
                width="stretch",
                on_click=_select_dashboard_day,
                args=(d_num,),
            )

    selected_day = next(
        (d for d in ordered_days if int(d.get("day_number") or 0) == selected_day_num),
        focus_day,
    )
    selected_exercises = sorted(
        selected_day.get("exercises") or [],
        key=lambda e: int(e.get("order_index") or 0),
    )
    est_minutes = estimate_day_minutes(selected_day)
    day_state = str(selected_day.get("workout_state") or "available").lower()
    is_locked = day_state == "locked"
    day_date_str = str(selected_day.get("workout_date") or "")[:10]

    render_html(
        f"""
        <div class="fv-card-header-row">
            <div>
                <div class="fv-eyebrow">SELECTED SESSION · {escape(day_date_str)}</div>
                <h2 class="fv-section-heading">Day {selected_day_num} Training Session</h2>
            </div>
            <span class="fv-duration-pill">~ {est_minutes} min</span>
        </div>
        """
    )

    if day_state == "rest":
        st.info("Day marked as Rest & Recovery. Restore it in Workout Plan anytime.")
    elif day_state == "skipped":
        st.info("This workout day was marked skipped. You can restore or reschedule it in Workout Plan.")
    elif is_locked:
        st.info("This day is scheduled for a future date and unlocks automatically on that calendar date.")
    elif bool(selected_day.get("is_partial")) and not selected_day.get("is_completed"):
        done_ex = int(selected_day.get("completed_exercises") or 0)
        tot_ex = int(selected_day.get("total_exercises") or len(selected_exercises))
        done_s = int(selected_day.get("completed_sets") or 0)
        tot_s = int(selected_day.get("total_sets") or 0)
        pct = int(round((done_s / max(1, tot_s)) * 100)) if tot_s > 0 else 0
        render_html(
            f"""
            <div class="fv-partial-progress-banner">
                <div class="fv-partial-progress-icon">🏃</div>
                <div class="fv-partial-progress-body">
                    <strong>Partial progress logged ({done_ex}/{tot_ex} exercises · {done_s}/{tot_s} sets).</strong>
                    <span>Resume below to complete this day's remaining exercises.</span>
                </div>
                <div class="fv-partial-progress-meter">
                    <span>{pct}%</span>
                    <div class="fv-mini-progress"><span style="width:{pct}%"></span></div>
                </div>
            </div>
            """
        )

    next_unfinished = None
    for idx, ex in enumerate(selected_exercises, start=1):
        ex_id = str(ex.get("exercise_id") or "")
        meta = get_exercise_catalog_item(ex_id)
        ex_name = meta["name"]
        sets = int(ex.get("sets") or 1)
        done_sets = int(ex.get("completed_sets") or 0)
        target_reps = ex.get("target_reps")
        target_dur = ex.get("target_duration_seconds")
        dosage_text = (
            f"{sets} sets × {target_reps} reps"
            if target_reps
            else f"{sets} sets × {target_dur}s"
        )
        status_val = str(ex.get("status") or "pending").lower()
        is_ex_done = status_val == "completed" or done_sets >= sets
        badge_text = "Completed" if is_ex_done else (f"{done_sets}/{sets} sets" if done_sets > 0 else "Ready")
        badge_cls = "done" if is_ex_done else ("progress" if done_sets > 0 else "ready")

        if next_unfinished is None and not is_ex_done and is_workout_exercise_executable(ex):
            next_unfinished = ex

        render_html(
            f"""
            <div class="fv-exercise-row">
                <div class="fv-exercise-row-index">{idx}</div>
                <img src="{meta['image_uri']}" alt="{escape(ex_name)}" class="fv-exercise-row-thumb" />
                <div class="fv-exercise-row-info">
                    <strong>{escape(ex_name)}</strong>
                    <span>{escape(dosage_text)} · {escape(meta['camera_view'].title())} view</span>
                </div>
                <span class="fv-row-status-pill {badge_cls}">{escape(badge_text)}</span>
            </div>
            """
        )

    st.write("")
    if next_unfinished is not None and not is_locked and day_state not in {"rest", "skipped"}:
        next_meta = get_exercise_catalog_item(str(next_unfinished["exercise_id"]))
        cta_left, cta_right = st.columns([1.35, 1.0], gap="small", vertical_alignment="center")
        with cta_left:
            render_html(
                f"""
                <div class="fv-next-up-card">
                    <div class="fv-next-up-image">
                        <img src="{next_meta['image_uri']}" alt="" />
                    </div>
                    <div>
                        <span>NEXT UP</span>
                        <strong>{escape(next_meta['name'])}</strong>
                        <small>{next_unfinished.get('sets', 2)} sets · {escape(next_meta['muscles'])}</small>
                    </div>
                </div>
                """
            )
        with cta_right:
            if st.button(
                "START WORKOUT →",
                type="primary",
                width="stretch",
                key=f"dash_start_{next_unfinished['id']}",
            ):
                if not ui_action_is_locked("dash_start_workout"):
                    try:
                        with st.spinner("Launching AI Gym Trainer..."):
                            launch_persisted_exercise_workout(
                                next_unfinished, day_number=selected_day_num
                            )
                    except Exception as exc:
                        st.error(f"Could not start exercise: {exc}")
    elif selected_day.get("is_completed"):
        st.success("All exercises in this session are complete!")


def render_dashboard() -> None:
    render_product_sidebar("Dashboard")

    user_id = st.session_state.get("user_id")
    if not user_id:
        st.error("Your session is unavailable. Please sign in again.")
        return

    st.session_state["returning_from_workout"] = False
    save_err = st.session_state.pop("_workout_save_error", None)
    if save_err:
        st.warning(save_err)

    with st.spinner("Loading your dashboard plan..."):
        plan = load_active_plan(user_id)
        if plan is None:
            st.warning("No active training plan was found.")
            st.button(
                "OPEN PROFILE SETUP →",
                type="primary",
                on_click=lambda: st.session_state.update({"onboarding_step": 1}),
            )
            return
        profile, limitations = load_profile_and_limitations(user_id)

    days = plan.get("days") or []
    if not days:
        st.warning("No workout days are available in your plan yet.")
        return

    today = date.today()
    analytics = compute_plan_analytics(plan, today=today)
    focus_day = select_focus_day(plan, today=today) or days[0]

    display_name = get_display_name()
    initials = "".join(part[0] for part in display_name.split()[:2]).upper() or "FV"
    goal_label = str((profile or {}).get("goal") or "general_fitness").replace("_", " ").title()
    banner_uri = asset_data_uri("onboarding/747753d3-5020-42ed-b0a8-38e6993f22a2.png", max_width=1400)

    coach_tip = FitVisionCoachService(groq_client=False).generate_daily_insight(
        profile=profile,
        limitations=limitations,
        analytics=analytics,
        focus_day=focus_day,
    )

    render_html(
        f"""
        <section class="fv-dashboard-hero">
            {f'<img src="{banner_uri}" alt="" class="fv-dashboard-hero-athlete" />' if banner_uri else ''}
            <div class="fv-dashboard-hero-halo" aria-hidden="true"></div>
            <div class="fv-dashboard-hero-top">
                <div class="fv-dashboard-hero-left">
                    <div class="fv-eyebrow">FITVISION · AI GYM TRAINER</div>
                    <h1 class="fv-hero-greeting">
                        {_time_greeting()}, <span class="fv-auth-title-accent">{escape(display_name)}</span> 👋
                    </h1>
                    <p class="fv-hero-subline">
                        Program Focus: <strong>{escape(goal_label)}</strong> ·
                        Day {analytics['current_day_number']} of {analytics['total_days']} ·
                        {analytics['completion_pct']:.0f}% complete
                    </p>
                </div>
                <div class="fv-dashboard-user-pill">
                    <span class="fv-user-avatar">{escape(initials)}</span>
                    <div>
                        <strong>{escape(display_name)}</strong>
                        <small>{escape(goal_label)} Plan</small>
                    </div>
                </div>
            </div>
            <div class="fv-coach-insight-strip">
                <span class="fv-insight-tag">✦ AI COACH INSIGHT</span>
                <span>{escape(coach_tip)}</span>
            </div>
        </section>
        """
    )

    left_col, right_col = st.columns([1.48, 1.0], gap="large")

    with left_col:
        _render_dashboard_workout_fragment(days, focus_day, analytics)

        st.write("")
        with st.container(horizontal=True):
            st.button(
                "Manage Plan",
                key="dash_to_plan",
                width="stretch",
                on_click=set_screen,
                args=("workout_plan",),
                kwargs={"sidebar_page": "Workout Plan"},
            )
            st.button(
                "Quick Warm-up",
                key="dash_to_warmup",
                width="stretch",
                on_click=set_screen,
                args=("warmup",),
                kwargs={"sidebar_page": "Warm-up"},
            )
            st.button(
                "Ask AI Coach",
                key="dash_to_coach",
                width="stretch",
                on_click=set_screen,
                args=("coach",),
                kwargs={"sidebar_page": "AI Coach"},
            )

    with right_col:
        days_sub = (
            f"{analytics['days_partial']} in progress"
            if analytics.get("days_partial", 0) > 0
            else f"{analytics['days_remaining']} remaining"
        )
        ex_sub = f"{analytics.get('total_exercises_completed', 0)}/{analytics.get('total_exercises_planned', 0)} exercises"
        streak_val = (
            f"{analytics['current_streak']}<small>d</small>"
            if analytics["current_streak"] > 0
            else '<span class="fv-streak-empty">Start your streak</span>'
        )
        streak_sub = (
            f"Best: {analytics['longest_streak']}d"
            if analytics["longest_streak"] > 0
            else "Finish a session today"
        )
        render_html(
            f"""
            <div class="fv-stat-panel">
                <div class="fv-eyebrow">PERFORMANCE SNAPSHOT</div>
                <div class="fv-kpi-grid fv-kpi-grid-3">
                    <div class="fv-kpi-card">
                        <span>DAYS DONE</span>
                        <strong>{analytics['days_completed']}<small>/{analytics['total_days']}</small></strong>
                        <small class="fv-kpi-sub">{escape(days_sub)}</small>
                    </div>
                    <div class="fv-kpi-card">
                        <span>SETS LOGGED</span>
                        <strong>{analytics['total_sets_completed']}</strong>
                        <small class="fv-kpi-sub">{escape(ex_sub)}</small>
                    </div>
                    <div class="fv-kpi-card">
                        <span>STREAK</span>
                        <strong>{streak_val}</strong>
                        <small class="fv-kpi-sub">{escape(streak_sub)}</small>
                    </div>
                </div>
            </div>
            """
        )

        weekly = analytics.get("weekly_breakdown") or []
        if weekly:
            df = pd.DataFrame(
                [
                    {
                        "Week": f"W{w['week_number']}",
                        "Completed": w["days_completed"],
                        "Planned": w["days_total"],
                    }
                    for w in weekly
                ]
            )
            chart = (
                alt.Chart(df)
                .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5, color="#FFC928")
                .encode(
                    x=alt.X("Week:N", axis=alt.Axis(labelColor="#B5BDC6", labelAngle=0, title=None)),
                    y=alt.Y(
                        "Completed:Q",
                        scale=alt.Scale(domain=[0, 7]),
                        axis=alt.Axis(labelColor="#B5BDC6", gridColor="#1E232B", title="Days"),
                    ),
                    tooltip=["Week", "Completed", "Planned"],
                )
                .properties(height=155, background="transparent")
                .configure_view(strokeWidth=0)
            )
            render_html('<div class="fv-eyebrow" style="margin-top:12px;">4-WEEK CONSISTENCY</div>')
            st.altair_chart(chart, width="stretch")

        earned_badges = sum(1 for b in analytics["badges"] if b["earned"])
        total_badges = len(analytics["badges"])
        cur_day = int(analytics.get("current_day_number") or 1)
        milestones_pts = [1, 7, 14, 21, 28]
        nodes_html = "".join(
            f'<div class="fv-milestone-node {"done" if cur_day >= m else ""}"><span></span><small>Day {m}</small></div>'
            for m in milestones_pts
        )
        render_html(
            f"""
            <div class="fv-motivation-feature">
                <div class="fv-motivation-top">
                    <span class="fv-eyebrow">◎ MILESTONES &amp; CONSISTENCY</span>
                    <small>{earned_badges}/{total_badges} badges · {analytics['days_completed']}/{analytics['total_days']} days</small>
                </div>
                <div class="fv-milestone-track">
                    {nodes_html}
                </div>
            </div>
            """
        )
