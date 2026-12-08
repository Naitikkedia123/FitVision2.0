from ai_gym.services.config.workout_config import PROMPT


_FALLBACK_EVENT_MESSAGES = {
    "workout_started": "Session started. Stay focused, breathe steadily, and move with control.",
    "set_completed": "Set complete! Great control—catch your breath before the next set.",
    "workout_completed": "Workout complete! Strong effort today—hydration and recovery come next.",
    "no_pose_detected": "Step back slightly so your full working joints are clearly visible.",
}


class LLMCoach:
    """
    Hybrid coach wrapper: uses Groq LLM when available and falls back to
    concise deterministic cues if Groq is unconfigured, offline, or rate-limited.
    """

    def __init__(self, groq_client=None):
        self.client = groq_client
        self.history = []
        self.system_prompt = PROMPT
        self.last_error: str | None = None

    def _fallback_feedback(self, event: str, issue: str | None) -> str:
        if issue:
            return issue
        return _FALLBACK_EVENT_MESSAGES.get(
            event,
            "Keep steady tempo and clean posture throughout every repetition.",
        )

    def give_feedback(self, event, issue=None):
        if self.client is None:
            text = self._fallback_feedback(event, issue)
            self.history.append({"role": "assistant", "content": text})
            return text

        prompt = f"Event: {event}"
        if issue:
            prompt += f" Form Issue: {issue}"

        messages = [
            {"role": "system", "content": self.system_prompt},
            *self.history[-10:],
            {"role": "user", "content": prompt},
        ]

        try:
            response = self.client.chat.completions.create(
                model="openai/gpt-oss-20b",
                messages=messages,
                temperature=0.4,
            )
            text = (response.choices[0].message.content or "").strip()
            if not text:
                text = self._fallback_feedback(event, issue)
            self.last_error = None
        except Exception as exc:
            self.last_error = str(exc)
            text = self._fallback_feedback(event, issue)

        self.history.append({"role": "assistant", "content": text})
        return text
