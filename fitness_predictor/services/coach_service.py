"""
Profile-aware AI Fitness Coach service for FitVision 2.0.

Combines Groq LLM chat responses (when `GROQ_API_KEY` is configured) with
a structured, context-grounded fallback so guidance remains practical and
truthful even without an external LLM connection.
"""

from __future__ import annotations

import os
from typing import Any

from ai_gym.services.coaching.tts import TextToSpeech

try:
    from groq import Groq
except ImportError:
    Groq = None


def _get_groq_api_key() -> str:
    """Resolve GROQ_API_KEY from environment variables or Streamlit secrets."""
    key = os.getenv("GROQ_API_KEY", "").strip()
    if key:
        return key
    try:
        import streamlit as st
        return str(st.secrets.get("GROQ_API_KEY", "")).strip()
    except Exception:
        return ""


def _create_groq_client():
    api_key = _get_groq_api_key()
    if not api_key or Groq is None:
        return None
    return Groq(api_key=api_key)


class FitVisionCoachService:
    """Conversational AI coach grounded in user profile, limitations, plan, and progress."""

    MODEL_NAME = "openai/gpt-oss-20b"
    FALLBACK_MODELS = ("openai/gpt-oss-120b", "qwen/qwen3.8-27b")

    def __init__(self, groq_client=None, tts: TextToSpeech | None = None):
        self.client = groq_client if groq_client is not None else _create_groq_client()
        self.tts = tts or TextToSpeech()
        self.using_live_llm = self.client is not None

    @staticmethod
    def build_user_context(
        *,
        profile: dict[str, Any] | None = None,
        limitations: list[str] | None = None,
        analytics: dict[str, Any] | None = None,
        focus_day: dict[str, Any] | None = None,
    ) -> str:
        """Build a concise, factual summary of the user's training state."""
        profile = profile or {}
        analytics = analytics or {}
        lims = [l for l in (limitations or []) if l and l.lower() != "none"]

        goal = str(profile.get("goal") or "general_fitness").replace("_", " ")
        level = profile.get("fitness_level") or "not set"
        activity = profile.get("activity_level") or "not set"
        time_min = profile.get("workout_time_min") or 30
        height_cm = profile.get("height_cm")
        weight_kg = profile.get("weight_kg")

        parts = [
            f"Goal: {goal}",
            f"Fitness level: {level}/5, Activity level: {activity}/5",
            f"Target session length: {time_min} min/day",
            f"Joint/body limitations: {', '.join(lims) if lims else 'None'}",
        ]
        if height_cm and weight_kg:
            parts.append(f"Height: {height_cm} cm, Weight: {weight_kg} kg")

        if analytics:
            parts.append(
                f"Progress: Day {analytics.get('current_day_number', 1)}/28, "
                f"{analytics.get('days_completed', 0)} days completed, "
                f"{analytics.get('current_streak', 0)}-day active streak, "
                f"{analytics.get('total_sets_completed', 0)} sets completed."
            )

        if focus_day:
            day_exercises = focus_day.get("exercises") or []
            ex_summary = []
            for ex in day_exercises[:6]:
                name = ex.get("name") or ex.get("exercise_id", "").replace("_", " ").title()
                sets = ex.get("sets", 2)
                reps = ex.get("target_reps")
                dur = ex.get("target_duration_seconds")
                target = f"{reps} reps" if reps else f"{dur}s"
                ex_summary.append(f"{name} ({sets}x {target})")
            if ex_summary:
                parts.append(f"Next planned workout (Day {focus_day.get('day_number', '?')}): " + "; ".join(ex_summary))

        return "\n".join(parts)

    def generate_daily_insight(
        self,
        *,
        profile: dict[str, Any] | None = None,
        limitations: list[str] | None = None,
        analytics: dict[str, Any] | None = None,
        focus_day: dict[str, Any] | None = None,
    ) -> str:
        """Return one concise, deterministic daily insight for the Dashboard."""
        analytics = analytics or {}
        lims = [l for l in (limitations or []) if l and l.lower() != "none"]
        days_done = int(analytics.get("days_completed", 0) or 0)
        streak = int(analytics.get("current_streak", 0) or 0)
        days_missed = int(analytics.get("days_missed", 0) or 0)
        goal = str((profile or {}).get("goal") or "general fitness").replace("_", " ")

        if days_done == 0:
            lim_note = (
                f" All high-stress movements affecting your {', '.join(lims)} are filtered out."
                if lims
                else ""
            )
            return (
                f"Start with controlled tempo on Day 1 to build your {goal} baseline.{lim_note}"
            )

        if streak >= 3:
            return (
                f"Strong {streak}-day streak! Focus on full range of motion and slow negatives on your {goal} sets today."
            )

        if days_missed >= 2:
            return (
                "Focus on consistency over intensity today—finishing even your first two exercises rebuilds momentum."
            )

        if focus_day and focus_day.get("exercises"):
            first = focus_day["exercises"][0]
            name = first.get("name") or first.get("exercise_id", "").replace("_", " ").title()
            return (
                f"Warm up for 2 minutes before starting {name} and prioritize clean camera framing for accurate tracking."
            )

        return "Keep resting intervals consistent (45-60s) and log every set through completion."

    def reply(
        self,
        user_message: str,
        *,
        chat_history: list[dict[str, str]] | None = None,
        profile: dict[str, Any] | None = None,
        limitations: list[str] | None = None,
        analytics: dict[str, Any] | None = None,
        focus_day: dict[str, Any] | None = None,
        speak: bool = False,
    ) -> dict[str, Any]:
        """
        Respond to a user coaching question with grounded profile/plan awareness.

        Returns `{"text": str, "audio_bytes": bytes | None, "source": "groq" | "local"}`.
        """
        cleaned_message = (user_message or "").strip()
        if not cleaned_message:
            return {
                "text": "Ask me about today's workout, exercise form, recovery, or adjusting your plan.",
                "audio_bytes": None,
                "source": "local",
            }

        context_block = self.build_user_context(
            profile=profile,
            limitations=limitations,
            analytics=analytics,
            focus_day=focus_day,
        )

        system_prompt = (
            "You are FitVision Coach, a helpful, evidence-based fitness and movement trainer. "
            "Respect the user's stated physical limitations strictly. Be concise (max 4 short paragraphs "
            "or clean markdown bullet lists; never output raw HTML tags such as <br>), encouraging, practical, "
            "and specific to the user's FitVision plan. If a user reports sharp pain, advise stopping that movement immediately.\n\n"
            f"USER CONTEXT:\n{context_block}"
        )

        text = ""
        source = "local"

        if self.client is not None:
            messages = [{"role": "system", "content": system_prompt}]
            for msg in (chat_history or [])[-8:]:
                role = msg.get("role")
                content = msg.get("content")
                if role in {"user", "assistant"} and content:
                    messages.append({"role": role, "content": content})
            messages.append({"role": "user", "content": cleaned_message})

            for model_id in (self.MODEL_NAME, *self.FALLBACK_MODELS):
                try:
                    resp = self.client.chat.completions.create(
                        model=model_id,
                        messages=messages,
                        temperature=0.45,
                        max_tokens=720,
                    )
                    candidate = (resp.choices[0].message.content or "").strip()
                    if candidate:
                        text = candidate
                        source = "groq"
                        break
                except Exception:
                    continue

        if not text:
            text = self._local_fallback_reply(
                cleaned_message,
                profile=profile,
                limitations=limitations,
                analytics=analytics,
                focus_day=focus_day,
            )

        audio_bytes = self.tts.speak(text) if speak else None
        return {
            "text": text,
            "audio_bytes": audio_bytes,
            "source": source,
        }

    def _local_fallback_reply(
        self,
        question: str,
        *,
        profile: dict[str, Any] | None = None,
        limitations: list[str] | None = None,
        analytics: dict[str, Any] | None = None,
        focus_day: dict[str, Any] | None = None,
    ) -> str:
        """Context-aware offline guidance when Groq isn't configured or available."""
        q = question.lower()
        lims = [l for l in (limitations or []) if l and l.lower() != "none"]
        analytics = analytics or {}
        profile = profile or {}
        goal = str(profile.get("goal") or "general fitness").replace("_", " ")

        if any(word in q for word in ("pain", "hurt", "sore", "injur", "knee", "back", "shoulder", "wrist")):
            lim_msg = (
                f" Your profile currently avoids exercises stressing {', '.join(lims)}."
                if lims
                else ""
            )
            return (
                "If a movement causes sharp joint pain, stop that set immediately and mark the day for active recovery "
                f"or swap the exercise in **Workout Plan -> Manage Day**.{lim_msg} Mild muscular fatigue is normal, "
                "joint pinching or clicking is a signal to lower depth or rest."
            )

        if any(word in q for word in ("today", "workout", "plan", "next", "what should")):
            if focus_day and focus_day.get("exercises"):
                items = [
                    f"- **{ex.get('name') or ex.get('exercise_id', '').replace('_', ' ').title()}**: "
                    f"{ex.get('sets', 2)} sets × "
                    f"{str(ex['target_reps']) + ' reps' if ex.get('target_reps') else str(ex.get('target_duration_seconds', 30)) + 's'}"
                    for ex in focus_day["exercises"]
                ]
                return (
                    f"Here is your **Day {focus_day.get('day_number', 1)}** session aligned with your **{goal}** goal:\n"
                    + "\n".join(items)
                    + "\n\nTake 45s rest between sets and step far enough back so all required joints appear inside the camera frame."
                )
            return f"Your **{goal}** program is ready. Start your next available day from the Dashboard or Warm-up with a trial exercise."

        if any(word in q for word in ("camera", "track", "count", "rep", "form", "detect")):
            return (
                "For reliable FitVision rep and timer tracking:\n"
                "- Keep your head-to-ankle silhouette visible for lower-body/full-body exercises (front or 45° angle).\n"
                "- Use steady lighting without bright windows behind you.\n"
                "- Hold peak flexion or extension cleanly for ~0.3s so each repetition registers."
            )

        if any(word in q for word in ("progress", "streak", "stats", "week", "how am i")):
            return (
                f"You have completed **{analytics.get('days_completed', 0)}/28 days** "
                f"with **{analytics.get('total_sets_completed', 0)} total sets** and a "
                f"**{analytics.get('current_streak', 0)}-day active streak**. "
                "Keep showing up consistently—our progressive dosage adds volume gradually across exposures."
            )

        return (
            f"Staying focused on **{goal}**: complete your scheduled sets with slow, controlled movement "
            f"(~3 seconds per rep) and 45s rest between sets. "
            + (
                f"Because you noted **{', '.join(lims)}** considerations, use the Workout Plan swap tool anytime a movement feels uncomfortable."
                if lims
                else "Check your **Progress** tab to track consistency and earned badges."
            )
        )
