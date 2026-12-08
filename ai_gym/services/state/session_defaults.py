import streamlit as st


def initial_session_defaults():
    defaults = {
        "reps": 0,
        "target_sets": 0,
        "reps_per_set": 0,
        "target_duration_seconds": None,
        "sets_completed": 0,
        "current_set_reps": 0,
        "workout_complete": False,
        "last_notified_sets_completed": 0,
        "last_notified_workout_complete": False,
        "last_saved_sets_completed": 0,
        "set_cycle_started_at": 0.0,
        "last_exercise_type": "Squats",

        # Workout plan (set before starting)
        "workout_started": False,
        "plan_exercise": "Squats",
        "plan_sets": 3,
        "plan_reps": 10,

        # Supabase workout execution
        "exercise_id": None,
        "workout_exercise_id": None,
        "workout_day_id": None,

        # Tracking & rest state
        "tracking_state": "waiting",
        "landmarks_visible": False,
        "workout_paused": False,
        "rest_duration_seconds": 45,
        "rest_until_ts": 0.0,
        "voice_feedback_enabled": True,
        "camera_inference_interval_ms": 250,
        "form_status_message": "",

        # Common Angles
        "knee_angle": None,
        "back_angle": None,
        "elbow_angle": None,
        "front_knee_angle": None,
        "torso_angle": None,

        # Status fields
        "depth_status": None,
        "body_alignment": None,
        "hip_status": None,
        "shoulder_status": None,
        "swing_status": None,
        "extension_status": None,
        "back_arch_status": None,
        "balance_status": None,
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value



