from contextvars import ContextVar
from functools import lru_cache
import os
from pathlib import Path
import time
from typing import Any

import httpx
from dotenv import load_dotenv
from supabase import Client, create_client
from supabase.lib.client_options import SyncClientOptions
from supabase_auth import SyncMemoryStorage


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_PREDICTOR_ROOT = Path(__file__).resolve().parents[1]

# Load predictor .env first if present, then root .env without overriding already-set vars.
load_dotenv(_PREDICTOR_ROOT / ".env", override=False)
load_dotenv(_PROJECT_ROOT / ".env", override=False)


# Context-local fallback client for non-Streamlit scripts, background tasks, and tests.
_CONTEXT_CLIENT: ContextVar[Client | None] = ContextVar(
    "fitvision_supabase_client",
    default=None,
)


def _get_streamlit_session_state() -> Any | None:
    """
    Return Streamlit's per-user session_state only when running inside an
    active Streamlit ScriptRunContext. Returns None in plain Python/pytest.
    """
    try:
        import streamlit as st
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        if get_script_run_ctx() is None:
            return None
        return st.session_state
    except Exception:
        return None


def _get_optional_env(name: str) -> str | None:
    value = os.getenv(name)
    if value:
        return value

    # Streamlit Community Cloud stores configuration in st.secrets.
    try:
        import streamlit as st
        from streamlit.runtime.scriptrunner import get_script_run_ctx

        if get_script_run_ctx() is not None and name in st.secrets:
            secret_value = st.secrets[name]
            if secret_value:
                return str(secret_value)
    except Exception:
        pass

    return None


def _get_required_env(name: str) -> str:
    value = _get_optional_env(name)

    if not value:
        raise RuntimeError(
            f"{name} is missing. "
            f"Add {name} to your .env file or Streamlit secrets."
        )

    return value


def _create_http_client() -> httpx.Client:
    """
    Create an HTTP/1.1 client per Supabase client instance.

    HTTP/1.1 avoids Windows WinError 10035 under HTTP/2, and creating
    dedicated httpx clients keeps cookies/headers isolated across users.
    """
    return httpx.Client(
        http2=False,
        follow_redirects=True,
        timeout=20.0,
    )


def create_supabase_client() -> Client:
    """
    Build a brand-new, unauthenticated Supabase client with isolated
    in-memory auth storage.
    """
    supabase_url = _get_required_env("SUPABASE_URL")
    supabase_key = _get_required_env("SUPABASE_PUBLISHABLE_KEY")

    options = SyncClientOptions(
        storage=SyncMemoryStorage(),
        httpx_client=_create_http_client(),
        auto_refresh_token=False,
        persist_session=False,
    )

    return create_client(
        supabase_url,
        supabase_key,
        options=options,
    )


def _store_session_tokens(session: Any) -> None:
    """Persist tokens in the active Streamlit session_state (if any)."""
    session_state = _get_streamlit_session_state()
    if session_state is None or session is None:
        return

    access_token = getattr(session, "access_token", None)
    refresh_token = getattr(session, "refresh_token", None)
    expires_at = getattr(session, "expires_at", None)

    if access_token:
        session_state["_supabase_access_token"] = access_token
    if refresh_token:
        session_state["_supabase_refresh_token"] = refresh_token
    if expires_at is not None:
        session_state["_supabase_expires_at"] = float(expires_at)


def _maybe_refresh_streamlit_session(
    client: Client,
    session_state: Any,
) -> None:
    """
    Refresh the active Streamlit user's JWT automatically when near expiry.
    If refresh fails, clear the invalid auth tokens locally so the user can
    sign in again cleanly without touching other users' sessions.
    """
    access_token = session_state.get("_supabase_access_token")
    refresh_token = session_state.get("_supabase_refresh_token")
    expires_at = session_state.get("_supabase_expires_at")

    if not access_token or not refresh_token:
        return

    if expires_at is None:
        return

    # Refresh 60 seconds before token expiry.
    if time.time() < float(expires_at) - 60:
        return

    try:
        refreshed = client.auth.refresh_session(refresh_token)
        new_session = getattr(refreshed, "session", None)
        if new_session is not None:
            client.auth.set_session(
                new_session.access_token,
                new_session.refresh_token,
            )
            _store_session_tokens(new_session)
            return
    except Exception:
        # Leave error handling to explicit callers/sign-in flow if expired.
        pass


def get_supabase_client() -> Client:
    """
    Return a session-isolated Supabase client.

    - Inside Streamlit: stored per browser session in `st.session_state`,
      so concurrent users NEVER overwrite each other's JWT or RLS identity.
    - Outside Streamlit (tests/CLI): stored in a ContextVar so single-thread
      scripts keep working and parallel worker threads stay isolated.
    """
    session_state = _get_streamlit_session_state()

    if session_state is not None:
        client = session_state.get("_supabase_client")
        if client is None:
            client = create_supabase_client()
            session_state["_supabase_client"] = client

            access_token = session_state.get("_supabase_access_token")
            refresh_token = session_state.get("_supabase_refresh_token")
            if access_token and refresh_token:
                try:
                    client.auth.set_session(access_token, refresh_token)
                except Exception:
                    pass

        _maybe_refresh_streamlit_session(client, session_state)
        return client

    client = _CONTEXT_CLIENT.get()
    if client is None:
        client = create_supabase_client()
        _CONTEXT_CLIENT.set(client)

    return client


@lru_cache(maxsize=1)
def get_supabase_admin_client() -> Client:
    """
    Server-only admin client using SUPABASE_SECRET_KEY.
    Never expose this key or client to browser-side code.
    """
    supabase_url = _get_required_env("SUPABASE_URL")
    supabase_secret_key = _get_required_env("SUPABASE_SECRET_KEY")

    options = SyncClientOptions(
        storage=SyncMemoryStorage(),
        httpx_client=_create_http_client(),
        auto_refresh_token=False,
        persist_session=False,
    )

    return create_client(
        supabase_url,
        supabase_secret_key,
        options=options,
    )


def set_authenticated_session(
    access_token: str,
    refresh_token: str,
    *,
    expires_at: float | None = None,
) -> Client:
    """
    Attach a user's authenticated session ONLY to the current user's
    isolated Supabase client.
    """
    if not access_token:
        raise ValueError("access_token cannot be empty.")

    if not refresh_token:
        raise ValueError("refresh_token cannot be empty.")

    client = get_supabase_client()
    response = client.auth.set_session(
        access_token,
        refresh_token,
    )

    session_state = _get_streamlit_session_state()
    if session_state is not None:
        session_state["_supabase_access_token"] = access_token
        session_state["_supabase_refresh_token"] = refresh_token
        if expires_at is not None:
            session_state["_supabase_expires_at"] = float(expires_at)
        elif getattr(response, "session", None) is not None:
            _store_session_tokens(response.session)

    return client


def clear_authenticated_session() -> None:
    """
    Clear the active session's Supabase client and tokens without affecting
    any other user's session.
    """
    session_state = _get_streamlit_session_state()
    if session_state is not None:
        client = session_state.get("_supabase_client")
        if client is not None:
            try:
                client.auth.sign_out()
            except Exception:
                pass
        for key in (
            "_supabase_client",
            "_supabase_access_token",
            "_supabase_refresh_token",
            "_supabase_expires_at",
        ):
            session_state.pop(key, None)
        return

    client = _CONTEXT_CLIENT.get()
    if client is not None:
        try:
            client.auth.sign_out()
        except Exception:
            pass
    _CONTEXT_CLIENT.set(None)


def reset_context_client() -> None:
    """Helper for tests to reset the ContextVar client cleanly."""
    _CONTEXT_CLIENT.set(None)
