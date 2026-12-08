"""Per-flow server-side PKCE verifier storage for multi-session Streamlit OAuth."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any

try:
    from supabase_auth import SyncSupportedStorage
except ImportError:  # pragma: no cover - fallback when SDK unavailable
    class SyncSupportedStorage:  # type: ignore[no-redef]
        def get_item(self, key: str) -> str | None: ...
        def set_item(self, key: str, value: str) -> None: ...
        def remove_item(self, key: str) -> None: ...


class MemoryPKCEStorage(SyncSupportedStorage):
    """Thread-safe ephemeral storage used for isolated OAuth URL generation/exchange."""

    def __init__(self, initial: dict[str, str] | None = None) -> None:
        self._items: dict[str, str] = dict(initial or {})
        self._lock = threading.Lock()
        self.last_written_verifier: str | None = None

    def get_item(self, key: str) -> str | None:
        with self._lock:
            return self._items.get(key)

    def set_item(self, key: str, value: str) -> None:
        with self._lock:
            self._items[key] = value
            if key.endswith("-code-verifier") and value:
                self.last_written_verifier = value

    def remove_item(self, key: str) -> None:
        with self._lock:
            self._items.pop(key, None)


class PKCEFlowStore:
    """
    Server-side single-use store mapping opaque OAuth flow IDs to PKCE verifiers.

    Supports callback completion across brand-new Streamlit websocket sessions
    while preventing concurrent flows from overwriting one another and never
    exposing verifiers in URLs, query parameters, or logs.
    """

    DEFAULT_TTL_SECONDS = 600

    def __init__(
        self,
        store_dir: Path | None = None,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
    ) -> None:
        self._dir = Path(store_dir or (Path(tempfile.gettempdir()) / "fitvision_oauth_pkce"))
        self._ttl_seconds = max(30, int(ttl_seconds))
        self._lock = threading.Lock()
        self._memory: dict[str, dict[str, Any]] = {}

    def _ensure_dir(self) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self._dir, 0o700)
        except OSError:
            pass

    @staticmethod
    def _digest(flow_id: str) -> str:
        return hashlib.sha256(flow_id.encode("utf-8")).hexdigest()

    def _entry_path(self, flow_id: str) -> Path:
        return self._dir / f"{self._digest(flow_id)}.json"

    def _prune_expired_locked(self, now: float) -> None:
        expired_keys = [
            key
            for key, rec in self._memory.items()
            if float(rec.get("expires_at", 0.0)) <= now
        ]
        for key in expired_keys:
            self._memory.pop(key, None)

        if not self._dir.exists():
            return
        for item in self._dir.glob("*.json"):
            try:
                data = json.loads(item.read_text(encoding="utf-8"))
                if float(data.get("expires_at", 0.0)) <= now:
                    item.unlink(missing_ok=True)
            except Exception:
                # Corrupt/unreadable temporary record should be cleaned up cleanly.
                try:
                    item.unlink(missing_ok=True)
                except OSError:
                    pass

    def save_verifier(
        self,
        flow_id: str,
        code_verifier: str,
        *,
        now: float | None = None,
    ) -> None:
        """Persist a short-lived single-use PKCE verifier keyed by opaque flow_id."""
        cleaned_flow = (flow_id or "").strip()
        cleaned_verifier = (code_verifier or "").strip()
        if not cleaned_flow or not cleaned_verifier:
            raise ValueError("Both flow_id and code_verifier must be non-empty.")

        ts = time.time() if now is None else float(now)
        record = {
            "code_verifier": cleaned_verifier,
            "created_at": ts,
            "expires_at": ts + self._ttl_seconds,
        }
        digest = self._digest(cleaned_flow)
        path = self._entry_path(cleaned_flow)

        with self._lock:
            self._prune_expired_locked(ts)
            self._memory[digest] = record
            self._ensure_dir()
            path.write_text(json.dumps(record), encoding="utf-8")
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass

    def consume_verifier(
        self,
        flow_id: str,
        *,
        now: float | None = None,
    ) -> str:
        """
        Atomically retrieve and delete a stored PKCE verifier for flow_id.

        Deletion happens before returning so both successful and failed OAuth
        exchanges permanently invalidate the flow against replay.
        """
        cleaned_flow = (flow_id or "").strip()
        if not cleaned_flow:
            raise RuntimeError(
                "Missing OAuth flow identifier. Please restart Google sign-in."
            )

        ts = time.time() if now is None else float(now)
        digest = self._digest(cleaned_flow)
        path = self._entry_path(cleaned_flow)

        with self._lock:
            record = self._memory.pop(digest, None)
            if path.exists():
                try:
                    file_record = json.loads(path.read_text(encoding="utf-8"))
                    if record is None:
                        record = file_record
                finally:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass

        if not record:
            raise RuntimeError(
                "Google sign-in session was not found or was already used. Please try again."
            )

        expires_at = float(record.get("expires_at", 0.0))
        if expires_at <= ts:
            raise RuntimeError(
                "Google sign-in link has expired. Please click Continue with Google again."
            )

        verifier = str(record.get("code_verifier") or "").strip()
        if not verifier:
            raise RuntimeError(
                "Google sign-in verification state is incomplete. Please try again."
            )
        return verifier

    def purge_verifier(self, flow_id: str) -> None:
        """Explicitly remove a flow verifier if flow setup fails."""
        cleaned_flow = (flow_id or "").strip()
        if not cleaned_flow:
            return
        digest = self._digest(cleaned_flow)
        path = self._entry_path(cleaned_flow)
        with self._lock:
            self._memory.pop(digest, None)
            if path.exists():
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass


_DEFAULT_PKCE_STORE = PKCEFlowStore()


def get_default_pkce_store() -> PKCEFlowStore:
    """Return process-wide thread-safe server PKCE flow store."""
    return _DEFAULT_PKCE_STORE
