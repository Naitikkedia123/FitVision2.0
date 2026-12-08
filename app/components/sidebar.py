"""Unified single-flex sidebar component preventing profile/sign-out overlap at any viewport height."""

from __future__ import annotations

from contextvars import ContextVar
from html import escape

import streamlit as st

from app.utils.assets import asset_data_uri
from app.utils.session import (
    get_display_name,
    render_html,
    set_screen,
    sign_out_user,
)

_SIDEBAR_MOUNTED_BY_ROUTER: ContextVar[bool] = ContextVar("fv_sidebar_mounted", default=False)


def mark_sidebar_mounted(active: bool) -> Any:
    """Mark sidebar as already mounted by outer router for this script run."""
    return _SIDEBAR_MOUNTED_BY_ROUTER.set(active)


def reset_sidebar_mounted(token: Any) -> None:
    """Restore router sidebar mount state after current screen execution."""
    _SIDEBAR_MOUNTED_BY_ROUTER.reset(token)


NAV_ITEMS = [
    ("dashboard", "Dashboard", "⌂", "dashboard"),
    ("workout_plan", "Workout Plan", "▣", "workout_plan"),
    ("warmup", "Warm-up", "◉", "warmup"),
    ("library", "Exercise Library", "▤", "library"),
    ("progress", "Progress", "◔", "progress"),
    ("coach", "AI Coach", "✦", "coach"),
    ("settings", "Profile & Settings", "⚙", "settings"),
]


def render_product_sidebar(
    active: str,
    *,
    navigation_locked: bool = False,
) -> None:
    """Render FitVision's unified responsive sidebar flex column cleanly without route-switch remounts."""
    if _SIDEBAR_MOUNTED_BY_ROUTER.get():
        return
    logo_uri = asset_data_uri("brand/logo.webp")
    sidebar_bg_uri = asset_data_uri("onboarding/776cbe05-77eb-46fb-b260-b9fb833d6460.png", max_width=640)
    display_name = get_display_name()
    initials = "".join(part[0] for part in display_name.split()[:2]).upper() or "FV"

    render_html(
        f"""
        <div class="fv-has-sidebar" aria-hidden="true"></div>
        <div class="fv-mobile-brand">
            <img src="{logo_uri}" alt="FitVision" class="fv-mobile-logo" />
            <span class="fv-mobile-brand-name">FITVISION</span>
            <span class="fv-mobile-brand-sub">AI GYM</span>
        </div>
        """
    )

    with st.container(key="fv-sidebar-rail"):
        if sidebar_bg_uri:
            render_html(f'<img src="{sidebar_bg_uri}" alt="" class="fv-sidebar-bg-art" />')
        render_html(
            f"""
            <div class="fv-sidebar-brand">
                <img src="{logo_uri}" alt="FitVision" class="fv-sidebar-logo" />
                <div class="fv-sidebar-brand-text">
                    <strong>FITVISION</strong>
                    <span>AI PERSONAL TRAINER</span>
                </div>
            </div>
            """
        )

        if navigation_locked:
            render_html(
                """
                <div class="fv-sidebar-locked-note">
                    Live session active · Use the End control above to return.
                </div>
                """
            )
        else:
            for action_key, label, icon, target_screen in NAV_ITEMS:
                is_active = active == label
                st.button(
                    f"{icon}  {label}",
                    key=f"sidebar_{action_key}",
                    type="primary" if is_active else "secondary",
                    width="stretch",
                    on_click=set_screen,
                    args=(target_screen,),
                    kwargs={"sidebar_page": label},
                )

        # Flexible spacer pushes identity card + sign-out to bottom without fixed-position overlap
        render_html('<div class="fv-sidebar-flex-spacer" aria-hidden="true"></div>')

        render_html(
            f"""
            <div class="fv-sidebar-user-chip">
                <span class="fv-sidebar-user-avatar">{escape(initials)}</span>
                <div class="fv-sidebar-user-meta">
                    <strong>{escape(display_name)}</strong>
                    <span>FitVision Member</span>
                </div>
            </div>
            """
        )

        if not navigation_locked:
            st.button(
                "⎋  Sign Out",
                key="sidebar_sign_out_btn",
                type="secondary",
                width="stretch",
                on_click=sign_out_user,
            )
