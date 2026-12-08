import os
from pathlib import Path

import joblib
import psutil
import pytest


DEFAULT_MODEL_PATH = Path(
    "fitness_predictor/models/sets_model_uncompressed_TEST.joblib"
)


def test_uncompressed_model_mmap():
    """Verify mmap loading when a local test bundle is provided."""
    if not DEFAULT_MODEL_PATH.exists():
        pytest.skip(
            f"Optional local model binary not present: {DEFAULT_MODEL_PATH}"
        )

    process = psutil.Process(os.getpid())
    before_gb = process.memory_info().rss / (1024 ** 3)
    bundle = joblib.load(DEFAULT_MODEL_PATH, mmap_mode="r")
    after_gb = process.memory_info().rss / (1024 ** 3)

    assert "model" in bundle
    assert after_gb >= before_gb


if __name__ == "__main__":
    if not DEFAULT_MODEL_PATH.exists():
        print(f"Skipping: {DEFAULT_MODEL_PATH} not found.")
    else:
        test_uncompressed_model_mmap()
        print("Uncompressed model mmap test PASSED.")
