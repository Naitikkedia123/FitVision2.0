"""
Hugging Face model downloader for FitVision 2.0.

Downloads only the requested `.joblib` model file into a local directory,
pins a tested repository revision for reproducibility, and serializes
concurrent downloads of the same file with per-file locks.
"""

from __future__ import annotations

import logging
import os
import tempfile
import threading
import uuid
from pathlib import Path

from huggingface_hub import hf_hub_download

logger = logging.getLogger(__name__)

REPO_ID = os.getenv("FITVISION_MODEL_REPO_ID", "CoderNaitik/FitVision-models")
MODEL_REPO_REVISION = os.getenv(
    "FITVISION_MODEL_REVISION",
    "03a9d738190c96c154462c7fe2382bee4aa154fe",
)
MODELS_DIR = Path(__file__).resolve().parent / "models"

_LOCKS_GUARD = threading.Lock()
_FILE_LOCKS: dict[str, threading.Lock] = {}


def _get_file_lock(key: str) -> threading.Lock:
    """Return a re-usable per-file lock so concurrent users never corrupt downloads."""
    with _LOCKS_GUARD:
        lock = _FILE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _FILE_LOCKS[key] = lock
        return lock


def _is_writable_dir(directory: Path) -> bool:
    """Check whether we can create and write files inside directory."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".write_probe_{os.getpid()}_{threading.get_ident()}_{uuid.uuid4().hex[:6]}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def resolve_models_dir(target_dir: str | Path | None = None) -> Path:
    """Resolve a persistent, writable local cache directory for ML models."""
    candidates: list[Path] = []
    if target_dir is not None:
        candidates.append(Path(target_dir))

    env_dir = os.getenv("FITVISION_MODELS_DIR", "").strip()
    if env_dir:
        candidates.append(Path(env_dir))

    candidates.append(MODELS_DIR)
    candidates.append(Path(tempfile.gettempdir()) / "fitvision_models")

    for candidate in candidates:
        resolved = candidate.resolve()
        # Allow existing read-only cache directories when the required files live there,
        # otherwise require write permission for downloads.
        if resolved.exists() or _is_writable_dir(resolved):
            return resolved

    return Path(tempfile.gettempdir()) / "fitvision_models"


def ensure_model_available(
    filename: str,
    target_dir: str | Path | None = None,
    revision: str | None = None,
) -> Path:
    """
    Ensure `filename` exists locally, downloading it from Hugging Face if missing.

    Args:
        filename: Exact file name inside the Hugging Face model repository.
        target_dir: Optional directory containing or receiving the model file.
        revision: Optional commit SHA, branch, or tag to pin the download.

    Returns:
        Path to the verified local `.joblib` model file.
    """
    if not filename or not isinstance(filename, str):
        raise ValueError("Model filename must be a non-empty string.")

    resolved_dir = resolve_models_dir(target_dir)
    destination = resolved_dir / filename

    # Fast path without lock once file already exists with non-zero bytes.
    if destination.exists() and destination.stat().st_size > 0:
        logger.debug("Model already available locally: %s", destination)
        return destination

    # If the target directory exists but isn't writable (for instance on read-only
    # container mounts), fall back to a writable temp directory before downloading.
    if not _is_writable_dir(resolved_dir):
        resolved_dir = Path(tempfile.gettempdir()) / "fitvision_models"
        resolved_dir.mkdir(parents=True, exist_ok=True)
        destination = resolved_dir / filename
        if destination.exists() and destination.stat().st_size > 0:
            return destination

    lock = _get_file_lock(str(destination))
    pinned_revision = (revision or MODEL_REPO_REVISION).strip() or None

    with lock:
        if destination.exists() and destination.stat().st_size > 0:
            logger.debug("Model became available while waiting on lock: %s", destination)
            return destination

        logger.info(
            "Downloading ML model %s from %s (revision=%s)",
            filename,
            REPO_ID,
            pinned_revision or "default",
        )
        try:
            download_kwargs: dict[str, str] = {
                "repo_id": REPO_ID,
                "filename": filename,
                "local_dir": str(resolved_dir),
            }
            if pinned_revision:
                download_kwargs["revision"] = pinned_revision

            downloaded_path = hf_hub_download(**download_kwargs)
        except Exception as exc:
            # Remove empty/partial destination artifact if one was created.
            if destination.exists() and destination.stat().st_size == 0:
                destination.unlink(missing_ok=True)
            raise RuntimeError(
                f"Failed to download '{filename}' from Hugging Face repository "
                f"'{REPO_ID}' (revision={pinned_revision or 'default'}): {exc}"
            ) from exc

        resolved_download = Path(downloaded_path)
        if not destination.exists() and resolved_download.exists():
            destination = resolved_download

        if not destination.exists() or destination.stat().st_size == 0:
            raise FileNotFoundError(
                f"Model download did not produce a valid file for '{filename}' at {destination}."
            )

        logger.info("Downloaded ML model ready: %s", destination)
        return destination
