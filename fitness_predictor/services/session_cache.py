"""
Per-session caching and cache-invalidation helpers for FitVision 2.0.

Authenticated user data is NEVER stored in a global cache. Cache entries live
only inside the active Streamlit session (`st.session_state`), keyed cleanly
by namespace and user ID, with explicit TTL and invalidation on mutations.
Outside a Streamlit session (unit tests, CLI scripts, background workers),
calls bypass the cache so concurrent sessions stay isolated.
"""

from __future__ import annotations

import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")

_CACHE_ROOT_KEY = "_fitvision_session_cache"


def _get_session_store() -> dict[str, dict[str, tuple[float | None, Any]]] | None:
    """Return the per-session cache dict when executing inside Streamlit."""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        import streamlit as st
    except Exception:
        return None

    try:
        if get_script_run_ctx(suppress_warning=True) is None:
            return None
        store = st.session_state.get(_CACHE_ROOT_KEY)
        if not isinstance(store, dict):
            store = {}
            st.session_state[_CACHE_ROOT_KEY] = store
        return store
    except Exception:
        return None


def get_cached_value(
    namespace: str,
    key: str,
    loader: Callable[[], T],
    *,
    ttl_seconds: float | None = 120.0,
    force_refresh: bool = False,
) -> T:
    """
    Read a value from the current Streamlit session cache or load and store it.

    Outside Streamlit (no ScriptRunContext), `loader()` runs directly every time
    so concurrent multi-user requests in tests or scripts never share mutable state.
    """
    store = _get_session_store()
    if store is None:
        return loader()

    bucket = store.setdefault(namespace, {})
    now = time.monotonic()

    if not force_refresh and key in bucket:
        expires_at, cached_value = bucket[key]
        if expires_at is None or expires_at > now:
            return cached_value

    value = loader()
    expires_at = (now + ttl_seconds) if ttl_seconds is not None else None
    bucket[key] = (expires_at, value)
    return value


def set_cached_value(
    namespace: str,
    key: str,
    value: Any,
    *,
    ttl_seconds: float | None = 120.0,
) -> None:
    """Store a value inside the active Streamlit session cache."""
    store = _get_session_store()
    if store is None:
        return

    bucket = store.setdefault(namespace, {})
    expires_at = (
        (time.monotonic() + ttl_seconds) if ttl_seconds is not None else None
    )
    bucket[key] = (expires_at, value)


def invalidate_namespace(namespace: str) -> None:
    """Clear all keys in one session cache namespace."""
    store = _get_session_store()
    if store is None:
        return
    store.pop(namespace, None)


def invalidate_key(namespace: str, key: str) -> None:
    """Clear one specific key in a session cache namespace."""
    store = _get_session_store()
    if store is None:
        return
    bucket = store.get(namespace)
    if isinstance(bucket, dict):
        bucket.pop(key, None)


def invalidate_plan_cache(user_id: str | None = None) -> None:
    """Invalidate active plan, analytics, and plan-derived caches."""
    for namespace in (
        "user_plan",
        "user_has_plan",
        "user_analytics",
        "user_workout_history",
    ):
        if user_id:
            invalidate_key(namespace, user_id)
        else:
            invalidate_namespace(namespace)
    try:
        import streamlit as st
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        if get_script_run_ctx() is not None:
            st.session_state["_dashboard_plan_cache_ts"] = 0.0
            if not st.session_state.get("workout_started"):
                st.session_state.pop("dashboard_plan_cache", None)
    except Exception:
        pass


def invalidate_profile_cache(user_id: str | None = None) -> None:
    """Invalidate profile, limitations, eligibility, and plan caches for a user."""
    for namespace in ("user_profile", "user_limitations", "eligible_exercises"):
        if user_id:
            invalidate_key(namespace, user_id)
        else:
            invalidate_namespace(namespace)
    invalidate_namespace("excluded_exercise_ids")
    invalidate_plan_cache(user_id)


def clear_all_session_caches() -> None:
    """Wipe all FitVision caches held in the current Streamlit session."""
    store = _get_session_store()
    if store is not None:
        store.clear()
