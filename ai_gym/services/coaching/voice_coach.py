"""Stateful, event-driven live workout voice queue engine with cooldowns and priority rules."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import time
from typing import Any

from ai_gym.services.coaching.exercise_instructions import (
    get_exercise_coaching_text,
    resolve_exercise_id,
)

PRIORITY_ENCOURAGEMENT = 1
PRIORITY_LIFECYCLE = 2
PRIORITY_FORM_CORRECTION = 3


@dataclass
class VoiceCueCommand:
    """Lightweight spoken announcement sent from Python tracking to the browser Voice Manager."""

    cue_id: int
    text: str
    priority: int
    category: str
    exercise_id: str
    interrupt: bool = False
    clear_queue: bool = False

    def to_payload(self) -> dict[str, Any]:
        return {
            "id": self.cue_id,
            "text": self.text,
            "priority": self.priority,
            "category": self.category,
            "exercise_id": self.exercise_id,
            "interrupt": self.interrupt,
            "clear_queue": self.clear_queue,
        }


def detect_supported_form_key(
    exercise_or_id: str | None,
    metrics: dict[str, Any],
) -> tuple[str | None, str | None]:
    """
    Inspect ONLY actual metrics emitted by the active detector and classify form or visibility issues.

    Returns `(form_key, category)` or `(None, None)`.
    """
    ex_id = resolve_exercise_id(exercise_or_id)
    tracking_state = str(metrics.get("tracking_state") or "").lower()
    if not metrics.get("pose_detected", True) or tracking_state in {"no_pose", "body_not_visible"}:
        return "visibility", "positioning"

    status = str(metrics.get("status") or "").strip().lower()
    if "not clearly visible" in status or "unavailable" in status:
        return "visibility", "positioning"
    if ex_id == "calf_raise" and "geometry" in status:
        return "geometry", "form"

    if ex_id == "bodyweight_squat":
        hip_angle = metrics.get("hip_angle")
        depth = str(metrics.get("depth_status") or "").upper()
        if isinstance(hip_angle, (int, float)) and hip_angle < 65:
            return "forward_lean", "form"
        if depth == "TOO HIGH":
            return "shallow_depth", "form"

    elif ex_id == "standard_push_up":
        if str(metrics.get("hip_status") or "").upper() == "SAGGING/PIKED":
            return "hip_sag", "form"
        if str(metrics.get("body_alignment") or "") == "Adjust body":
            return "body_alignment", "form"

    elif ex_id == "knee_push_up":
        if str(metrics.get("alignment_status") or "") == "Relaxed alignment":
            return "alignment", "form"

    elif ex_id == "biceps_curl":
        if str(metrics.get("swing_status") or "").upper() == "SWINGING":
            return "swinging", "form"
        if str(metrics.get("shoulder_status") or "").upper() == "ELBOW DRIFTING":
            return "elbow_drift", "form"

    elif ex_id == "shoulder_press":
        if str(metrics.get("back_arch_status") or "") == "Check posture":
            return "back_arch", "form"

    return None, None


@dataclass
class LiveVoiceCoach:
    """
    Event-driven coaching selector preventing frame-by-frame spam, identical repeats,
    unchanged form-warning loops, and external API calls during workouts.
    """

    form_cooldown_seconds: float = 9.0
    repeat_text_cooldown_seconds: float = 18.0
    encouragement_cooldown_seconds: float = 5.0
    _seq: int = 0
    _recent_texts: deque[str] = field(default_factory=lambda: deque(maxlen=8))
    _text_last_spoken: dict[str, float] = field(default_factory=dict)
    _current_exercise_id: str | None = None
    _started_session: bool = False
    _announced_exercise_start: bool = False
    _first_rep_announced_sets: set[int] = field(default_factory=set)
    _announced_milestones: set[tuple[int, int]] = field(default_factory=set)
    _last_completed_sets: int = 0
    _rest_started_announced: bool = False
    _rest_ended_announced: bool = True
    _last_form_key: str | None = None
    _last_form_spoken_at: float = 0.0
    _last_encouragement_at: float = 0.0
    _latest_cue: VoiceCueCommand | None = None

    def reset_for_exercise(self, exercise_or_id: str | None, *, completed_sets: int = 0) -> None:
        """Clear per-exercise state when switching movements so stale cues never bleed over."""
        self._current_exercise_id = resolve_exercise_id(exercise_or_id)
        self._announced_exercise_start = False
        self._first_rep_announced_sets.clear()
        self._announced_milestones.clear()
        self._last_completed_sets = int(completed_sets)
        self._rest_started_announced = False
        self._rest_ended_announced = True
        self._last_form_key = None
        self._last_form_spoken_at = 0.0

    def _emit(
        self,
        text: str,
        *,
        priority: int,
        category: str,
        exercise_id: str,
        now: float,
        interrupt: bool = False,
        clear_queue: bool = False,
        allow_duplicate: bool = False,
    ) -> VoiceCueCommand | None:
        cleaned = (text or "").strip()
        if not cleaned:
            return None

        last_ts = self._text_last_spoken.get(cleaned)
        if not allow_duplicate and last_ts is not None and (now - last_ts) < self.repeat_text_cooldown_seconds:
            return None

        self._seq += 1
        self._recent_texts.append(cleaned)
        self._text_last_spoken[cleaned] = now
        cue = VoiceCueCommand(
            cue_id=self._seq,
            text=cleaned,
            priority=priority,
            category=category,
            exercise_id=exercise_id,
            interrupt=interrupt,
            clear_queue=clear_queue,
        )
        self._latest_cue = cue
        return cue

    def evaluate_tick(
        self,
        *,
        exercise_or_id: str | None,
        metrics: dict[str, Any],
        set_num: int,
        target_sets: int,
        completed_sets: int,
        current_set_progress: float,
        target_per_set: int,
        is_time_based: bool,
        rest_remaining: int = 0,
        paused: bool = False,
        workout_completed: bool = False,
        day_completed: bool = False,
        next_exercise_name: str | None = None,
        profile_context: dict[str, Any] | None = None,
        now: float | None = None,
    ) -> VoiceCueCommand | None:
        """
        Compute at most one spoken coaching instruction for the current workout state tick.
        Priority order:
        1) Pause silence / workout completion / set completion / rest transitions
        2) Active form & camera positioning issues (only on state change or long cooldown)
        3) Exercise start / first rep / milestone encouragement
        """
        ts = time.monotonic() if now is None else float(now)
        ex_id = resolve_exercise_id(exercise_or_id)

        if self._current_exercise_id != ex_id:
            self.reset_for_exercise(ex_id, completed_sets=completed_sets)

        if paused:
            return None

        # 1. Workout / Exercise completion (highest lifecycle transition)
        if workout_completed:
            event_name = "workout_completed" if day_completed else "exercise_completed"
            msg = get_exercise_coaching_text(
                ex_id,
                event_name,
                profile_context=profile_context,
                recent_messages=list(self._recent_texts),
                set_num=set_num,
                target_sets=target_sets,
                next_exercise_name=next_exercise_name,
                seed_offset=self._seq,
            )
            return self._emit(
                msg,
                priority=PRIORITY_LIFECYCLE,
                category=event_name,
                exercise_id=ex_id,
                now=ts,
                interrupt=True,
                clear_queue=True,
                allow_duplicate=True,
            )

        # 2. Rest started / Rest ended transitions
        if completed_sets > self._last_completed_sets:
            self._last_completed_sets = int(completed_sets)
            self._last_form_key = None
            event_name = "rest_started" if rest_remaining > 0 else "set_completed"
            if rest_remaining > 0:
                self._rest_started_announced = True
                self._rest_ended_announced = False
            msg = get_exercise_coaching_text(
                ex_id,
                event_name,
                profile_context=profile_context,
                recent_messages=list(self._recent_texts),
                set_num=max(1, completed_sets),
                target_sets=target_sets,
                rest_seconds=rest_remaining,
                seed_offset=self._seq + completed_sets,
            )
            return self._emit(
                msg,
                priority=PRIORITY_LIFECYCLE,
                category=event_name,
                exercise_id=ex_id,
                now=ts,
                interrupt=True,
                clear_queue=True,
                allow_duplicate=True,
            )

        if rest_remaining > 0:
            # Quiet during recovery pause except initial rest prompt
            return None

        if not self._rest_ended_announced:
            self._rest_ended_announced = True
            self._rest_started_announced = False
            msg = get_exercise_coaching_text(
                ex_id,
                "rest_ended",
                profile_context=profile_context,
                recent_messages=list(self._recent_texts),
                set_num=set_num,
                target_sets=target_sets,
                seed_offset=self._seq,
            )
            return self._emit(
                msg,
                priority=PRIORITY_LIFECYCLE,
                category="rest_ended",
                exercise_id=ex_id,
                now=ts,
                interrupt=True,
                clear_queue=False,
            )

        # 3. Initial workout / exercise introduction
        if not self._started_session:
            self._started_session = True
            self._announced_exercise_start = True
            msg = get_exercise_coaching_text(
                ex_id,
                "exercise_started",
                profile_context=profile_context,
                recent_messages=list(self._recent_texts),
                set_num=set_num,
                target_sets=target_sets,
                seed_offset=self._seq,
            )
            return self._emit(
                msg,
                priority=PRIORITY_LIFECYCLE,
                category="exercise_started",
                exercise_id=ex_id,
                now=ts,
                interrupt=False,
                clear_queue=True,
            )

        if not self._announced_exercise_start:
            self._announced_exercise_start = True
            msg = get_exercise_coaching_text(
                ex_id,
                "exercise_started",
                profile_context=profile_context,
                recent_messages=list(self._recent_texts),
                set_num=set_num,
                target_sets=target_sets,
                seed_offset=self._seq,
            )
            return self._emit(
                msg,
                priority=PRIORITY_LIFECYCLE,
                category="exercise_started",
                exercise_id=ex_id,
                now=ts,
                interrupt=False,
                clear_queue=True,
            )

        # 4. High-priority detector-backed form or camera positioning correction
        form_key, form_cat = detect_supported_form_key(ex_id, metrics)
        if form_key is not None:
            same_state = form_key == self._last_form_key
            cooldown_ok = (ts - self._last_form_spoken_at) >= self.form_cooldown_seconds
            # Avoid endlessly repeating an unchanged state immediately; wait longer if unchanged.
            if (not same_state and cooldown_ok) or (same_state and (ts - self._last_form_spoken_at) >= self.form_cooldown_seconds * 2.0):
                self._last_form_key = form_key
                self._last_form_spoken_at = ts
                ev = "camera_positioning" if form_cat == "positioning" else "form_correction"
                msg = get_exercise_coaching_text(
                    ex_id,
                    ev,
                    profile_context=profile_context,
                    recent_messages=list(self._recent_texts),
                    set_num=set_num,
                    target_sets=target_sets,
                    form_key=form_key,
                    seed_offset=self._seq,
                )
                return self._emit(
                    msg,
                    priority=PRIORITY_FORM_CORRECTION,
                    category=ev,
                    exercise_id=ex_id,
                    now=ts,
                    interrupt=True,
                    clear_queue=False,
                    allow_duplicate=False,
                )
            return None
        else:
            # Posture recovered cleanly so next new form error can fire immediately after short gap.
            self._last_form_key = None

        # 5. First successful rep / active hold milestone + rep milestones
        prog_int = int(current_set_progress)
        first_threshold = 3 if is_time_based else 1
        if prog_int >= first_threshold and set_num not in self._first_rep_announced_sets:
            self._first_rep_announced_sets.add(set_num)
            if (ts - self._last_encouragement_at) >= self.encouragement_cooldown_seconds:
                self._last_encouragement_at = ts
                msg = get_exercise_coaching_text(
                    ex_id,
                    "first_rep",
                    profile_context=profile_context,
                    recent_messages=list(self._recent_texts),
                    set_num=set_num,
                    target_sets=target_sets,
                    completed_count=prog_int,
                    target_count=target_per_set,
                    seed_offset=self._seq + prog_int,
                )
                return self._emit(
                    msg,
                    priority=PRIORITY_ENCOURAGEMENT,
                    category="first_rep",
                    exercise_id=ex_id,
                    now=ts,
                )

        if target_per_set > first_threshold and prog_int > first_threshold and prog_int < target_per_set:
            milestone_targets: set[int] = set()
            if is_time_based:
                half = max(6, target_per_set // 2)
                milestone_targets.add(half)
                if target_per_set >= 20:
                    milestone_targets.add(max(half + 1, target_per_set - 5))
            else:
                half = max(3, target_per_set // 2)
                milestone_targets.add(half)
                for step in range(5, target_per_set, 5):
                    milestone_targets.add(step)
                if target_per_set >= 6:
                    milestone_targets.add(target_per_set - 2)

            milestone_key = (set_num, prog_int)
            if prog_int in milestone_targets and milestone_key not in self._announced_milestones:
                self._announced_milestones.add(milestone_key)
                if (ts - self._last_encouragement_at) >= self.encouragement_cooldown_seconds:
                    self._last_encouragement_at = ts
                    msg = get_exercise_coaching_text(
                        ex_id,
                        "rep_milestone",
                        profile_context=profile_context,
                        recent_messages=list(self._recent_texts),
                        set_num=set_num,
                        target_sets=target_sets,
                        completed_count=prog_int,
                        target_count=target_per_set,
                        seed_offset=self._seq + prog_int,
                    )
                    return self._emit(
                        msg,
                        priority=PRIORITY_ENCOURAGEMENT,
                        category="rep_milestone",
                        exercise_id=ex_id,
                        now=ts,
                    )

        return None
