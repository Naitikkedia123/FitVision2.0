"""
Workout analytics, progress metrics, duration estimation, badges, and safe exercise
swap / rescheduling helpers for FitVision.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from data.exercise_catalog import EXERCISES
from ml.baseline_predictor import BaselineDosagePredictor
from models.user_profile import UserProfile
from rules.dosage_validator import validate_prediction
from rules.eligibility import EligibilityService
from rules.functional_eligibility import FunctionalRestrictions
from services.session_cache import get_cached_value
from shared.exercise_mapping import is_trainer_supported


_EXERCISES_BY_ID: dict[str, dict[str, Any]] = {
    ex["id"]: ex for ex in EXERCISES
}


def compute_age_from_dob(date_of_birth: date | str | None, *, default: int = 28) -> int:
    """Convert an ISO date or date object into integer age in years."""
    if not date_of_birth:
        return default
    try:
        dob = (
            date_of_birth
            if isinstance(date_of_birth, date)
            else date.fromisoformat(str(date_of_birth).strip()[:10])
        )
        today = date.today()
        years = today.year - dob.year - (
            (today.month, today.day) < (dob.month, dob.day)
        )
        return max(10, min(100, int(years)))
    except Exception:
        return default


def build_user_profile_from_db(
    profile_row: dict[str, Any],
    limitations: list[str] | None = None,
    *,
    user_id: str | None = None,
) -> UserProfile:
    """Construct a validated `UserProfile` object from Supabase profile row + limitations."""
    resolved_limitations = [
        str(item).strip().lower()
        for item in (limitations or [])
        if str(item).strip() and str(item).strip().lower() != "none"
    ]
    return UserProfile(
        user_id=user_id or str(profile_row.get("user_id") or ""),
        age=compute_age_from_dob(profile_row.get("date_of_birth")),
        sex=str(profile_row.get("sex") or "prefer_not_to_say"),
        height_cm=float(profile_row.get("height_cm") or 170.0),
        weight_kg=float(profile_row.get("weight_kg") or 70.0),
        fitness_level=int(profile_row.get("fitness_level") or 2),
        activity_level=int(profile_row.get("activity_level") or 3),
        goal=str(profile_row.get("goal") or "general_fitness"),
        workout_time_min=int(profile_row.get("workout_time_min") or 30),
        limitations=resolved_limitations,
        functional_restrictions=FunctionalRestrictions(),
    )


def estimate_exercise_seconds(exercise: dict[str, Any], rest_seconds: int = 45) -> int:
    """Estimate realistic total execution + rest seconds for one workout exercise."""
    sets = max(1, int(exercise.get("sets") or 1))
    target_duration = exercise.get("target_duration_seconds") or exercise.get("duration_seconds")
    target_reps = exercise.get("target_reps") or exercise.get("reps")

    if target_duration is not None:
        active_per_set = max(10, int(target_duration))
    elif target_reps is not None:
        # ~3.2 seconds average tempo per rep
        active_per_set = max(15, int(round(int(target_reps) * 3.2)))
    else:
        active_per_set = 35

    total_active = sets * active_per_set
    total_rest = max(0, sets - 1) * rest_seconds
    # Small transition buffer between exercises
    return total_active + total_rest + 25


def estimate_day_minutes(day: dict[str, Any] | None, rest_seconds: int = 45) -> int:
    """Compute realistic total session duration in minutes for a workout day."""
    if not day:
        return 0
    exercises = day.get("exercises") or []
    if not exercises:
        return 0
    total_sec = sum(estimate_exercise_seconds(ex, rest_seconds=rest_seconds) for ex in exercises)
    return max(3, int(round(total_sec / 60.0)))


def select_focus_day(
    plan: dict[str, Any] | None,
    *,
    today: date | None = None,
) -> dict[str, Any] | None:
    """
    Choose the correct active workout day to surface on the Dashboard:
    1. Today's calendar day if still available / not finished, or already completed today.
    2. Otherwise the first incomplete non-rest/non-skipped day up to today.
    3. Otherwise the first day not completed/rest/skipped.
    4. Otherwise the final day of the plan.
    Never mistakenly jump to Day 28 when earlier incomplete days remain.
    """
    if not plan:
        return None
    days = sorted(plan.get("days") or [], key=lambda d: int(d.get("day_number") or 0))
    if not days:
        return None

    resolved_today = today or date.today()
    today_iso = resolved_today.isoformat()

    for day in days:
        if str(day.get("workout_date") or "")[:10] == today_iso:
            return day

    for day in days:
        if str(day.get("workout_state") or "").lower() == "available":
            return day

    for day in days:
        state = str(day.get("workout_state") or "").lower()
        if state not in {"completed", "rest", "skipped"}:
            return day

    return days[-1]


def _compute_streaks(days: list[dict[str, Any]], today: date) -> tuple[int, int]:
    """Return (current_streak_days, longest_streak_days) across completed active days."""
    ordered = sorted(days, key=lambda d: int(d.get("day_number") or 0))
    longest = 0
    running = 0
    today_iso = today.isoformat()

    for day in ordered:
        state = str(day.get("workout_state") or day.get("status") or "").lower()
        is_done = bool(day.get("is_completed")) or state == "completed"
        if is_done:
            running += 1
            longest = max(longest, running)
        elif state == "rest":
            # Scheduled recovery rest doesn't erase a training streak,
            # though only completed sessions advance it.
            continue
        else:
            workout_date = str(day.get("workout_date") or "")[:10]
            if workout_date <= today_iso:
                running = 0

    # Trailing streak counting backward through completed days up to today
    current = 0
    for day in reversed(ordered):
        workout_date = str(day.get("workout_date") or "")[:10]
        if workout_date and workout_date > today_iso:
            continue
        state = str(day.get("workout_state") or day.get("status") or "").lower()
        is_done = bool(day.get("is_completed")) or state == "completed"
        if is_done:
            current += 1
        elif state == "rest":
            continue
        else:
            # Skip today's still-available session so user keeps active streak until midnight
            if workout_date == today_iso and state == "available":
                continue
            break

    return current, longest


def _plan_fingerprint(plan: dict[str, Any], today: date) -> str:
    """Build a compact state fingerprint so unchanged plan analytics reuse session cache."""
    days = plan.get("days") or []
    parts = [str(plan.get("id") or ""), today.isoformat()]
    for day in days:
        done_sum = sum(int(ex.get("completed_sets") or 0) for ex in (day.get("exercises") or []))
        ex_ids = ",".join(str(ex.get("exercise_id") or "") for ex in (day.get("exercises") or []))
        parts.append(
            f"{day.get('day_number')}:{day.get('workout_state')}:{bool(day.get('is_completed'))}:{bool(day.get('is_partial'))}:{day.get('workout_date')}:{done_sum}:{ex_ids}"
        )
    return "|".join(parts)


def compute_plan_analytics(
    plan: dict[str, Any] | None,
    *,
    today: date | None = None,
) -> dict[str, Any]:
    """Aggregate progress, weekly summaries, per-exercise breakdown, and milestone badges."""
    resolved_today = today or date.today()
    empty_badges = _build_badges(0, 0, 0, 0)

    if not plan:
        return {
            "total_days": 28,
            "current_day_number": 1,
            "days_completed": 0,
            "days_partial": 0,
            "days_rest": 0,
            "days_skipped": 0,
            "days_missed": 0,
            "days_remaining": 28,
            "completion_pct": 0.0,
            "current_streak": 0,
            "longest_streak": 0,
            "total_sets_completed": 0,
            "total_sets_planned": 0,
            "total_exercises_completed": 0,
            "total_exercises_planned": 0,
            "total_reps_completed": 0,
            "total_duration_seconds": 0,
            "total_active_minutes": 0,
            "weekly_breakdown": [],
            "exercise_breakdown": [],
            "badges": empty_badges,
        }

    cache_key = _plan_fingerprint(plan, resolved_today)
    return get_cached_value(
        "user_analytics",
        cache_key,
        lambda: _compute_plan_analytics_uncached(plan, resolved_today),
        ttl_seconds=120.0,
    )


def _compute_plan_analytics_uncached(
    plan: dict[str, Any],
    resolved_today: date,
) -> dict[str, Any]:

    days = sorted(plan.get("days") or [], key=lambda d: int(d.get("day_number") or 0))
    focus_day = select_focus_day(plan, today=resolved_today)
    current_day_number = int((focus_day or {}).get("day_number") or 1)

    days_completed = 0
    days_partial = 0
    days_rest = 0
    days_skipped = 0
    days_missed = 0
    total_sets_completed = 0
    total_sets_planned = 0
    total_exercises_completed = 0
    total_exercises_planned = 0
    total_reps_completed = 0
    total_duration_seconds = 0
    total_active_seconds = 0

    weekly_map: dict[int, dict[str, Any]] = {
        w: {
            "week_number": w,
            "days_total": 0,
            "days_completed": 0,
            "exercises_total": 0,
            "exercises_completed": 0,
            "sets_completed": 0,
            "sets_planned": 0,
            "estimated_minutes": 0,
        }
        for w in range(1, 5)
    }

    ex_stats: dict[str, dict[str, Any]] = {}

    for day in days:
        state = str(day.get("workout_state") or day.get("status") or "").lower()
        is_done = bool(day.get("is_completed")) or state == "completed"
        week_num = max(1, min(4, int(day.get("week_number") or ((int(day.get("day_number") or 1) - 1) // 7 + 1))))
        wk = weekly_map[week_num]
        wk["days_total"] += 1

        exercises = day.get("exercises") or []
        wk["estimated_minutes"] += estimate_day_minutes(day)
        day_has_progress = bool(day.get("is_partial")) or any(
            int(ex.get("completed_sets") or 0) > 0
            or str(ex.get("status") or "").lower() in {"completed", "in_progress"}
            for ex in exercises
        )

        if is_done:
            days_completed += 1
            wk["days_completed"] += 1
        elif day_has_progress and state not in {"rest", "skipped"}:
            days_partial += 1
        elif state == "rest":
            days_rest += 1
        elif state == "skipped":
            days_skipped += 1
        elif state == "missed":
            days_missed += 1

        for ex in exercises:
            ex_id = str(ex.get("exercise_id") or ex.get("id") or "unknown")
            meta = _EXERCISES_BY_ID.get(ex_id, {})
            ex_name = str(ex.get("name") or meta.get("name") or ex_id.replace("_", " ").title())
            target_sets = max(1, int(ex.get("sets") or 1))
            done_sets = max(0, min(target_sets, int(ex.get("completed_sets") or 0)))
            if str(ex.get("status") or "").lower() == "completed" and done_sets == 0:
                done_sets = target_sets

            ex_reps = ex.get("target_reps") or ex.get("reps")
            ex_dur = ex.get("target_duration_seconds") or ex.get("duration_seconds")

            wk["exercises_total"] += 1
            total_exercises_planned += 1
            if done_sets >= target_sets or str(ex.get("status") or "").lower() == "completed":
                wk["exercises_completed"] += 1
                total_exercises_completed += 1
            wk["sets_planned"] += target_sets
            wk["sets_completed"] += done_sets

            total_sets_planned += target_sets
            total_sets_completed += done_sets

            done_reps = int(ex_reps) * done_sets if ex_reps else 0
            done_dur = int(ex_dur) * done_sets if ex_dur else 0
            total_reps_completed += done_reps
            total_duration_seconds += done_dur
            total_active_seconds += (
                done_dur if done_dur > 0 else int(round(done_reps * 3.2))
            )

            stat = ex_stats.setdefault(
                ex_id,
                {
                    "exercise_id": ex_id,
                    "name": ex_name,
                    "category": str(meta.get("category") or "general").replace("_", " ").title(),
                    "measurement_type": meta.get("measurement_type")
                    or ("time" if ex_dur else "reps"),
                    "scheduled_sessions": 0,
                    "completed_sessions": 0,
                    "completed_sets": 0,
                    "target_sets": 0,
                    "completed_reps": 0,
                    "completed_seconds": 0,
                },
            )
            stat["scheduled_sessions"] += 1
            if done_sets >= target_sets or str(ex.get("status") or "").lower() == "completed":
                stat["completed_sessions"] += 1
            stat["completed_sets"] += done_sets
            stat["target_sets"] += target_sets
            stat["completed_reps"] += done_reps
            stat["completed_seconds"] += done_dur

    total_days = max(1, len(days))
    days_remaining = max(0, total_days - days_completed - days_rest - days_skipped)
    completion_pct = round((days_completed / total_days) * 100.0, 1)
    current_streak, longest_streak = _compute_streaks(days, resolved_today)

    return {
        "total_days": total_days,
        "current_day_number": current_day_number,
        "days_completed": days_completed,
        "days_partial": days_partial,
        "days_rest": days_rest,
        "days_skipped": days_skipped,
        "days_missed": days_missed,
        "days_remaining": days_remaining,
        "completion_pct": completion_pct,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "total_sets_completed": total_sets_completed,
        "total_sets_planned": total_sets_planned,
        "total_exercises_completed": total_exercises_completed,
        "total_exercises_planned": total_exercises_planned,
        "total_reps_completed": total_reps_completed,
        "total_duration_seconds": total_duration_seconds,
        "total_active_minutes": round(total_active_seconds / 60.0, 1),
        "weekly_breakdown": list(weekly_map.values()),
        "exercise_breakdown": sorted(
            ex_stats.values(),
            key=lambda item: (-item["completed_sets"], -item["scheduled_sessions"], item["name"]),
        ),
        "badges": _build_badges(
            days_completed=days_completed,
            longest_streak=longest_streak,
            total_sets_completed=total_sets_completed,
            weekly_map=weekly_map,
        ),
    }


def _build_badges(
    days_completed: int,
    longest_streak: int,
    total_sets_completed: int,
    weekly_map: dict[int, dict[str, Any]] | int = 0,
) -> list[dict[str, Any]]:
    week1_done = (
        isinstance(weekly_map, dict)
        and weekly_map.get(1, {}).get("days_completed", 0) >= 5
    )
    return [
        {
            "id": "first_session",
            "title": "First Step",
            "description": "Complete your first guided workout day.",
            "earned": days_completed >= 1,
            "progress_text": f"{min(1, days_completed)}/1 day",
        },
        {
            "id": "streak_3",
            "title": "3-Day Momentum",
            "description": "Stay consistent for 3 consecutive workout days.",
            "earned": longest_streak >= 3,
            "progress_text": f"{min(3, longest_streak)}/3 streak",
        },
        {
            "id": "week1_strong",
            "title": "Week 1 Finisher",
            "description": "Complete at least 5 workout sessions in Week 1.",
            "earned": week1_done,
            "progress_text": "Done" if week1_done else "In progress",
        },
        {
            "id": "sets_50",
            "title": "50-Set Club",
            "description": "Finish 50 verified exercise sets with form tracking.",
            "earned": total_sets_completed >= 50,
            "progress_text": f"{min(50, total_sets_completed)}/50 sets",
        },
        {
            "id": "halfway",
            "title": "Halfway Hero",
            "description": "Complete 14 workout days out of 28.",
            "earned": days_completed >= 14,
            "progress_text": f"{min(14, days_completed)}/14 days",
        },
        {
            "id": "program_champion",
            "title": "28-Day Finisher",
            "description": "Complete all 28 days of your FitVision plan.",
            "earned": days_completed >= 28,
            "progress_text": f"{min(28, days_completed)}/28 days",
        },
    ]


def is_safe_for_limitations(exercise: dict[str, Any], limitations: list[str] | None) -> bool:
    """Deterministic safety check mirroring the limitation-exclusion rules on catalog metadata."""
    lims = {str(l).strip().lower() for l in (limitations or []) if l}
    if "knee" in lims and int(exercise.get("knee_flexion_level") or 0) >= 2:
        return False
    if "hip" in lims and int(exercise.get("hip_load_level") or 0) >= 2:
        return False
    if "shoulder" in lims and bool(exercise.get("shoulder_overhead_required")):
        return False
    if "wrist" in lims and bool(exercise.get("wrist_weight_bearing")):
        return False
    if "back" in lims and int(exercise.get("back_load_level") or 0) >= 2:
        return False
    if "ankle" in lims and (
        int(exercise.get("ankle_load_level") or 0) >= 2
        or int(exercise.get("impact_level") or 0) >= 1
    ):
        return False
    return True


def get_safe_replacement_candidates(
    current_exercise_id: str,
    user: UserProfile | None,
    limitations: list[str] | None = None,
    *,
    existing_day_exercise_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """
    Return safe, executable replacement exercises respecting the user's joint
    limitations, fitness level, and validated dosage bounds.
    """
    excluded_in_day = set(existing_day_exercise_ids or set()) | {current_exercise_id}
    effective_lims = list(limitations or (user.limitations if user else []) or [])

    pool: list[dict[str, Any]] = []
    if user is not None:
        try:
            eligibility_service = EligibilityService()
            pool = eligibility_service.get_eligible_exercises(user)
        except Exception:
            pool = []

    if not pool:
        pool = [
            ex for ex in EXERCISES
            if is_safe_for_limitations(ex, effective_lims)
        ]

    predictor = BaselineDosagePredictor()
    candidates: list[dict[str, Any]] = []
    for ex in pool:
        ex_id = ex["id"]
        if ex_id in excluded_in_day or not is_trainer_supported(ex_id):
            continue
        if not is_safe_for_limitations(ex, effective_lims):
            continue

        if user is not None:
            raw_pred = predictor.predict(user, ex)
            validated = validate_prediction(raw_pred)
            sets = validated.sets
            target_reps = validated.reps
            target_duration = validated.duration_seconds
        else:
            sets = 2
            target_reps = 10 if ex["measurement_type"] == "reps" else None
            target_duration = 30 if ex["measurement_type"] == "time" else None

        candidates.append(
            {
                **ex,
                "sets": sets,
                "target_reps": target_reps,
                "target_duration_seconds": target_duration,
            }
        )

    return candidates
