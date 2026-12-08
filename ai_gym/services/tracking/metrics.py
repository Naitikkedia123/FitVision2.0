import streamlit as st
import time

from ai_gym.services.coaching.voice_coach import LiveVoiceCoach
from ai_gym.services.config.workout_config import METRICS_FIELDS
from fitness_predictor.database.repositories.workout_plan_repository import (
    WorkoutPlanRepository,
)


def _get_live_voice_coach() -> LiveVoiceCoach:
    coach = st.session_state.get("_live_voice_coach")
    if coach is None:
        coach = LiveVoiceCoach()
        st.session_state["_live_voice_coach"] = coach
    return coach


def _profile_voice_context() -> dict:
    user_id = st.session_state.get("user_id")
    full_name = str(st.session_state.get("user_full_name") or "").strip()
    first_name = full_name.split()[0] if full_name else ""
    goal = "general_fitness"
    fitness_level = 3
    try:
        cache = st.session_state.get("_fitvision_session_cache") or {}
        prof = (cache.get("user_profile") or {}).get(str(user_id)) or {}
        if prof:
            goal = prof.get("goal") or goal
            fitness_level = int(prof.get("fitness_level") or fitness_level)
    except Exception:
        pass
    return {
        "first_name": first_name,
        "goal": goal,
        "fitness_level": fitness_level,
    }


def _trigger_app_rerun() -> None:
    try:
        st.rerun(scope="app")
    except TypeError:
        st.rerun()

def update_dashboard_plan_cache(
    workout_exercise_id,
    completed_sets,
) -> None:
    """
    Keep the in-memory dashboard plan synchronized with
    authoritative Supabase workout progress.
    """

    plan = st.session_state.get(
        "dashboard_plan_cache"
    )

    if not isinstance(plan, dict):
        return

    exercise_id = str(
        workout_exercise_id
    )

    completed_sets = int(
        completed_sets
    )

    for day in plan.get(
        "days",
        [],
    ):

        exercises = day.get(
            "exercises",
            [],
        )

        for exercise in exercises:

            if str(
                exercise.get("id")
            ) != exercise_id:
                continue

            required_sets = exercise.get(
                "sets"
            )

            if required_sets is not None:
                required_sets = int(
                    required_sets
                )

                completed_sets = min(
                    completed_sets,
                    required_sets,
                )

            exercise[
                "completed_sets"
            ] = completed_sets

            if (
                required_sets is not None
                and completed_sets >= required_sets
            ):
                exercise[
                    "status"
                ] = "completed"
            else:
                exercise[
                    "status"
                ] = "in_progress"

            # Recalculate whether this entire workout day
            # is now complete.
            day_completed = (
                bool(exercises)
                and all(
                    str(
                        item.get("status") or ""
                    ).strip().lower()
                    == "completed"
                    for item in exercises
                )
            )

            day[
                "is_completed"
            ] = day_completed

            if day_completed:
                day[
                    "workout_state"
                ] = "completed"

            return


def sync_metrics_update(context, *, allow_stopping: bool = False):
    # During shutdown, ignore ordinary ticks. The finalizer may explicitly run
    # one last sync after the browser has sent its final buffered landmark batch.
    ending = bool(st.session_state.get("_ending_workout_in_progress"))
    if ending and not allow_stopping:
        return

    if (
        not context
        or not hasattr(context, "state")
        or (not context.state.playing and not allow_stopping)
    ):
        return

    processor = getattr(context, "video_processor", None)

    if not processor:
        return

    exercise = st.session_state.get("exercise_type")

    if not exercise:
        return

    processor.set_exercise(exercise)
    latest_metrics = processor.get_latest_metrics()

    if not latest_metrics:
        return

    # =========================================================
    # LOAD PERSISTED PROGRESS
    # =========================================================

    workout_exercise = st.session_state.get(
        "active_workout_exercise"
    )

    workout_exercise_id = st.session_state.get(
        "workout_exercise_id"
    )

    progress_loaded_for = st.session_state.get(
        "_progress_loaded_for_exercise"
    )

    if (
        workout_exercise
        and workout_exercise_id
        and progress_loaded_for != str(workout_exercise_id)
    ):
        persisted_completed_sets = (
            workout_exercise.get("completed_sets") or 0
        )

        st.session_state[
            "_persisted_completed_sets"
        ] = int(persisted_completed_sets)

        st.session_state[
            "_progress_loaded_for_exercise"
        ] = str(workout_exercise_id)

    persisted_completed_sets = st.session_state.get(
        "_persisted_completed_sets",
        0,
    )

    # =========================================================
    # READ DETECTOR METRICS
    # =========================================================

    session_reps = latest_metrics.get(
        "reps",
        0,
    )

    if session_reps is None:
        session_reps = 0

    session_reps = int(session_reps)

    fields = METRICS_FIELDS.get(exercise)

    if not fields:
        return

    pose_detected = bool(latest_metrics.get("pose_detected", True))
    tracking_state = str(
        latest_metrics.get("tracking_state")
        or ("tracking" if pose_detected else "no_pose")
    )
    if st.session_state.get("workout_paused"):
        tracking_state = "paused"

    landmarks_visible = bool(
        latest_metrics.get("landmarks_visible", tracking_state == "tracking")
    )
    st.session_state["tracking_state"] = tracking_state
    st.session_state["landmarks_visible"] = landmarks_visible
    st.session_state["form_status_message"] = str(
        latest_metrics.get("status") or ""
    )

    # Clear live angle values when joints are out of frame or waiting so the
    # UI never displays misleading "0° · TRACKING" readings.
    if tracking_state == "tracking":
        for key, default in fields.items():
            st.session_state[key] = latest_metrics.get(key, default)
    else:
        for key in fields:
            st.session_state[key] = None

    # =========================================================
    # WORKOUT TARGET
    # =========================================================

    reps_per_set = st.session_state.get(
        "reps_per_set",
        0,
    )

    target_sets = st.session_state.get(
        "target_sets",
        0,
    )

    target_duration_seconds = st.session_state.get(
        "target_duration_seconds"
    )

    # =========================================================
    # DETERMINE MEASUREMENT TYPE
    # =========================================================

    is_rep_based = (
        reps_per_set > 0
        and target_sets > 0
    )

    is_time_based = (
        target_duration_seconds is not None
        and int(target_duration_seconds) > 0
        and target_sets > 0
    )

    # =========================================================
    # REP-BASED EXERCISE
    # =========================================================

    if is_rep_based:

        persisted_reps = (
            persisted_completed_sets
            * reps_per_set
        )

        total_reps = (
            persisted_reps
            + session_reps
        )

        session_sets_completed = (
            session_reps // reps_per_set
        )

        sets_completed = (
            persisted_completed_sets
            + session_sets_completed
        )

        current_set_reps = (
            session_reps % reps_per_set
        )

        exercise_completed = (
            sets_completed >= target_sets
        )

        current_set_duration = 0
        total_duration = 0

    # =========================================================
    # TIME-BASED EXERCISE
    # =========================================================

    elif is_time_based:

        target_duration_seconds = int(
            target_duration_seconds
        )

        session_duration = latest_metrics.get(
            "duration_seconds",
            0,
        )

        if session_duration is None:
            session_duration = 0

        try:
            session_duration = float(
                session_duration
            )
        except (TypeError, ValueError):
            session_duration = 0.0

        session_duration = max(
            0.0,
            session_duration,
        )

        # -----------------------------------------------------
        # Convert detector duration into completed sets.
        #
        # Example:
        #
        # target = 30 sec
        #
        # duration = 29 sec
        #   -> 0 sets
        #
        # duration = 30 sec
        #   -> 1 set
        #
        # duration = 45 sec
        #   -> 1 set + 15 sec
        #
        # duration = 60 sec
        #   -> 2 sets
        # -----------------------------------------------------

        session_sets_completed = int(
            session_duration
            // target_duration_seconds
        )

        sets_completed = (
            persisted_completed_sets
            + session_sets_completed
        )

        current_set_duration = (
            session_duration
            % target_duration_seconds
        )

        total_duration = (
            persisted_completed_sets
            * target_duration_seconds
            + session_duration
        )

        # Time-based exercises do not use reps.
        total_reps = 0
        current_set_reps = 0

        exercise_completed = (
            sets_completed >= target_sets
        )

    # =========================================================
    # INVALID / MISSING TARGET
    # =========================================================

    else:

        total_reps = session_reps

        sets_completed = (
            persisted_completed_sets
        )

        current_set_reps = 0

        current_set_duration = 0
        total_duration = 0

        exercise_completed = False

    # =========================================================
    # UPDATE SESSION STATE
    # =========================================================

    st.session_state.reps = (
        total_reps
    )

    st.session_state.sets_completed = (
        sets_completed
    )

    st.session_state.current_set_reps = (
        current_set_reps
    )

    st.session_state.current_set_duration = (
        current_set_duration
    )

    st.session_state.total_duration = (
        total_duration
    )

    st.session_state.workout_completed = (
        exercise_completed
    )

    # =========================================================
    # PERSIST NEWLY COMPLETED SETS
    # =========================================================

    last_saved_sets = st.session_state.get(
        "last_saved_sets_completed",
        persisted_completed_sets,
    )

    # Never allow local progress to move behind
    # persisted Supabase progress.
    if last_saved_sets < persisted_completed_sets:
        last_saved_sets = (
            persisted_completed_sets
        )

    if (
        target_sets > 0
        and sets_completed > last_saved_sets
    ):

        newly_completed = (
            sets_completed
            - last_saved_sets
        )

        now_ts = time.time()

        started_at = st.session_state.get(
            "set_cycle_started_at",
            now_ts,
        )

        time_taken = (
            now_ts
            - started_at
        )

        user_id = st.session_state.get(
            "user_id",
            0,
        )

        # -----------------------------------------------------
        # Authoritative workout-plan persistence
        # -----------------------------------------------------

        if workout_exercise_id:

            repository = WorkoutPlanRepository()

            repository.update_exercise_progress(
                workout_exercise_id=str(
                    workout_exercise_id
                ),
                completed_sets=int(
                    sets_completed
                ),
            )

            # Supabase is authoritative. Only update the dashboard
            # cache after the database update succeeds.
            update_dashboard_plan_cache(
                workout_exercise_id=workout_exercise_id,
                completed_sets=sets_completed,
            )

        # -----------------------------------------------------
        # Rest timer between sets + Existing voice coaching
        # -----------------------------------------------------

        # Rest timer between sets + event-driven browser voice coaching (zero gTTS/Groq per rep)
        if sets_completed < target_sets:
            rest_seconds = int(st.session_state.get("rest_duration_seconds") or 45)
            if rest_seconds > 0:
                st.session_state["rest_until_ts"] = now_ts + rest_seconds

        st.session_state.set_cycle_started_at = (
            now_ts
        )

        st.session_state.last_saved_sets_completed = (
            sets_completed
        )

    rest_until = float(st.session_state.get("rest_until_ts") or 0.0)
    rest_rem = max(0, int(round(rest_until - time.time())))
    if not st.session_state.get("voice_feedback_enabled", True) or tracking_state == "paused":
        st.session_state.pop("pending_voice_cue", None)
    else:
        live_voice = _get_live_voice_coach()
        current_set_prog = (
            float(current_set_duration) if is_time_based else float(current_set_reps)
        )
        per_set_target = (
            int(target_duration_seconds)
            if is_time_based
            else int(reps_per_set or 0)
        )
        cue = live_voice.evaluate_tick(
            exercise_or_id=st.session_state.get("exercise_id") or exercise,
            metrics={
                **latest_metrics,
                "pose_detected": pose_detected,
                "tracking_state": tracking_state,
            },
            set_num=min(max(1, int(target_sets or 1)), int(sets_completed) + 1),
            target_sets=max(1, int(target_sets or 1)),
            completed_sets=int(sets_completed),
            current_set_progress=current_set_prog,
            target_per_set=per_set_target,
            is_time_based=is_time_based,
            rest_remaining=rest_rem,
            paused=(tracking_state == "paused"),
            workout_completed=bool(exercise_completed),
            day_completed=False,
            profile_context=_profile_voice_context(),
        )
        if cue is not None:
            st.session_state["coach_feedback"] = cue.text
            st.session_state["pending_voice_cue"] = cue.to_payload()

    # =========================================================
    # EXERCISE COMPLETION
    #
    # Automatic next-exercise progression is intentionally
    # disabled for now.
    #
    # Once the configured exercise reaches its target,
    # the current workout session ends and the user returns
    # to the dashboard.
    # =========================================================

    if (
        exercise_completed
        and st.session_state.get("workout_started")
        and not allow_stopping
    ):

        workout_day_id = st.session_state.get(
            "workout_day_id"
        )

        current_exercise = st.session_state.get(
            "active_workout_exercise"
        )

        if (
            workout_exercise_id
            and workout_day_id
            and current_exercise
        ):

            next_exercise = None
            day_completed = False
            try:
                from app.screens.trainer_screen import _resolve_day_completion_from_cache

                order_index = int(current_exercise.get("order_index") or 1)
                found_cached, next_exercise, day_completed = _resolve_day_completion_from_cache(
                    workout_day_id=str(workout_day_id),
                    current_ex_id=str(workout_exercise_id),
                    order_index=order_index,
                    completed_now=True,
                )
                repository = WorkoutPlanRepository()
                if not found_cached:
                    next_exercise = repository.get_next_exercise(
                        workout_day_id=str(workout_day_id),
                        current_order_index=order_index,
                    )
                    day_completed = next_exercise is None
                if day_completed:
                    repository.mark_day_completed(str(workout_day_id))
            except Exception:
                next_exercise = None

            started_ts = float(
                st.session_state.get("exercise_started_at") or time.time()
            )
            st.session_state["last_workout_summary"] = {
                "exercise_id": current_exercise.get("exercise_id")
                or st.session_state.get("exercise_id"),
                "exercise_name": current_exercise.get("name") or exercise,
                "workout_day_id": str(workout_day_id),
                "sets_completed": int(sets_completed),
                "target_sets": int(target_sets),
                "total_reps": int(total_reps),
                "total_duration": float(total_duration),
                "elapsed_seconds": max(1, int(time.time() - started_ts)),
                "next_exercise": next_exercise,
                "day_completed": day_completed,
            }
            st.session_state["rest_until_ts"] = 0.0

            st.session_state[
                "workout_started"
            ] = False

            st.session_state[
                "workout_complete"
            ] = False

            st.session_state[
                "workout_completed"
            ] = False

            st.session_state.pop(
                "active_workout_command",
                None,
            )

            st.session_state.pop(
                "active_workout_exercise_id",
                None,
            )

            st.session_state.pop(
                "active_workout_exercise",
                None,
            )

            st.session_state.pop(
                "_active_workout_command",
                None,
            )

            st.session_state.pop("pending_voice_cue", None)
            st.session_state[
                "returning_from_workout"
            ] = True

            st.session_state["screen"] = (
                "workout_summary"
                if st.session_state.get("_fitvision_app_mode")
                else "dashboard"
            )

            _trigger_app_rerun()

    if (
        (not pose_detected or tracking_state == "body_not_visible")
        and not exercise_completed
        and tracking_state != "paused"
        and not st.session_state.get("coach_feedback")
    ):
        st.session_state["coach_feedback"] = (
            st.session_state.get("form_status_message")
            or "Step into frame so your working joints are clearly visible."
        )