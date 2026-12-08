"""Warm-up studio screen isolated in @st.fragment with proportional 3/2/1 responsive grid and image fallback."""

from __future__ import annotations

from html import escape

import streamlit as st

from ai_gym.services.config.workout_config import METRICS_FIELDS
from ai_gym.services.execution.workout_controller import WorkoutCommand
from app.components.sidebar import render_product_sidebar
from app.utils.assets import exercise_image_html, get_exercise_catalog_item
from app.utils.session import (
    clear_active_workout_state,
    navigate_screen,
    render_html,
    set_screen,
)
from data.exercise_catalog import EXERCISES
from shared.exercise_mapping import get_trainer_exercise_type


def _select_warmup_exercise(ex_id: str, ex_name: str) -> None:
    """Callback updating selected warm-up exercise within the warm-up fragment (no full rerun)."""
    st.session_state["warmup_selected_exercise_id"] = ex_id
    st.session_state["warmup_exercise_name"] = ex_name


@st.fragment
def _render_warmup_studio_fragment() -> None:
    """Interactive filter, proportional 3-col selection grid, details panel, and trial launch form."""
    exercise_by_id = {ex["id"]: ex for ex in EXERCISES}
    exercise_ids = list(exercise_by_id.keys())
    if not exercise_ids:
        st.error("No exercises are available right now.")
        return

    s_col, p_col = st.columns([1.0, 2.0], gap="medium", vertical_alignment="center")
    with s_col:
        query = st.text_input(
            "Search exercises",
            placeholder="Filter by name (e.g. Squat, Push, Plank)",
            key="warmup_search_query",
            label_visibility="collapsed",
        ).strip().lower()
    with p_col:
        category = st.pills(
            "Category",
            options=["All", "Cardio", "Lower Body", "Upper Body", "Core"],
            default=st.session_state.get("warmup_category_filter", "All"),
            selection_mode="single",
            label_visibility="collapsed",
            key="warmup_category_filter_widget",
        )
        if category is None:
            category = "All"
        st.session_state["warmup_category_filter"] = category

    category_map = {
        "All": None,
        "Cardio": "cardio",
        "Lower Body": "lower_body",
        "Upper Body": "upper_body",
        "Core": "core",
    }
    cat_key = category_map[category]

    filtered_ids = [
        ex_id
        for ex_id in exercise_ids
        if (cat_key is None or exercise_by_id[ex_id].get("category") == cat_key)
        and (
            not query
            or query in exercise_by_id[ex_id]["name"].lower()
            or query in exercise_by_id[ex_id].get("category", "").lower()
        )
    ]
    if not filtered_ids:
        st.info("No exercises matched that filter—showing all 18 warm-up options.")
        filtered_ids = exercise_ids

    selected_id = st.session_state.get("warmup_selected_exercise_id")
    if selected_id not in filtered_ids:
        selected_id = filtered_ids[0]
    st.session_state["warmup_selected_exercise_id"] = selected_id
    selected_meta = get_exercise_catalog_item(selected_id)

    with st.container(key="warmup-grid"):
        for ex_id in filtered_ids:
            meta = get_exercise_catalog_item(ex_id)
            is_sel = ex_id == selected_id
            sel_cls = " selected" if is_sel else ""
            cat_label = meta["category"].replace("_", " ").upper()
            meas_label = "Timed" if meta["measurement_type"] == "time" else "Reps"
            media_html = exercise_image_html(meta["image_uri"], meta["name"], cls="fv-ex-card-img")

            with st.container(key=f"warmup-tile-{ex_id}"):
                render_html(
                    f"""
                    <div class="fv-warmup-tile{sel_cls}">
                        <div class="fv-ex-media-box">
                            {media_html}
                        </div>
                        <div class="fv-warmup-tile-footer">
                            <span class="fv-warmup-tile-cat">{escape(cat_label)} · {escape(meas_label)}</span>
                            <strong class="fv-warmup-tile-name">{escape(meta['name'])}</strong>
                        </div>
                    </div>
                    """
                )
                st.button(
                    "Selected ✓" if is_sel else "Select Warm-up",
                    width="stretch",
                    type="primary" if is_sel else "secondary",
                    key=f"warmup_pick_{ex_id}",
                    on_click=_select_warmup_exercise,
                    args=(ex_id, meta["name"]),
                )

    trainer_type = get_trainer_exercise_type(selected_id)
    ex_metrics = METRICS_FIELDS.get(trainer_type, {})
    is_time_based = "duration_seconds" in ex_metrics
    cues_html = "".join(f"<li>{escape(c)}</li>" for c in selected_meta["cues"])
    sel_img_html = exercise_image_html(
        selected_meta["image_uri"], selected_meta["name"], cls="fv-warmup-selected-img"
    )

    render_html(
        f"""
        <div class="fv-warmup-selected-panel">
            <div class="fv-warmup-selected-media">{sel_img_html}</div>
            <div class="fv-warmup-selected-body">
                <div class="fv-eyebrow">SELECTED WARM-UP · {escape(selected_meta['category'].replace('_', ' ').upper())}</div>
                <h3>{escape(selected_meta['name'])}</h3>
                <p class="fv-muted" style="margin:0;">
                    <strong>Muscles:</strong> {escape(selected_meta['muscles'])} ·
                    <strong>Camera:</strong> {escape(selected_meta['camera_tip'])}
                </p>
                <ul>{cues_html}</ul>
            </div>
        </div>
        """
    )

    with st.form("warmup_launch_form", border=True):
        cfg_c1, cfg_c2, cfg_c3 = st.columns([1.0, 1.0, 1.1], gap="medium", vertical_alignment="bottom")
        with cfg_c1:
            if is_time_based:
                target_duration = st.number_input(
                    "Seconds per set",
                    min_value=5,
                    max_value=600,
                    value=30,
                    step=5,
                    key="warmup_target_duration",
                )
                target_reps = None
            else:
                target_reps = st.number_input(
                    "Repetitions per set",
                    min_value=1,
                    max_value=100,
                    value=10,
                    step=1,
                    key="warmup_target_reps_input",
                )
                target_duration = None
        with cfg_c2:
            target_sets = st.number_input(
                "Number of sets",
                min_value=1,
                max_value=10,
                value=1,
                step=1,
                key="warmup_target_sets_input",
            )
        with cfg_c3:
            launched = st.form_submit_button(
                f"START {selected_meta['name'].upper()} WARM-UP →",
                type="primary",
                width="stretch",
            )

    if launched:
        with st.spinner(f"Initializing {selected_meta['name']} camera session..."):
            clear_active_workout_state()
            command = WorkoutCommand(
                exercise_id=selected_id,
                sets=int(target_sets),
                target_reps=int(target_reps) if target_reps else None,
                target_duration_seconds=int(target_duration) if target_duration else None,
                workout_exercise_id=None,
                workout_day_id=None,
            )
            st.session_state["warmup_mode"] = True
            st.session_state["warmup_exercise"] = dict(selected_meta)
            st.session_state["warmup_target_sets"] = int(target_sets)
            st.session_state["warmup_target_reps"] = int(target_reps) if target_reps else None
            st.session_state["warmup_target_duration_seconds"] = (
                int(target_duration) if target_duration else None
            )
            st.session_state["active_workout_command"] = command
            st.session_state["active_workout_exercise"] = {
                **selected_meta,
                "exercise_id": selected_id,
                "sets": int(target_sets),
                "target_reps": int(target_reps) if target_reps else None,
                "target_duration_seconds": int(target_duration) if target_duration else None,
            }
            st.session_state["workout_started"] = True
        navigate_screen("trainer")


def render_warmup() -> None:
    render_html('<div class="fv-screen-marker fv-warmup-screen"></div>')
    render_product_sidebar("Warm-up", navigation_locked=False)

    render_html(
        """
        <div class="fv-warmup-hero">
            <div>
                <div class="fv-eyebrow">FITVISION / WARM-UP STUDIO</div>
                <h1>Prepare. Move. Perform.</h1>
                <p class="fv-muted">
                    Practice any of our 18 live AI Gym detectors before your main session—trial workouts never overwrite your plan.
                </p>
            </div>
            <div class="fv-warmup-tip">
                <div class="fv-warmup-tip-icon">🔥</div>
                <div>
                    <strong>Why warm up?</strong>
                    <span>Raise muscle temperature, prepare joints, and confirm camera framing cleanly.</span>
                </div>
            </div>
        </div>
        """
    )

    _render_warmup_studio_fragment()

    st.write("")
    st.button(
        "← Back to Dashboard",
        key="warmup_back_btn",
        width="content",
        on_click=set_screen,
        args=("dashboard",),
        kwargs={"sidebar_page": "Dashboard"},
    )
