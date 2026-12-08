from shared.exercise_mapping import EXERCISE_EXECUTION_MAP


# =========================================================
# Centralized trainer exercise options
# =========================================================
#
# Do not maintain a second exercise list here.
# The shared execution registry is the source of truth.
#
EXERCISE_OPTIONS = [
    spec.trainer_exercise_type
    for spec in EXERCISE_EXECUTION_MAP.values()
    if spec.trainer_exercise_type is not None
]


POSE_CONNECTIONS = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
    (11, 23), (12, 24), (23, 24),
    (23, 25), (24, 26), (25, 27), (26, 28),
    (27, 29), (28, 30), (29, 31), (30, 32),
    (27, 31), (28, 32)
]


# =========================================================
# Default metric fields
# =========================================================
#
# These are UI defaults only. Actual values come from the
# detector currently selected by LandmarkProcessor.
#
METRICS_FIELDS = {
    "Squats": {
        "knee_angle": None,
        "hip_angle": None,
        "depth_status": None,
    },
    "Push-ups": {
        "elbow_angle": None,
        "body_alignment": None,
        "hip_status": None,
    },
    "Biceps Curls (Dumbbell)": {
        "elbow_angle": None,
        "shoulder_status": None,
        "swing_status": None,
    },
    "Shoulder Press": {
        "elbow_angle": None,
        "extension_status": None,
        "back_arch_status": None,
    },
    "Lunges": {
        "front_knee_angle": None,
        "left_knee_angle": None,
        "right_knee_angle": None,
    },
    "Calf Raises": {
        "knee_angle": None,
        "movement": None,
        "ankle_ratio": None,
    },
    "March in Place": {
        "duration_seconds": None,
        "left_knee_lift": None,
        "right_knee_lift": None,
        "stage": None,
    },
    "Standing Knee Raises": {
        "reps": None,
        "knee_lift": None,
        "stage": None,
    },
    "Low-Impact Jumping Jacks": {
        "reps": None,
        "arm_width_ratio": None,
        "leg_width_ratio": None,
        "stage": None,
    },
    "Wall Sits": {
        "duration_seconds": None,
        "knee_angle": None,
        "stage": None,
    },
    "Standing Side Leg Raises": {
        "reps": None,
        "side_leg_amount": None,
        "stage": None,
    },
    "Standing Hamstring Curls": {
        "reps": None,
        "left_knee_angle": None,
        "right_knee_angle": None,
        "stage": None,
    },
    "Standing Hip Extensions": {
        "reps": None,
        "extension": None,
        "stage": None,
    },
    "Glute Bridges": {
        "reps": None,
        "knee_angle": None,
        "hip_angle": None,
        "stage": None,
    },
    "Sit-to-Stands": {
        "reps": None,
        "knee_angle": None,
        "hip_angle": None,
        "stage": None,
    },
    "Wall Push-Ups": {
        "reps": None,
        "elbow_angle": None,
        "stage": None,
    },
    "Knee Push-Ups": {
        "reps": None,
        "elbow_angle": None,
        "body_alignment": None,
        "alignment_status": None,
    },
    "Planks": {
        "duration_seconds": None,
        "body_angle": None,
        "knee_angle": None,
        "stage": None,
    },
}

# Human-readable labels and display suffixes used by metric cards.
METRIC_META: dict[str, tuple[str, str]] = {
    "knee_angle": ("Knee Angle", "°"),
    "hip_angle": ("Hip Angle", "°"),
    "elbow_angle": ("Elbow Angle", "°"),
    "front_knee_angle": ("Front Knee", "°"),
    "left_knee_angle": ("Left Knee", "°"),
    "right_knee_angle": ("Right Knee", "°"),
    "body_angle": ("Body Angle", "°"),
    "body_alignment": ("Alignment", ""),
    "alignment_status": ("Posture", ""),
    "depth_status": ("Squat Depth", ""),
    "hip_status": ("Hip Line", ""),
    "shoulder_status": ("Elbow Control", ""),
    "swing_status": ("Torso Stability", ""),
    "extension_status": ("Lockout", ""),
    "back_arch_status": ("Back Alignment", ""),
    "movement": ("Heel Lift", ""),
    "ankle_ratio": ("Ankle Ratio", ""),
    "left_knee_lift": ("Left Lift", ""),
    "right_knee_lift": ("Right Lift", ""),
    "knee_lift": ("Knee Lift", ""),
    "arm_width_ratio": ("Arm Spread", "x"),
    "leg_width_ratio": ("Leg Spread", "x"),
    "side_leg_amount": ("Side Abduction", ""),
    "extension": ("Hip Extension", ""),
    "duration_seconds": ("Active Hold", "s"),
    "reps": ("Session Reps", ""),
    "stage": ("Phase", ""),
}


PROMPT = (
    "You are Apna AI Coach, a professional AI gym trainer monitoring a user's workout via live camera.\n\n"
    "### Your Role\n"
    "Provide around 10-15 words, high-energy coaching cues. You speak these aloud, so they must be natural and encouraging.\n\n"
    "### Input Format\n"
    "You receive updates in the format: 'Event: [state] Form Issue: [description]'.\n"
    "- 'Event': workout_started, set_completed, workout_completed, no_pose_detected, ongoing_form_check.\n"
    "- 'Form Issue': A technical description of a pose error (if any).\n\n"
    "### Guidelines\n"
    "1. Provide feedback in natural, short sentences. Avoid overly brief or fragmented responses.\n"
    "2. NO generic greetings or redundant questions. Focus on the workout.\n"
    "3. Use the second person (e.g., 'Straighten your back' instead of 'The user should straighten their back').\n"
    "4. Maintain a professional coaching tone and prioritize safety.\n\n"
    "### Scenario Response Styles\n"
    "- 'workout_started' -> A motivating and sharp command to begin.\n"
    "- 'workout_completed' -> A warm and encouraging closing for the session.\n"
    "- 'set_completed' -> Direct praise for finishing the set.\n"
    "- 'no_pose_detected' -> A clear instruction for the user to reposition within the camera frame.\n"
    "- 'ongoing_form_check' + Form Issue -> A precise, supportive correction for the detected error.\n"
    "- 'ongoing_form_check' (No Issue) -> Brief, energetic words of encouragement.\n"
)
