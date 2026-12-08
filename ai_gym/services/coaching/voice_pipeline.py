import time
import streamlit as st


class VoicePipeline:
    def __init__(self, llm, tts):
        self.llm = llm
        self.tts = tts
        self.last_spoken_at = 0

    def _find_form_issue(self, exercise, metrics):
        if "issue" in metrics:
            return metrics["issue"]

        if metrics.get("tracking_state") == "body_not_visible":
            status = str(metrics.get("status") or "").strip()
            return status or "Step back so your full working joints are visible in frame."

        if exercise == "Squats":
            depth = metrics.get("depth_status", "")
            hip_angle = metrics.get("hip_angle")
            if depth == "TOO HIGH":
                return "Lower your hips a little deeper into the squat."
            if isinstance(hip_angle, (int, float)) and hip_angle < 65:
                return "Keep your chest proud rather than leaning too far forward."

        elif exercise == "Push-ups":
            alignment = metrics.get("body_alignment", "")
            hip_status = metrics.get("hip_status", "")
            if alignment == "Adjust body":
                return "Keep your torso and legs aligned in one straight line."
            if hip_status == "SAGGING/PIKED":
                return "Brace your core so your hips stay level during the push-up."

        elif exercise == "Biceps Curls (Dumbbell)":
            swing = metrics.get("swing_status", "")
            shoulder = metrics.get("shoulder_status", "")
            if swing == "SWINGING":
                return "Keep your torso steady instead of swinging the weight."
            if shoulder == "ELBOW DRIFTING":
                return "Pin your upper arm close to your ribs as you curl."

        elif exercise == "Shoulder Press":
            back_arch = metrics.get("back_arch_status", "")
            if back_arch == "Check posture":
                return "Brace your core and keep your ribs stacked over your hips."

        elif exercise == "Knee Push-Ups":
            align_status = metrics.get("alignment_status", "")
            if align_status == "Relaxed alignment":
                return "Squeeze your glutes to keep a straight line from shoulders to knees."

        return None

    def process_event(self, event, exercise, metrics):
        issue = self._find_form_issue(exercise, metrics)

        now = time.time()

        is_major_issue = event in ["workout_started", "set_completed", "workout_completed"]

        if not is_major_issue:
            if not issue:
                return None
            
            if now - self.last_spoken_at < 5:
                return None
            
        text = self.llm.give_feedback(event, issue)
        voice = self.tts.speak(text)

        self.last_spoken_at = now

        return voice, text
    

def autoplay_audio(audio_bytes):
    if not audio_bytes:
        return

    # Halt any active browser SpeechSynthesis cue before playing gTTS audio
    # so only one coaching voice speaks at any moment.
    st.html(
        """
        <script>
        try {
            if (window.speechSynthesis) {
                window.speechSynthesis.cancel();
            }
            if (window.__fitvisionVoice && typeof window.__fitvisionVoice.clear === "function") {
                window.__fitvisionVoice.clear();
            }
        } catch (_e) {}
        </script>
        <style>[data-testid='stAudio'] {display: none;}</style>
        """
    )

    st.audio(audio_bytes, format="audio/mp3", autoplay=True)