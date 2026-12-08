"""Shared image assets, URIs, and rich metadata for all 18 FitVision exercises."""

from __future__ import annotations

import base64
from html import escape
from pathlib import Path
from typing import Any

from PIL import Image
import streamlit as st

from data.exercise_catalog import EXERCISES
from shared.exercise_mapping import EXERCISE_EXECUTION_MAP

APP_DIR = Path(__file__).resolve().parents[1]
ASSET_DIR = APP_DIR / "assets"
THEME_PATH = APP_DIR / "styles" / "theme.css"

EXERCISE_ASSET_IDS = {
    ex["id"]: ex["id"] for ex in EXERCISES
}

# Detailed coaching instructions & muscle focus for the 18 implemented exercises.
EXERCISE_GUIDES: dict[str, dict[str, Any]] = {
    "march_in_place": {
        "muscles": "Hip flexors, calves, core, cardio",
        "equipment": "Bodyweight",
        "cues": [
            "Stand tall with your core lightly braced and arms bent 90 degrees.",
            "Drive alternating knees toward hip height at a steady rhythm.",
            "Land softly on the mid-foot while keeping torso upright.",
        ],
        "camera_tip": "Face the camera straight on from 6–8 ft back so hips and knees stay clearly visible.",
    },
    "standing_knee_raise": {
        "muscles": "Hip flexors, lower abs, glutes (stabilizers)",
        "equipment": "Bodyweight",
        "cues": [
            "Shift weight evenly onto your standing leg before lifting.",
            "Raise one knee toward hip crease without rounding your lower back.",
            "Lower smoothly to neutral before switching sides.",
        ],
        "camera_tip": "Front view works best; keep torso, hips, and knees fully in frame.",
    },
    "low_impact_jumping_jack": {
        "muscles": "Shoulders, calves, inner/outer thighs, cardio",
        "equipment": "Bodyweight",
        "cues": [
            "Step one foot out laterally while sweeping both arms overhead.",
            "Keep at least one foot grounded at all times for low joint impact.",
            "Return hands and feet cleanly to midline before the next rep.",
        ],
        "camera_tip": "Step back far enough so raised wrists and ankles fit inside the video frame.",
    },
    "bodyweight_squat": {
        "muscles": "Quadriceps, glutes, hamstrings, core",
        "equipment": "Bodyweight",
        "cues": [
            "Place feet shoulder-width apart with toes turned slightly out.",
            "Sit hips back and bend knees cleanly over toes until thighs approach parallel.",
            "Drive through mid-foot to stand tall without locking knees sharply.",
        ],
        "camera_tip": "Face 45° or sideways to the camera with full head-to-ankle visibility.",
    },
    "reverse_lunge": {
        "muscles": "Glutes, quadriceps, hamstrings, balance stabilizers",
        "equipment": "Bodyweight",
        "cues": [
            "Step one foot back gently onto the ball of your foot.",
            "Drop your back knee cleanly toward the floor while keeping chest tall.",
            "Push through the front heel to return to a stable standing stance.",
        ],
        "camera_tip": "Stand 7–9 ft back at a slight 45° angle so hips, knees, and ankles stay visible.",
    },
    "wall_sit": {
        "muscles": "Quadriceps, glutes, core",
        "equipment": "Sturdy flat wall",
        "cues": [
            "Slide down the wall until knees bend near 90° and thighs stay braced.",
            "Keep shoulder blades and lower back flat against the wall.",
            "Breathe steadily throughout the timed hold.",
        ],
        "camera_tip": "Position camera at a side view showing shoulder, hip, knee, and ankle.",
    },
    "standing_side_leg_raise": {
        "muscles": "Gluteus medius, hip abductors, core",
        "equipment": "Bodyweight (optional chair support)",
        "cues": [
            "Stand upright without leaning torso heavily to the opposite side.",
            "Lift one straight leg laterally with toes pointing forward.",
            "Pause briefly at top before lowering slowly.",
        ],
        "camera_tip": "Face the camera straight on with feet and hips fully framed.",
    },
    "hamstring_curl": {
        "muscles": "Hamstrings, glutes, calves",
        "equipment": "Bodyweight (optional wall/chair support)",
        "cues": [
            "Keep thighs vertical and parallel as you bend one knee.",
            "Pull heel smoothly back toward glutes without swinging your hip forward.",
            "Lower foot with control to complete each repetition.",
        ],
        "camera_tip": "Use a side or 45° camera angle showing hip, knee, and ankle clearly.",
    },
    "hip_extension": {
        "muscles": "Gluteus maximus, hamstrings, lower back stabilizers",
        "equipment": "Bodyweight (optional chair support)",
        "cues": [
            "Maintain a neutral spine and brace your abs lightly.",
            "Extend one straight leg gently behind you by squeezing the glute.",
            "Avoid overarching your lumbar spine at peak extension.",
        ],
        "camera_tip": "Place camera to your side so leg backward travel is clearly visible.",
    },
    "calf_raise": {
        "muscles": "Gastrocnemius, soleus, ankle stabilizers",
        "equipment": "Bodyweight",
        "cues": [
            "Stand tall with legs straight and feet hip-width apart.",
            "Press evenly through the balls of your feet to lift heels high.",
            "Pause cleanly at top before lowering heels softly.",
        ],
        "camera_tip": "Keep full lower body (hips to ankles) clearly visible from 6–8 ft back.",
    },
    "glute_bridge": {
        "muscles": "Glutes, hamstrings, core",
        "equipment": "Floor / exercise mat",
        "cues": [
            "Lie on your back with knees bent and feet flat hip-width apart.",
            "Drive through heels to lift hips until shoulders, hips, and knees align.",
            "Squeeze glutes gently at top before lowering with control.",
        ],
        "camera_tip": "Side view along the mat showing shoulder, hip, knee, and ankle.",
    },
    "sit_to_stand": {
        "muscles": "Quadriceps, glutes, core (functional strength)",
        "equipment": "Sturdy chair",
        "cues": [
            "Sit tall near the front edge of the chair with feet planted shoulder-width.",
            "Lean slightly forward, press through your feet, and stand smoothly.",
            "Control the descent as you sit back down gently—do not drop quickly.",
        ],
        "camera_tip": "45° or side view of chair and full body gives best tracking.",
    },
    "wall_push_up": {
        "muscles": "Chest, front shoulders, triceps, core",
        "equipment": "Sturdy flat wall",
        "cues": [
            "Place palms slightly wider than shoulders at chest height against the wall.",
            "Keep heels anchored and body straight as you bend elbows toward wall.",
            "Press smoothly back to full arm extension.",
        ],
        "camera_tip": "Side view facing the wall so shoulder, elbow, and wrist stay visible.",
    },
    "knee_push_up": {
        "muscles": "Chest, shoulders, triceps, core",
        "equipment": "Floor / exercise mat",
        "cues": [
            "Form a straight line from shoulders through hips down to your knees.",
            "Lower chest steadily between hands with elbows tucked ~45°.",
            "Press through palms while keeping core braced.",
        ],
        "camera_tip": "Low side camera angle on the mat showing shoulder, elbow, wrist, hip, and knee.",
    },
    "standard_push_up": {
        "muscles": "Pectorals, anterior deltoids, triceps, core",
        "equipment": "Floor / exercise mat",
        "cues": [
            "Brace abs and glutes so shoulders, hips, and ankles stay in one straight plank line.",
            "Lower chest cleanly until elbows pass 90° without hips sagging.",
            "Push away strongly until arms lock softly.",
        ],
        "camera_tip": "Place camera low on the floor facing your side silhouette.",
    },
    "shoulder_press": {
        "muscles": "Deltoids, upper chest, triceps, core",
        "equipment": "Light dumbbells or bodyweight overhead reach",
        "cues": [
            "Start with hands near shoulder height, ribs stacked over hips.",
            "Press smoothly overhead until arms extend nearly straight without flaring ribs.",
            "Lower under control back to shoulder level.",
        ],
        "camera_tip": "Front view showing full torso, elbows, and overhead hands.",
    },
    "biceps_curl": {
        "muscles": "Biceps, forearms",
        "equipment": "Dumbbells / water bottles / bodyweight tension",
        "cues": [
            "Keep upper arms pinned gently close to your ribs throughout each rep.",
            "Curl hands smoothly toward shoulders without swinging your back.",
            "Lower smoothly to full arm extension.",
        ],
        "camera_tip": "Front or slight 45° angle showing shoulders, elbows, wrists, and hips.",
    },
    "plank": {
        "muscles": "Transverse abdominis, rectus abdominis, shoulders, glutes",
        "equipment": "Floor / exercise mat",
        "cues": [
            "Stack elbows or palms cleanly beneath shoulders with neck neutral.",
            "Draw belly button gently in toward spine and squeeze glutes.",
            "Hold a clean horizontal line from head to ankles while breathing steadily.",
        ],
        "camera_tip": "Side view along the mat capturing shoulder, hip, knee, and ankle.",
    },
}


@st.cache_resource(show_spinner=False)
def load_brand_icon() -> Any:
    """Return actual FitVision logo image for Streamlit page favicon, falling back safely."""
    logo_path = ASSET_DIR / "brand" / "logo.webp"
    if logo_path.exists():
        try:
            return Image.open(logo_path)
        except Exception:
            pass
    return "🏋️"


def exercise_image_html(
    image_uri: str,
    alt: str,
    *,
    cls: str = "fv-ex-card-img",
) -> str:
    """Render proportional exercise image HTML with a clean fallback when unavailable."""
    safe_alt = escape(alt or "FitVision Exercise")
    if image_uri:
        return (
            f'<img src="{image_uri}" alt="{safe_alt}" class="{escape(cls)}" '
            'loading="lazy" onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'flex\';" />'
            f'<div class="fv-ex-img-fallback" style="display:none;"><span>FITVISION</span><small>{safe_alt}</small></div>'
        )
    return f'<div class="fv-ex-img-fallback"><span>FITVISION</span><small>{safe_alt}</small></div>'


@st.cache_resource(max_entries=64, show_spinner=False)
def asset_data_uri(relative_path: str, max_width: int = 1280) -> str:
    """Return a local static app asset encoded cleanly as a fast browser-safe data URI."""
    path = ASSET_DIR / relative_path
    if not path.exists():
        return ""

    raw_bytes = path.read_bytes()
    suffix = path.suffix.lower()

    # Compact large PNGs in memory to lightweight WebP once per process so UI reruns stay fast.
    if len(raw_bytes) > 300_000 and suffix in {".png", ".jpg", ".jpeg"}:
        try:
            from io import BytesIO

            with Image.open(BytesIO(raw_bytes)) as img:
                if img.width > max_width:
                    new_h = max(1, int(round(img.height * (max_width / img.width))))
                    img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
                buf = BytesIO()
                img.save(buf, format="WEBP", quality=82, method=4)
                encoded = base64.b64encode(buf.getvalue()).decode("ascii")
                return f"data:image/webp;base64,{encoded}"
        except Exception:
            pass

    if suffix == ".webp":
        mime = "image/webp"
    elif suffix in {".jpg", ".jpeg"}:
        mime = "image/jpeg"
    else:
        mime = "image/png"

    encoded = base64.b64encode(raw_bytes).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def exercise_image_uri(exercise_id: str) -> str:
    """Return the exercise illustration WebP data URI for any known exercise ID."""
    asset_id = EXERCISE_ASSET_IDS.get(exercise_id, exercise_id)
    return asset_data_uri(f"exercises/{asset_id}.webp")


@st.cache_data(ttl=3600, max_entries=32, show_spinner=False)
def get_exercise_catalog_item(exercise_id: str) -> dict[str, Any]:
    """Return merged catalog + execution spec + guide details for one exercise."""
    base = next((ex for ex in EXERCISES if ex["id"] == exercise_id), None) or {
        "id": exercise_id,
        "name": exercise_id.replace("_", " ").title(),
        "category": "general",
        "difficulty": 2,
        "measurement_type": "reps",
        "camera_view": "front",
        "required_landmarks": ["hips", "knees"],
        "impact_level": 0,
        "knee_flexion_level": 0,
        "hip_load_level": 0,
        "shoulder_overhead_required": False,
        "wrist_weight_bearing": False,
        "back_load_level": 0,
        "ankle_load_level": 0,
        "floor_required": False,
        "single_leg": False,
    }
    spec = EXERCISE_EXECUTION_MAP.get(exercise_id)
    guide = EXERCISE_GUIDES.get(exercise_id, {})
    return {
        **base,
        "trainer_type": spec.trainer_exercise_type if spec else base["name"],
        "muscles": guide.get("muscles", "Full body functional movement"),
        "equipment": guide.get("equipment", "Bodyweight"),
        "cues": guide.get("cues", ["Move smoothly with steady breathing and control."]),
        "camera_tip": guide.get(
            "camera_tip",
            "Position camera 6–8 ft away so working joints stay inside the frame.",
        ),
        "image_uri": exercise_image_uri(exercise_id),
    }
