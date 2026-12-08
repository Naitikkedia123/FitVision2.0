"""Tests verifying FitnessProfileRepository column selection, CRUD, validation, and caching."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from database.repositories.fitness_profile_repository import (
    _PROFILE_COLUMNS,
    FitnessProfileRepository,
)


class _FakeQuery:
    def __init__(self, table_name: str, rows: dict[str, dict], recorded_calls: list[dict]):
        self.table_name = table_name
        self.rows = rows
        self.recorded_calls = recorded_calls
        self._op = None
        self._selected_columns = None
        self._insert_payload = None
        self._update_payload = None
        self._eq_filters: dict[str, object] = {}
        self._limit = None

    def select(self, columns: str):
        self._op = "select"
        self._selected_columns = columns
        return self

    def insert(self, payload: dict):
        self._op = "insert"
        self._insert_payload = dict(payload)
        return self

    def update(self, payload: dict):
        self._op = "update"
        self._update_payload = dict(payload)
        return self

    def eq(self, column: str, value: object):
        self._eq_filters[column] = value
        return self

    def limit(self, count: int):
        self._limit = count
        return self

    def execute(self):
        self.recorded_calls.append(
            {
                "table": self.table_name,
                "op": self._op,
                "columns": self._selected_columns,
                "eq": dict(self._eq_filters),
                "insert": self._insert_payload,
                "update": self._update_payload,
                "limit": self._limit,
            }
        )

        if self._op == "insert":
            uid = str(self._insert_payload["user_id"])
            stored = dict(self._insert_payload)
            self.rows[uid] = stored
            return SimpleNamespace(data=[dict(stored)])

        if self._op == "select":
            requested = [
                col.strip()
                for col in (self._selected_columns or "").split(",")
                if col.strip()
            ]
            # Fail loudly just like PostgreSQL/Supabase if an unknown column is queried
            valid_schema_cols = {
                "user_id",
                "date_of_birth",
                "sex",
                "height_cm",
                "weight_kg",
                "fitness_level",
                "activity_level",
                "goal",
                "workout_time_min",
            }
            for col in requested:
                if col not in valid_schema_cols:
                    raise RuntimeError(
                        f"column {self.table_name}.{col} does not exist"
                    )

            uid = str(self._eq_filters.get("user_id", ""))
            row = self.rows.get(uid)
            if row is None:
                return SimpleNamespace(data=[])
            filtered = {col: row[col] for col in requested}
            return SimpleNamespace(data=[filtered])

        if self._op == "update":
            uid = str(self._eq_filters.get("user_id", ""))
            existing = self.rows.get(uid)
            if existing is None:
                return SimpleNamespace(data=[])
            updated = {**existing, **self._update_payload}
            self.rows[uid] = updated
            return SimpleNamespace(data=[dict(updated)])

        raise AssertionError(f"Unexpected op: {self._op}")


class _FakeSupabaseClient:
    def __init__(self, initial_rows: dict[str, dict] | None = None):
        self.rows: dict[str, dict] = dict(initial_rows or {})
        self.calls: list[dict] = []

    def table(self, name: str):
        return _FakeQuery(name, self.rows, self.calls)


def test_profile_columns_match_supabase_schema():
    expected_columns = {
        "user_id",
        "date_of_birth",
        "sex",
        "height_cm",
        "weight_kg",
        "fitness_level",
        "activity_level",
        "goal",
        "workout_time_min",
    }
    actual_columns = [col.strip() for col in _PROFILE_COLUMNS.split(",") if col.strip()]
    assert len(actual_columns) == len(expected_columns)
    assert set(actual_columns) == expected_columns
    assert "id" not in actual_columns
    assert "created_at" not in actual_columns


def test_create_get_and_update_use_actual_schema_columns():
    fake_client = _FakeSupabaseClient()
    repo = FitnessProfileRepository(client=fake_client)

    created = repo.create(
        user_id="user-123",
        date_of_birth=date(1999, 7, 15),
        sex=" Male ",
        height_cm=178.0,
        weight_kg=74.5,
        fitness_level=3,
        activity_level=4,
        goal=" Strength ",
        workout_time_min=45,
    )
    assert created["user_id"] == "user-123"
    assert created["sex"] == "male"
    assert created["goal"] == "strength"

    fetched = repo.get_by_user_id("user-123")
    assert fetched == {
        "user_id": "user-123",
        "date_of_birth": "1999-07-15",
        "sex": "male",
        "height_cm": 178.0,
        "weight_kg": 74.5,
        "fitness_level": 3,
        "activity_level": 4,
        "goal": "strength",
        "workout_time_min": 45,
    }
    select_calls = [c for c in fake_client.calls if c["op"] == "select"]
    assert len(select_calls) == 1
    assert select_calls[0]["columns"] == _PROFILE_COLUMNS

    updated = repo.update("user-123", {"weight_kg": 76.0, "goal": "Endurance"})
    assert updated["weight_kg"] == 76.0
    assert updated["goal"] == "endurance"

    with pytest.raises(ValueError, match="Unsupported fitness profile fields"):
        repo.update("user-123", {"id": "not-a-column"})


def test_get_by_user_id_preserves_session_caching_and_invalidation():
    fake_client = _FakeSupabaseClient(
        initial_rows={
            "user-cached": {
                "user_id": "user-cached",
                "date_of_birth": "1997-01-20",
                "sex": "female",
                "height_cm": 165.0,
                "weight_kg": 60.0,
                "fitness_level": 2,
                "activity_level": 3,
                "goal": "general_fitness",
                "workout_time_min": 30,
            }
        }
    )

    session_store: dict[str, dict] = {}
    repo = FitnessProfileRepository()

    with (
        patch("database.repositories.fitness_profile_repository.get_supabase_client", return_value=fake_client),
        patch("services.session_cache._get_session_store", return_value=session_store),
    ):
        first = repo.get_by_user_id("user-cached")
        second = repo.get_by_user_id("user-cached")
        assert first == second
        assert len([c for c in fake_client.calls if c["op"] == "select"]) == 1

        # Updating invalidates the cached profile and serves fresh data
        repo.update("user-cached", {"workout_time_min": 40})
        refreshed = repo.get_by_user_id("user-cached")
        assert refreshed["workout_time_min"] == 40

        # Force refresh bypasses warm cache cleanly
        repo.get_by_user_id("user-cached", refresh=True)
        assert len([c for c in fake_client.calls if c["op"] == "select"]) >= 3
