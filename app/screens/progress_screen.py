"""Progress & Analytics dashboard screen with interactive @st.fragment filtering."""

from __future__ import annotations

from html import escape
from typing import Any

import altair as alt
import pandas as pd
import streamlit as st

from app.components.sidebar import render_product_sidebar
from app.utils.session import load_active_plan, render_html, set_screen
from services.analytics_service import compute_plan_analytics


@st.fragment
def _render_progress_explorer_fragment(analytics: dict[str, Any]) -> None:
    """Interactive week & category filter for progress charts and movement table."""
    weekly = analytics.get("weekly_breakdown") or []
    ex_rows = analytics.get("exercise_breakdown") or []

    f_col1, f_col2 = st.columns([1.1, 1.0], gap="medium")
    with f_col1:
        week_scope = st.segmented_control(
            "Week scope",
            options=["All Weeks", "Week 1", "Week 2", "Week 3", "Week 4"],
            default="All Weeks",
            key="progress_week_filter",
            label_visibility="collapsed",
        )
    with f_col2:
        categories = sorted({r["category"] for r in ex_rows}) if ex_rows else []
        chosen_cat = st.selectbox(
            "Filter exercises by category",
            options=["All Categories", *categories],
            key="progress_cat_filter",
            label_visibility="collapsed",
        )

    filtered_weekly = (
        [w for w in weekly if f"Week {w['week_number']}" == week_scope]
        if week_scope and week_scope != "All Weeks"
        else weekly
    )

    ch_left, ch_right = st.columns(2, gap="large")
    with ch_left:
        render_html('<div class="fv-eyebrow">WEEKLY DAYS COMPLETED</div>')
        if filtered_weekly:
            w_df = pd.DataFrame(
                [
                    {"Week": f"Week {w['week_number']}", "Completed Days": w["days_completed"]}
                    for w in filtered_weekly
                ]
            )
            chart1 = (
                alt.Chart(w_df)
                .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, color="#FFC928")
                .encode(
                    x=alt.X("Week:N", axis=alt.Axis(labelColor="#B5BDC6", labelAngle=0, title=None)),
                    y=alt.Y(
                        "Completed Days:Q",
                        scale=alt.Scale(domain=[0, 7]),
                        axis=alt.Axis(labelColor="#B5BDC6", gridColor="#1E232B"),
                    ),
                    tooltip=["Week", "Completed Days"],
                )
                .properties(height=220, background="transparent")
                .configure_view(strokeWidth=0)
            )
            st.altair_chart(chart1, width="stretch")
        else:
            st.info("No weekly data available yet.")

    with ch_right:
        render_html('<div class="fv-eyebrow">WEEKLY SETS LOGGED</div>')
        if filtered_weekly:
            s_df = pd.DataFrame(
                [
                    {
                        "Week": f"Week {w['week_number']}",
                        "Sets Completed": w["sets_completed"],
                        "Sets Planned": w["sets_planned"],
                    }
                    for w in filtered_weekly
                ]
            )
            chart2 = (
                alt.Chart(s_df)
                .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6, color="#38E27B")
                .encode(
                    x=alt.X("Week:N", axis=alt.Axis(labelColor="#B5BDC6", labelAngle=0, title=None)),
                    y=alt.Y(
                        "Sets Completed:Q",
                        axis=alt.Axis(labelColor="#B5BDC6", gridColor="#1E232B"),
                    ),
                    tooltip=["Week", "Sets Completed", "Sets Planned"],
                )
                .properties(height=220, background="transparent")
                .configure_view(strokeWidth=0)
            )
            st.altair_chart(chart2, width="stretch")

    st.divider()
    render_html('<div class="fv-eyebrow">EXERCISE BREAKDOWN</div><h2 class="fv-section-heading">Volume by Movement</h2>')

    filtered_rows = [
        r for r in ex_rows
        if chosen_cat == "All Categories" or r["category"] == chosen_cat
    ]
    if not filtered_rows:
        st.info("No exercise logs match that filter yet.")
        return

    table_df = pd.DataFrame(
        [
            {
                "Exercise": row["name"],
                "Category": row["category"],
                "Sessions": f"{row['completed_sessions']}/{row['scheduled_sessions']}",
                "Sets": f"{row['completed_sets']}/{row['target_sets']}",
                "Logged Volume": (
                    f"{row['completed_seconds']}s"
                    if row["measurement_type"] == "time"
                    else f"{row['completed_reps']} reps"
                ),
            }
            for row in filtered_rows
        ]
    )
    st.dataframe(table_df, width="stretch", hide_index=True)


def render_progress() -> None:
    render_product_sidebar("Progress")

    user_id = st.session_state.get("user_id")
    if not user_id:
        st.error("Your session is unavailable.")
        return

    with st.spinner("Loading analytics and achievement milestones..."):
        plan = load_active_plan(user_id)
        analytics = compute_plan_analytics(plan)

    render_html(
        """
        <div class="fv-eyebrow">FITVISION / ANALYTICS</div>
        <h1 class="fv-page-heading">Your Training Progress</h1>
        <p class="fv-muted">
            Metrics aggregated directly from your persisted 28-day workout schedule and completed exercise sets.
        </p>
        """
    )

    days_sub = (
        f"{analytics['completion_pct']:.0f}% done · {analytics['days_partial']} partial"
        if analytics.get("days_partial", 0) > 0
        else f"{analytics['completion_pct']:.0f}% completion"
    )
    streak_val = (
        f"{analytics['current_streak']} days"
        if analytics["current_streak"] > 0
        else "Start your streak"
    )
    streak_sub = (
        f"Longest: {analytics['longest_streak']}d"
        if analytics["longest_streak"] > 0
        else "Complete a workout day"
    )
    ex_sub = (
        f"{analytics.get('total_exercises_completed', 0)}/{analytics.get('total_exercises_planned', 0)} exercises"
    )
    metrics = [
        ("DAYS COMPLETED", f"{analytics['days_completed']} / {analytics['total_days']}", days_sub),
        ("ACTIVE STREAK", streak_val, streak_sub),
        ("SETS LOGGED", f"{analytics['total_sets_completed']} / {analytics['total_sets_planned']}", ex_sub),
        ("ACTIVE VOLUME", f"{analytics['total_reps_completed']} reps", f"~{analytics['total_active_minutes']} active min"),
    ]
    kpi_cards_html = "".join(
        f"""
        <div class="fv-kpi-card">
            <span>{escape(label)}</span>
            <strong>{escape(val)}</strong>
            <small class="fv-kpi-sub">{escape(sub)}</small>
        </div>
        """
        for label, val, sub in metrics
    )
    render_html(f'<div class="fv-kpi-grid fv-kpi-grid-4">{kpi_cards_html}</div>')

    st.write("")
    _render_progress_explorer_fragment(analytics)

    st.divider()
    render_html('<div class="fv-eyebrow">ACHIEVEMENT BADGES</div><h2 class="fv-section-heading">Milestones</h2>')
    badges = analytics.get("badges") or []
    badge_cards = []
    for badge in badges:
        earned = bool(badge["earned"])
        cls = "earned" if earned else "locked"
        icon = "★" if earned else "○"
        badge_cards.append(
            f"""
            <div class="fv-badge-card {cls}">
                <div class="fv-badge-top">
                    <span class="fv-badge-icon">{icon}</span>
                    <span class="fv-badge-status">{escape(badge['progress_text'])}</span>
                </div>
                <strong>{escape(badge['title'])}</strong>
                <p>{escape(badge['description'])}</p>
            </div>
            """
        )
    render_html(f'<div class="fv-badge-grid">{"".join(badge_cards)}</div>')

    if not analytics.get("exercise_breakdown"):
        st.button(
            "Open Workout Plan →",
            key="prog_to_plan",
            on_click=set_screen,
            args=("workout_plan",),
            kwargs={"sidebar_page": "Workout Plan"},
        )
