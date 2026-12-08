from typing import Any

from database.client import get_supabase_client
from services.session_cache import get_cached_value


_EXERCISE_SELECT_COLUMNS = (
    "id, name, category, difficulty, measurement_type, progression_group, "
    "stationary, cv_detectable, camera_view, required_landmarks, "
    "impact_level, knee_flexion_level, hip_load_level, "
    "shoulder_overhead_required, wrist_weight_bearing, back_load_level, "
    "ankle_load_level, floor_required, single_leg, active"
)


class EligibilityRepository:
    """
    Database access layer for determining exercise eligibility.

    This repository only retrieves exercise and exclusion data.
    It does not make medical decisions by itself.
    """

    def __init__(self, client=None):
        self._client_override = client

    @property
    def supabase(self):
        if self._client_override is not None:
            return self._client_override
        return get_supabase_client()

    @supabase.setter
    def supabase(self, value) -> None:
        self._client_override = value

    def get_active_exercises(self) -> list[dict[str, Any]]:
        """
        Return all currently active exercises.
        Cached per active session to prevent repeated Supabase queries across reruns.
        """
        def _load() -> list[dict[str, Any]]:
            response = (
                self.supabase
                .table("exercises")
                .select(_EXERCISE_SELECT_COLUMNS)
                .eq("active", True)
                .order("difficulty")
                .execute()
            )
            return response.data or []

        if self._client_override is not None:
            return _load()

        return list(
            get_cached_value(
                "active_exercises",
                "all_active",
                _load,
                ttl_seconds=300.0,
            )
        )

    def get_excluded_exercise_ids(
        self,
        limitations: list[str],
    ) -> set[str]:
        """
        Return exercise IDs that have an exclusion rule matching
        any of the supplied limitations.

        Example:
            ["knee", "shoulder"]

        returns the set of exercise IDs excluded by either
        limitation.
        """

        if not limitations:
            return set()

        cleaned_limitations = sorted(
            {
                limitation.strip().lower()
                for limitation in limitations
                if limitation and limitation.strip()
            }
        )

        if not cleaned_limitations:
            return set()

        def _load() -> set[str]:
            response = (
                self.supabase
                .table("exercise_exclusions")
                .select("exercise_id")
                .in_("limitation", cleaned_limitations)
                .execute()
            )

            rows = response.data or []

            return {
                row["exercise_id"]
                for row in rows
                if row.get("exercise_id")
            }

        if self._client_override is not None:
            return _load()

        cache_key = ",".join(cleaned_limitations)
        return set(
            get_cached_value(
                "excluded_exercise_ids",
                cache_key,
                _load,
                ttl_seconds=300.0,
            )
        )

    def get_eligible_exercises(
        self,
        limitations: list[str],
    ) -> list[dict[str, Any]]:
        """
        Return active exercises after applying the currently
        stored limitation exclusions.
        """

        exercises = self.get_active_exercises()

        excluded_ids = self.get_excluded_exercise_ids(
            limitations
        )

        return [
            exercise
            for exercise in exercises
            if exercise["id"] not in excluded_ids
        ]