from __future__ import annotations

import time
from dataclasses import dataclass

import streamlit as st

from ai_gym.services.execution.workout_controller import (
    WorkoutCommand,
    configure_workout,
)

from ai_gym.services.vision.landmark_processor import (
    LandmarkProcessor,
)

from ai_gym.services.vision.local_camera_component import (
    render_local_camera,
)


# =========================================================
# Trainer context
# =========================================================

@dataclass
class _TrainerState:
    playing: bool = False


@dataclass
class _TrainerContext:
    state: _TrainerState
    video_processor: LandmarkProcessor


# =========================================================
# Landmark processor
# =========================================================

def _get_landmark_processor() -> LandmarkProcessor:
    processor = st.session_state.get(
        "_local_landmark_processor"
    )

    if processor is None:
        processor = LandmarkProcessor()

        st.session_state[
            "_local_landmark_processor"
        ] = processor

    return processor


# =========================================================
# Workout runner
# =========================================================

def render_workout_runner(
    command: WorkoutCommand,
):
    command.validate()

    configured_command = st.session_state.get(
        "_active_workout_command"
    )

    processor = _get_landmark_processor()

    # -----------------------------------------------------
    # Configure a genuinely new workout/exercise
    # -----------------------------------------------------

    if configured_command != command:

        configure_workout(
            command
        )

        st.session_state[
            "_active_workout_command"
        ] = command

        st.session_state[
            "workout_started"
        ] = True

        st.session_state[
            "set_cycle_started_at"
        ] = time.time()

        st.session_state[
            "exercise_started_at"
        ] = time.time()

        st.session_state[
            "workout_paused"
        ] = False

        st.session_state[
            "rest_until_ts"
        ] = 0.0

        st.session_state[
            "last_saved_sets_completed"
        ] = 0

        st.session_state.pop(
            "_last_local_camera_packet",
            None,
        )

        # -------------------------------------------------
        # IMPORTANT:
        # Start the detector from a clean state.
        #
        # This happens only when the command changes
        # or a new workout is started.
        # It does NOT happen every 0.25 seconds.
        # -------------------------------------------------

        processor.set_exercise(
            command.exercise_id
        )

        processor.reset_current_exercise()

    else:

        # Same exercise continues normally.
        # Do NOT reset the detector here.

        processor.set_exercise(
            command.exercise_id
        )

    paused = bool(st.session_state.get("workout_paused", False))
    stopping = bool(st.session_state.get("_ending_workout_in_progress", False))
    # The stopping flag freezes new frame processing below, but keep the
    # detector unpaused so the final buffered frames can still be consumed.
    processor.set_paused(paused)

    # -----------------------------------------------------
    # Browser-local camera (unique key per workout instance so old instances never reuse)
    # -----------------------------------------------------

    cam_nonce = int(st.session_state.setdefault("_camera_session_nonce", 1))
    inference_interval_ms = int(
        st.session_state.get("camera_inference_interval_ms", 250) or 250
    )
    voice_enabled = bool(st.session_state.get("voice_feedback_enabled", True))
    pending_voice_cue = st.session_state.get("pending_voice_cue")

    packet = render_local_camera(
        exercise_type=(
            processor.get_exercise()
            or command.exercise_id
        ),
        key=f"fitvision-local-camera-{cam_nonce}",
        inference_interval_ms=inference_interval_ms,
        paused=paused,
        stopping=stopping,
        voice_enabled=voice_enabled,
        voice_command=pending_voice_cue,
    )

    camera_playing = False

    # -----------------------------------------------------
    # Process latest landmark packet + camera stop handshake
    # -----------------------------------------------------

    if isinstance(
        packet,
        dict,
    ):
        if packet.get("camera_stopped") and int(packet.get("active_tracks") or 0) == 0:
            final_frames = packet.get("landmark_frames") or []
            if final_frames:
                # Apply the last confirmed camera frames before the shutdown
                # acknowledgement is consumed by the workout finalizer.
                processor.process_landmark_batch(final_frames)
            st.session_state["_camera_release_confirmed"] = True
            camera_playing = False
        else:
            camera_playing = bool(
                packet.get(
                    "camera_active",
                    False,
                )
            )
            if camera_playing:
                st.session_state["_camera_release_confirmed"] = False

            landmark_frames = packet.get(
                "landmark_frames",
                [],
            )

            if landmark_frames and not stopping:

                processor.process_landmark_batch(
                    landmark_frames
                )

        st.session_state[
            "_last_local_camera_packet"
        ] = packet

    # -----------------------------------------------------
    # Preserve previous state
    # -----------------------------------------------------

    else:

        previous_packet = (
            st.session_state.get(
                "_last_local_camera_packet"
            )
        )

        if isinstance(
            previous_packet,
            dict,
        ):

            camera_playing = False if stopping else bool(
                previous_packet.get(
                    "camera_active",
                    False,
                )
            )

    # -----------------------------------------------------
    # Return trainer context
    # -----------------------------------------------------

    return _TrainerContext(
        state=_TrainerState(
            playing=camera_playing
        ),
        video_processor=processor,
    )