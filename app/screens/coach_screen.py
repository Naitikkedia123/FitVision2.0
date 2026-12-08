"""Interactive AI Coach screen connected to user profile, limitations, plan, and analytics."""

from __future__ import annotations

from html import escape
import re
from typing import Any

import streamlit as st

from ai_gym.services.coaching.voice_pipeline import autoplay_audio
from app.components.sidebar import render_product_sidebar
from app.utils.session import (
    load_active_plan,
    load_profile_and_limitations,
    render_html,
)
from services.analytics_service import compute_plan_analytics, select_focus_day
from services.coach_service import FitVisionCoachService


_QUICK_PROMPTS = [
    "Review today's planned workout and cues",
    "How is my progress and streak looking?",
    "Give me camera framing tips for accurate tracking",
    "How should I train safely around my limitations?",
]


def _queue_coach_prompt(prompt_text: str) -> None:
    """Queue a quick prompt cleanly without triggering an extra explicit rerun."""
    st.session_state["coach_queued_prompt"] = prompt_text


def _clear_coach_history() -> None:
    """Clear conversation history in callback prior to script render."""
    st.session_state.pop("coach_messages", None)
    st.session_state.pop("coach_queued_prompt", None)


@st.fragment
def _render_coach_chat_fragment(
    *,
    profile: dict[str, Any] | None,
    limitations: list[str],
    analytics: dict[str, Any],
    focus_day: dict[str, Any] | None,
) -> None:
    """Isolate chat turns, quick prompts, and voice toggle into a fragment."""
    coach = FitVisionCoachService()

    speak_replies = st.toggle(
        "Speak coach responses aloud (gTTS)",
        value=bool(st.session_state.get("coach_speak_replies", False)),
        key="coach_speak_toggle",
    )
    st.session_state["coach_speak_replies"] = speak_replies

    messages = st.session_state.setdefault(
        "coach_messages",
        [
            {
                "role": "assistant",
                "content": (
                    f"Ready when you are! You're on **Day {analytics['current_day_number']} of 28** "
                    f"with **{analytics['days_completed']} completed sessions**. Ask me about form cues, "
                    "today's exercises, recovery, or adjusting your schedule."
                ),
            }
        ],
    )

    render_html('<div class="fv-panel-kicker">SUGGESTED QUESTIONS</div>')
    q_cols = st.columns(2, gap="small")
    for idx, prompt_text in enumerate(_QUICK_PROMPTS):
        with q_cols[idx % 2]:
            st.button(
                prompt_text,
                key=f"coach_quick_{idx}",
                width="stretch",
                on_click=_queue_coach_prompt,
                args=(prompt_text,),
            )

    chat_history_container = st.container(height=420, border=True, key="coach-chat-scroll")
    with chat_history_container:
        for msg in messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    audio_slot = st.empty()

    user_input = st.chat_input(
        "Ask your FitVision Coach anything about workouts or form...",
        key="coach_chat_input",
    )
    queued_prompt = st.session_state.pop("coach_queued_prompt", None)
    prompt_to_send = queued_prompt or user_input

    if prompt_to_send:
        cleaned_prompt = str(prompt_to_send).strip()
        last_sent = st.session_state.get("_last_coach_submission")
        if st.session_state.get("_coach_reply_busy"):
            st.info("Generating coach response...")
        elif cleaned_prompt and cleaned_prompt == last_sent and messages and messages[-1]["role"] == "assistant" and len(messages) >= 2 and messages[-2]["content"] == cleaned_prompt:
            # Ignore duplicate immediate resubmission of the identical prompt.
            pass
        elif cleaned_prompt:
            st.session_state["_coach_reply_busy"] = True
            st.session_state["_last_coach_submission"] = cleaned_prompt
            try:
                messages.append({"role": "user", "content": cleaned_prompt})
                with chat_history_container:
                    with st.chat_message("user"):
                        st.markdown(cleaned_prompt)

                    with st.chat_message("assistant"):
                        with st.spinner("Reviewing your profile, limitations, and workout plan..."):
                            reply = coach.reply(
                                cleaned_prompt,
                                chat_history=messages[:-1],
                                profile=profile,
                                limitations=limitations,
                                analytics=analytics,
                                focus_day=focus_day,
                                speak=speak_replies,
                            )
                        reply_text = re.sub(r"<br\s*/?>", "\n", str(reply["text"]), flags=re.IGNORECASE)
                        st.markdown(reply_text)

                if reply.get("audio_bytes"):
                    with audio_slot:
                        autoplay_audio(reply["audio_bytes"])

                messages.append({"role": "assistant", "content": reply_text})
                if len(messages) > 30:
                    st.session_state["coach_messages"] = messages[-30:]
            finally:
                st.session_state["_coach_reply_busy"] = False

    if len(messages) > 1:
        st.button(
            "Clear Conversation",
            key="clear_coach_chat",
            type="secondary",
            on_click=_clear_coach_history,
        )


def render_coach() -> None:
    render_product_sidebar("AI Coach")
    render_html('<div class="fv-screen-marker fv-narrow-shell"></div>')

    user_id = st.session_state.get("user_id")
    if not user_id:
        st.error("Your session is unavailable.")
        return

    profile, limitations = load_profile_and_limitations(user_id)
    plan = load_active_plan(user_id)
    analytics = compute_plan_analytics(plan)
    focus_day = select_focus_day(plan)

    coach = FitVisionCoachService()
    mode_badge = "Groq Live AI" if coach.using_live_llm else "Offline Context Coach"

    render_html(
        f"""
        <div class="fv-card-header-row">
            <div>
                <div class="fv-eyebrow">FITVISION / PERSONAL TRAINER</div>
                <h1 class="fv-page-heading">FitVision AI Coach</h1>
                <p class="fv-muted">
                    Ask form questions, adapt sessions safely around limitations, or review your training momentum.
                </p>
            </div>
            <span class="fv-duration-pill">{escape(mode_badge)}</span>
        </div>
        """
    )

    with st.expander("Coach Grounding Context (Profile + Active Day)", expanded=False):
        st.code(
            coach.build_user_context(
                profile=profile,
                limitations=limitations,
                analytics=analytics,
                focus_day=focus_day,
            ),
            language="text",
        )

    _render_coach_chat_fragment(
        profile=profile,
        limitations=limitations,
        analytics=analytics,
        focus_day=focus_day,
    )
