import secrets
import threading
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from database.client import (
    clear_authenticated_session,
    create_supabase_client,
    get_supabase_client,
    set_authenticated_session,
)
from services.pkce_store import (
    MemoryPKCEStorage,
    PKCEFlowStore,
    get_default_pkce_store,
)


def append_query_params(url: str, extra: dict[str, str]) -> str:
    """Safely add/update URL query parameters while preserving existing params."""
    parsed = urlparse((url or "").strip())
    query_pairs = dict(parse_qsl(parsed.query, keep_blank_values=True))
    for k, v in extra.items():
        if v is not None and str(v) != "":
            query_pairs[str(k)] = str(v)
    return urlunparse(parsed._replace(query=urlencode(query_pairs)))


class AuthService:
    """
    Handles user authentication through Supabase Auth.

    Uses the active session's isolated Supabase client so concurrent users
    never overwrite each other's tokens, and stores per-flow PKCE verifiers
    on the server keyed only by opaque flow identifiers.
    """

    _STORAGE_SWAP_LOCK = threading.Lock()

    def __init__(self, client=None, pkce_store: PKCEFlowStore | None = None):
        self._client_override = client
        self.pkce_store = pkce_store or get_default_pkce_store()

    @property
    def supabase(self):
        if self._client_override is not None:
            return self._client_override
        return get_supabase_client()

    @supabase.setter
    def supabase(self, value) -> None:
        self._client_override = value

    def sign_up(
        self,
        email: str,
        password: str,
        full_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Create a new Supabase Auth account.

        The Supabase database trigger automatically creates the
        corresponding row in public.profiles.
        """
        email = email.strip().lower()

        if not email:
            raise ValueError("Email cannot be empty.")

        if not password:
            raise ValueError("Password cannot be empty.")

        if len(password) < 6:
            raise ValueError(
                "Password must contain at least 6 characters."
            )

        metadata = {}

        if full_name and full_name.strip():
            metadata["full_name"] = full_name.strip()

        try:
            response = self.supabase.auth.sign_up(
                {
                    "email": email,
                    "password": password,
                    "options": {
                        "data": metadata,
                    },
                }
            )
        except Exception as exc:
            raise RuntimeError(
                f"Signup failed: {exc}"
            ) from exc

        if response.user is None:
            raise RuntimeError(
                "Signup did not return a user."
            )

        if response.session is not None:
            set_authenticated_session(
                response.session.access_token,
                response.session.refresh_token,
                expires_at=getattr(response.session, "expires_at", None),
            )

        return {
            "user_id": str(response.user.id),
            "email": response.user.email,
            "full_name": (response.user.user_metadata or {}).get("full_name"),
            "session": response.session,
        }

    def resend_signup_confirmation(
        self,
        email: str,
    ) -> None:
        """Resend the Supabase signup confirmation email."""
        email = email.strip().lower()

        if not email:
            raise ValueError("Email cannot be empty.")

        try:
            self.supabase.auth.resend(
                {
                    "type": "signup",
                    "email": email,
                }
            )
        except Exception as exc:
            raise RuntimeError(
                f"Failed to resend confirmation email: {exc}"
            ) from exc

    def resend_confirmation(self, email: str) -> None:
        """Backward-compatible alias for resend_signup_confirmation."""
        self.resend_signup_confirmation(email)

    def sign_in(
        self,
        email: str,
        password: str,
    ) -> dict[str, Any]:
        """
        Sign in an existing user and attach the authenticated session
        strictly to this user's isolated Supabase client.
        """
        email = email.strip().lower()

        if not email:
            raise ValueError("Email cannot be empty.")

        if not password:
            raise ValueError("Password cannot be empty.")

        try:
            response = self.supabase.auth.sign_in_with_password(
                {
                    "email": email,
                    "password": password,
                }
            )
        except Exception as exc:
            raise RuntimeError(
                f"Login failed: {exc}"
            ) from exc

        if response.user is None:
            raise RuntimeError(
                "Login failed: no user returned."
            )

        if response.session is None:
            raise RuntimeError(
                "Login succeeded but no authenticated session was returned."
            )

        set_authenticated_session(
            response.session.access_token,
            response.session.refresh_token,
            expires_at=getattr(response.session, "expires_at", None),
        )

        return {
            "user_id": str(response.user.id),
            "email": response.user.email,
            "full_name": (response.user.user_metadata or {}).get("full_name"),
            "session": response.session,
        }

    def get_google_oauth_url(
        self,
        redirect_to: str,
    ) -> str:
        """
        Generate the Supabase Google OAuth authorization URL (PKCE flow).

        Uses an isolated per-attempt storage and opaque server-side flow ID
        so concurrent sign-ins and cross-session Streamlit callbacks recover
        the exact PKCE verifier safely without exposing it in URLs or logs.
        """
        redirect_to = (redirect_to or "").strip()
        if not redirect_to:
            raise ValueError("redirect_to URL is required for Google sign-in.")

        flow_id = secrets.token_urlsafe(24)
        scoped_redirect = append_query_params(redirect_to, {"oauth_flow": flow_id})
        flow_storage = MemoryPKCEStorage()

        # When no custom client override is supplied, allocate a fresh ephemeral
        # client per OAuth start so simultaneous logins never share auth storage.
        oauth_client = (
            self._client_override
            if self._client_override is not None
            else create_supabase_client()
        )
        auth_api = oauth_client.auth
        storage_key = getattr(auth_api, "_storage_key", "supabase.auth.token")
        verifier: str | None = None

        try:
            with self._STORAGE_SWAP_LOCK:
                has_storage_attr = hasattr(auth_api, "_storage")
                prev_storage = getattr(auth_api, "_storage", None)
                if has_storage_attr:
                    auth_api._storage = flow_storage
                try:
                    response = auth_api.sign_in_with_oauth(
                        {
                            "provider": "google",
                            "options": {
                                "redirect_to": scoped_redirect,
                                "query_params": {
                                    "access_type": "offline",
                                    "prompt": "consent",
                                },
                            },
                        }
                    )
                finally:
                    if has_storage_attr:
                        auth_api._storage = prev_storage

            verifier = (
                flow_storage.last_written_verifier
                or flow_storage.get_item(f"{storage_key}-code-verifier")
            )
            if not verifier and self._client_override is None:
                raise RuntimeError(
                    "Google OAuth PKCE verifier was not generated by Supabase client."
                )

            if verifier:
                self.pkce_store.save_verifier(flow_id, verifier)
        except Exception as exc:
            self.pkce_store.purge_verifier(flow_id)
            if isinstance(exc, RuntimeError):
                raise
            raise RuntimeError(
                f"Google OAuth initialization failed: {exc}"
            ) from exc

        url = getattr(response, "url", None)
        if not url:
            self.pkce_store.purge_verifier(flow_id)
            raise RuntimeError(
                "Google OAuth did not return an authorization URL."
            )

        return str(url)

    def complete_oauth_login(
        self,
        auth_code: str,
        flow_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Exchange the OAuth PKCE authorization code returned in query params
        for an isolated authenticated Supabase session.
        """
        auth_code = (auth_code or "").strip()
        if not auth_code:
            raise ValueError("OAuth authorization code cannot be empty.")

        cleaned_flow = (flow_id or "").strip() or None
        verifier: str | None = None

        auth_api = self.supabase.auth
        storage_key = getattr(auth_api, "_storage_key", "supabase.auth.token")

        if cleaned_flow is not None:
            # Single-use consume immediately before token exchange so both
            # success and error permanently prevent replay of this flow_id.
            verifier = self.pkce_store.consume_verifier(cleaned_flow)
        else:
            existing_storage = getattr(auth_api, "_storage", None)
            if existing_storage is not None and hasattr(existing_storage, "get_item"):
                verifier = existing_storage.get_item(f"{storage_key}-code-verifier")
            if not verifier and self._client_override is None:
                raise RuntimeError(
                    "Google sign-in session expired or is missing verification state (oauth_flow). "
                    "Please click Continue with Google again."
                )

        exchange_params: dict[str, Any] = {"auth_code": auth_code}
        if verifier:
            exchange_params["code_verifier"] = verifier

        try:
            with self._STORAGE_SWAP_LOCK:
                existing_storage = getattr(auth_api, "_storage", None)
                if verifier and existing_storage is not None and hasattr(existing_storage, "set_item"):
                    existing_storage.set_item(f"{storage_key}-code-verifier", verifier)
                try:
                    response = auth_api.exchange_code_for_session(exchange_params)
                finally:
                    if existing_storage is not None and hasattr(existing_storage, "remove_item"):
                        existing_storage.remove_item(f"{storage_key}-code-verifier")
        except Exception as exc:
            raise RuntimeError(
                f"Google sign-in failed: {exc}"
            ) from exc

        if response.user is None or response.session is None:
            raise RuntimeError(
                "Google sign-in did not return an authenticated session."
            )

        set_authenticated_session(
            response.session.access_token,
            response.session.refresh_token,
            expires_at=getattr(response.session, "expires_at", None),
        )

        metadata = response.user.user_metadata or {}
        return {
            "user_id": str(response.user.id),
            "email": response.user.email,
            "full_name": metadata.get("full_name") or metadata.get("name"),
            "session": response.session,
        }

    def send_password_reset_email(
        self,
        email: str,
        redirect_to: str | None = None,
    ) -> None:
        """Send a password reset email through Supabase Auth."""
        email = email.strip().lower()
        if not email:
            raise ValueError("Email cannot be empty.")

        options = {"redirect_to": redirect_to.strip()} if redirect_to and redirect_to.strip() else {}
        try:
            if options:
                self.supabase.auth.reset_password_for_email(email, options=options)
            else:
                self.supabase.auth.reset_password_for_email(email)
        except Exception as exc:
            raise RuntimeError(
                f"Could not send password reset email: {exc}"
            ) from exc

    def update_password(
        self,
        new_password: str,
    ) -> None:
        """Update the currently authenticated user's password."""
        if not new_password or len(new_password) < 6:
            raise ValueError(
                "New password must contain at least 6 characters."
            )

        try:
            self.supabase.auth.update_user({"password": new_password})
        except Exception as exc:
            raise RuntimeError(
                f"Failed to update password: {exc}"
            ) from exc

    def refresh_session(
        self,
        refresh_token: str | None = None,
    ) -> dict[str, Any]:
        """Refresh the active user's Supabase session."""
        try:
            if refresh_token:
                response = self.supabase.auth.refresh_session(refresh_token)
            else:
                response = self.supabase.auth.refresh_session()
        except Exception as exc:
            raise RuntimeError(
                f"Session refresh failed: {exc}"
            ) from exc

        session = getattr(response, "session", None)
        user = getattr(response, "user", None)
        if session is None or user is None:
            raise RuntimeError("Session refresh did not return a valid session.")

        set_authenticated_session(
            session.access_token,
            session.refresh_token,
            expires_at=getattr(session, "expires_at", None),
        )
        return {
            "user_id": str(user.id),
            "email": user.email,
            "session": session,
        }

    def sign_out(self) -> None:
        """
        Sign out only the current user and clear their isolated client.
        """
        clear_authenticated_session()

    def get_current_user(self) -> dict[str, Any] | None:
        """
        Return the currently authenticated user, or None when unauthenticated.
        """
        try:
            user = self.supabase.auth.get_user().user
        except Exception:
            return None

        if user is None:
            return None

        metadata = user.user_metadata or {}
        return {
            "user_id": str(user.id),
            "email": user.email,
            "full_name": metadata.get("full_name") or metadata.get("name"),
        }
