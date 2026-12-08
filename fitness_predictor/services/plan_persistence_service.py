from datetime import date, timedelta
from typing import Any

from database.repositories.workout_plan_repository import (
    WorkoutPlanRepository,
)
from models.user_profile import UserProfile
from services.session_cache import invalidate_plan_cache


class PlanPersistenceService:
    def __init__(self, repository=None):
        self.repository = repository or WorkoutPlanRepository()

    def save_plan(
        self,
        user: UserProfile,
        four_week_plan: dict[
            int,
            dict[int, list[dict[str, Any]]]
        ],
        start_date: date,
        *,
        archive_existing: bool = False,
    ) -> dict[str, Any]:
        """
        Persist the current four-week daily workout plan.

        Expected structure:

            {
                1: {
                    1: [exercise, ...],
                    2: [exercise, ...],
                    ...
                    7: [exercise, ...],
                },
                2: {
                    1: [exercise, ...],
                    ...
                },
                3: {...},
                4: {...},
            }

        The outer key is the week number.
        The inner key is the day number within that week.
        """

        if not isinstance(user, UserProfile):
            raise TypeError("user must be a UserProfile.")

        if not isinstance(four_week_plan, dict):
            raise TypeError(
                "four_week_plan must be a dictionary."
            )

        if set(four_week_plan.keys()) != {1, 2, 3, 4}:
            raise ValueError(
                "four_week_plan must contain exactly "
                "weeks 1, 2, 3, and 4."
            )

        if not isinstance(start_date, date):
            raise TypeError(
                "start_date must be a date."
            )

        # Validate structure before creating any database rows.
        validated_days: list[tuple[int, int, date, list[dict[str, Any]]]] = []
        day_offset = 0
        for week_number in range(1, 5):
            week_plan = four_week_plan[week_number]

            if not isinstance(week_plan, dict):
                raise TypeError(
                    f"Week {week_number} must be a dictionary "
                    "of day numbers to exercise lists."
                )

            if set(week_plan.keys()) != {1, 2, 3, 4, 5, 6, 7}:
                raise ValueError(
                    f"Week {week_number} must contain "
                    "exactly days 1 through 7."
                )

            for day_number in range(1, 8):
                exercises = week_plan[day_number]
                if not isinstance(exercises, list):
                    raise TypeError(
                        f"Week {week_number}, day {day_number} "
                        "must contain a list of exercises."
                    )
                workout_date = start_date + timedelta(days=day_offset)
                validated_days.append(
                    (day_offset + 1, week_number, workout_date, exercises)
                )
                day_offset += 1

        if archive_existing and hasattr(self.repository, "deactivate_active_plans"):
            self.repository.deactivate_active_plans(user.user_id)

        end_date = start_date + timedelta(days=27)

        plan_row = self.repository.create_plan(
            user_id=user.user_id,
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            total_days=28,
            status="active",
        )

        plan_id = plan_row["id"]

        # Prefer batched inserts (3 total round-trips instead of 169).
        if hasattr(self.repository, "create_days_batch") and hasattr(
            self.repository, "create_exercises_batch"
        ):
            days_payload = [
                {
                    "plan_id": str(plan_id),
                    "day_number": abs_day_num,
                    "week_number": week_num,
                    "workout_date": workout_dt.isoformat(),
                    "status": "available",
                }
                for abs_day_num, week_num, workout_dt, _ in validated_days
            ]
            day_rows = self.repository.create_days_batch(days_payload)
            day_row_by_number = {
                int(row["day_number"]): row for row in day_rows
            }

            exercises_payload: list[dict[str, Any]] = []
            for abs_day_num, _week_num, _workout_dt, exercises in validated_days:
                day_row = day_row_by_number[abs_day_num]
                day_id = str(day_row["id"])
                for order_index, exercise in enumerate(exercises, start=1):
                    exercises_payload.append(
                        {
                            "workout_day_id": day_id,
                            "exercise_id": exercise["id"],
                            "order_index": order_index,
                            "sets": exercise["sets"],
                            "target_reps": exercise["reps"],
                            "target_duration_seconds": exercise["duration_seconds"],
                            "status": "pending",
                        }
                    )

            saved_exercise_rows = self.repository.create_exercises_batch(
                exercises_payload
            )
            exercises_by_day_id: dict[str, list[dict[str, Any]]] = {}
            for row in saved_exercise_rows:
                exercises_by_day_id.setdefault(
                    str(row["workout_day_id"]), []
                ).append(row)

            saved_days = [
                {
                    **day_row_by_number[abs_day_num],
                    "exercises": sorted(
                        exercises_by_day_id.get(
                            str(day_row_by_number[abs_day_num]["id"]), []
                        ),
                        key=lambda r: int(r.get("order_index") or 0),
                    ),
                }
                for abs_day_num, _, _, _ in validated_days
            ]
        else:
            saved_days = []
            for abs_day_num, week_number, workout_date, exercises in validated_days:
                day_row = self.repository.create_day(
                    plan_id=str(plan_id),
                    day_number=abs_day_num,
                    week_number=week_number,
                    workout_date=workout_date.isoformat(),
                    status="available",
                )
                day_id = day_row["id"]
                saved_exercises = []
                for order_index, exercise in enumerate(exercises, start=1):
                    exercise_row = self.repository.create_exercise(
                        workout_day_id=str(day_id),
                        exercise_id=exercise["id"],
                        order_index=order_index,
                        sets=exercise["sets"],
                        target_reps=exercise["reps"],
                        target_duration_seconds=exercise["duration_seconds"],
                        status="pending",
                    )
                    saved_exercises.append(exercise_row)

                saved_days.append(
                    {
                        **day_row,
                        "exercises": saved_exercises,
                    }
                )

        invalidate_plan_cache(user.user_id)
        return {
            **plan_row,
            "days": saved_days,
        }