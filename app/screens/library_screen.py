"""Exercise Library screen isolated inside @st.fragment with 3/2/1 responsive grid and proportional cards."""

from __future__ import annotations

from html import escape

import streamlit as st

from app.components.sidebar import render_product_sidebar
from app.utils.assets import exercise_image_html, get_exercise_catalog_item
from app.utils.session import (
    load_profile_and_limitations,
    render_html,
    set_screen,
)
from data.exercise_catalog import EXERCISES
from services.analytics_service import is_safe_for_limitations


def _open_exercise_in_warmup(ex_id: str, ex_name: str) -> None:
    """Callback switching to Warm-up pre-selected with the chosen exercise."""
    st.session_state["warmup_selected_exercise_id"] = ex_id
    st.session_state["warmup_exercise_name"] = ex_name
    set_screen("warmup", sidebar_page="Warm-up")


@st.fragment
def _render_library_catalog_fragment(limitations: list[str]) -> None:
    """Client-local filter & search over all 18 catalog exercises without rerunning sidebar/DB."""
    f_c1, f_c2, f_c3 = st.columns([1.4, 1.0, 1.0], gap="small")
    with f_c1:
        search = st.text_input(
            "Search exercise or muscle",
            placeholder="Search name, muscle, or equipment...",
            key="library_search",
        ).strip().lower()
    with f_c2:
        cat_filter = st.selectbox(
            "Category",
            options=["All", "Cardio", "Lower Body", "Upper Body", "Core"],
            key="library_cat",
        )
    with f_c3:
        meas_filter = st.selectbox(
            "Measurement",
            options=["All", "Rep-based", "Time-based"],
            key="library_meas",
        )

    cat_map = {
        "All": None,
        "Cardio": "cardio",
        "Lower Body": "lower_body",
        "Upper Body": "upper_body",
        "Core": "core",
    }
    meas_map = {"All": None, "Rep-based": "reps", "Time-based": "time"}

    only_safe = False
    if limitations:
        only_safe = st.checkbox(
            f"Only show exercises safe for my limitations ({', '.join(limitations)})",
            value=False,
            key="library_only_safe",
        )

    items = []
    for raw in EXERCISES:
        item = get_exercise_catalog_item(raw["id"])
        if cat_map[cat_filter] and item["category"] != cat_map[cat_filter]:
            continue
        if meas_map[meas_filter] and item["measurement_type"] != meas_map[meas_filter]:
            continue
        if only_safe and not is_safe_for_limitations(item, limitations):
            continue
        if search:
            blob = f"{item['name']} {item['muscles']} {item['equipment']} {item['category']}".lower()
            if search not in blob:
                continue
        items.append(item)

    if not items:
        st.info("No exercises match your current search filters.")
        return

    st.caption(f"Showing {len(items)} of {len(EXERCISES)} AI Gym exercises.")

    with st.container(key="library-grid"):
        for item in items:
            safe_flag = is_safe_for_limitations(item, limitations)
            safety_badge = (
                '<span class="fv-lib-badge safe">Compatible</span>'
                if safe_flag
                else '<span class="fv-lib-badge caution">Caution</span>'
            )
            diff_str = f"Lvl {item['difficulty']}/5"
            meas_str = "Timed" if item["measurement_type"] == "time" else "Reps"
            cues_html = "".join(f"<li>{escape(c)}</li>" for c in item["cues"][:2])
            media_html = exercise_image_html(item["image_uri"], item["name"], cls="fv-ex-card-img")

            with st.container(key=f"library-tile-{item['id']}"):
                render_html(
                    f"""
                    <div class="fv-library-card">
                        <div class="fv-ex-media-box">
                            {media_html}
                        </div>
                        <div class="fv-library-body">
                            <div class="fv-library-badges">
                                <span>{escape(item['category'].replace('_', ' ').upper())}</span>
                                <span>{escape(meas_str)}</span>
                                <span>{escape(diff_str)}</span>
                                {safety_badge}
                            </div>
                            <h3>{escape(item['name'])}</h3>
                            <div class="fv-library-meta"><strong>Target:</strong> {escape(item['muscles'])}</div>
                            <div class="fv-library-meta"><strong>Equipment:</strong> {escape(item['equipment'])}</div>
                            <div class="fv-library-camera"><strong>Camera Setup:</strong> {escape(item['camera_tip'])}</div>
                            <ul class="fv-library-cues">{cues_html}</ul>
                        </div>
                    </div>
                    """
                )
                st.button(
                    f"Try in Warm-up →",
                    key=f"lib_try_{item['id']}",
                    width="stretch",
                    on_click=_open_exercise_in_warmup,
                    args=(item["id"], item["name"]),
                )


def render_exercise_library() -> None:
    render_product_sidebar("Exercise Library")

    user_id = st.session_state.get("user_id")
    limitations: list[str] = []
    if user_id:
        with st.spinner("Checking your movement preferences..."):
            _, limitations = load_profile_and_limitations(user_id)

    render_html(
        """
        <div class="fv-eyebrow">FITVISION / EXERCISE CATALOG</div>
        <h1 class="fv-page-heading">18 AI-Tracked Exercises</h1>
        <p class="fv-muted">
            Explore target muscles, camera setup, movement cues, and joint compatibility filters.
        </p>
        """
    )

    _render_library_catalog_fragment(limitations)
