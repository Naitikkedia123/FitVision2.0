"""Exercise-specific spoken coaching instruction library covering all 18 FitVision exercises."""

from __future__ import annotations

from typing import Any

# Canonical catalog exercise IDs aligned with shared/exercise_mapping.py
CANONICAL_EXERCISE_ALIASES: dict[str, str] = {
    "March in Place": "march_in_place",
    "Standing Knee Raises": "standing_knee_raise",
    "Standing Knee Raise": "standing_knee_raise",
    "Low-Impact Jumping Jacks": "low_impact_jumping_jack",
    "Low-Impact Jumping Jack": "low_impact_jumping_jack",
    "Squats": "bodyweight_squat",
    "Bodyweight Squat": "bodyweight_squat",
    "Lunges": "reverse_lunge",
    "Reverse Lunge": "reverse_lunge",
    "Wall Sits": "wall_sit",
    "Wall Sit": "wall_sit",
    "Standing Side Leg Raises": "standing_side_leg_raise",
    "Standing Side Leg Raise": "standing_side_leg_raise",
    "Standing Hamstring Curls": "hamstring_curl",
    "Standing Hamstring Curl": "hamstring_curl",
    "Standing Hip Extensions": "hip_extension",
    "Standing Hip Extension": "hip_extension",
    "Calf Raises": "calf_raise",
    "Calf Raise": "calf_raise",
    "Glute Bridges": "glute_bridge",
    "Glute Bridge": "glute_bridge",
    "Sit-to-Stands": "sit_to_stand",
    "Sit to Stand": "sit_to_stand",
    "Wall Push-Ups": "wall_push_up",
    "Wall Push-Up": "wall_push_up",
    "Knee Push-Ups": "knee_push_up",
    "Knee Push-Up": "knee_push_up",
    "Push-ups": "standard_push_up",
    "Standard Push-Up": "standard_push_up",
    "Shoulder Press": "shoulder_press",
    "Biceps Curls (Dumbbell)": "biceps_curl",
    "Biceps Curl": "biceps_curl",
    "Planks": "plank",
    "Plank": "plank",
}

GOAL_PHRASES: dict[str, str] = {
    "general_fitness": "overall movement quality",
    "weight_management": "steady calorie burn and clean tempo",
    "strength": "strong, controlled muscle tension",
    "endurance": "consistent breathing and stamina",
}


def resolve_exercise_id(exercise_or_id: str | None) -> str:
    """Resolve either trainer exercise type or catalog ID to canonical snake_case ID."""
    raw = str(exercise_or_id or "").strip()
    if not raw:
        return "bodyweight_squat"
    if raw in CANONICAL_EXERCISE_ALIASES:
        return CANONICAL_EXERCISE_ALIASES[raw]
    lowered = raw.lower().replace("-", "_").replace(" ", "_")
    return lowered


def _profile_context(context: dict[str, Any] | None) -> dict[str, str]:
    ctx = context or {}
    name = str(ctx.get("first_name") or "").strip()
    goal_raw = str(ctx.get("goal") or "general_fitness").strip().lower()
    level = int(ctx.get("fitness_level") or 3)
    level_cue = (
        "Take your time and move comfortably"
        if level <= 2
        else ("Keep crisp form throughout every rep" if level >= 4 else "Maintain smooth, controlled tempo")
    )
    return {
        "name_prefix": f"{name}, " if name else "",
        "name_suffix": f", {name}" if name else "",
        "goal_phrase": GOAL_PHRASES.get(goal_raw, "controlled movement"),
        "level_cue": level_cue,
    }


EXERCISE_COACHING_SCRIPTS: dict[str, dict[str, Any]] = {
    "march_in_place": {
        "name": "March in Place",
        "is_timed": True,
        "camera_cue": [
            "Face the camera straight on from six feet back so your hips and knees are fully visible.",
            "Step back slightly into a front-facing stance so both knees track cleanly in frame.",
        ],
        "exercise_start": [
            "{name_prefix}let's begin Marching in Place for {goal_phrase}. Stand tall and lift each knee smoothly.",
            "Starting Set {set_num} of March in Place. Keep your core lightly braced and pump your arms rhythmically.",
            "Step into frame for Marching in Place. Aim for steady alternating knee lifts with soft landings.",
        ],
        "first_active": [
            "Great rhythm! Keep driving alternate knees cleanly up toward hip height.",
            "Tracking active—keep your chest tall and breathing steady.",
        ],
        "milestones": [
            "Nice work{name_suffix}, keep marching steadily and stay light on your feet.",
            "Right on pace! Maintain that upright posture through the core.",
            "Strong stamina—finish these final seconds with clean knee drive.",
        ],
        "form_cues": {
            "visibility": "Your knees moved out of camera view. Face straight ahead with legs visible.",
        },
        "set_complete": [
            "Marching set {set_num} complete{name_suffix}! Catch a calm breath during your rest.",
            "Great cardio effort on Set {set_num}. Shake your legs gently while resting.",
        ],
    },
    "standing_knee_raise": {
        "name": "Standing Knee Raise",
        "is_timed": False,
        "camera_cue": [
            "Face front toward the camera with both hips and knees clearly in view.",
            "Step slightly back facing the lens so every knee lift registers smoothly.",
        ],
        "exercise_start": [
            "{name_prefix}starting Standing Knee Raises. Stand tall, brace your lower abs, and raise one knee at a time.",
            "Set {set_num} of Standing Knee Raises begins now. {level_cue} without rounding your lower back.",
            "Ready for Standing Knee Raises—drive each knee smoothly upward toward hip crease.",
        ],
        "first_active": [
            "Good start! Keep your standing leg balanced and shoulders level.",
            "First raise locked in—control the lowering phase just as smoothly.",
        ],
        "milestones": [
            "Smooth work{name_suffix}! Keep torso upright as you alternate sides.",
            "Halfway through this set—steady core, clean knee height.",
            "Strong control! Just a few controlled knee raises left.",
        ],
        "form_cues": {
            "visibility": "Keep both hips and knees centered inside the front camera view.",
        },
        "set_complete": [
            "Standing Knee Raise set {set_num} finished! Relax your hip flexors and breathe steadily.",
            "Nice balance work{name_suffix}. Take a short rest before the next set.",
        ],
    },
    "low_impact_jumping_jack": {
        "name": "Low-Impact Jumping Jack",
        "is_timed": False,
        "camera_cue": [
            "Step back so your full wingspan overhead and both ankles fit cleanly inside the camera frame.",
            "Center yourself facing front with plenty of headroom above raised hands.",
        ],
        "exercise_start": [
            "{name_prefix}let's open with Low-Impact Jumping Jacks. Step laterally while reaching both arms overhead.",
            "Set {set_num} of Low-Impact Jumping Jacks—keep at least one foot grounded for smooth, joint-friendly movement.",
            "Starting Low-Impact Jumping Jacks for {goal_phrase}. Open wide with control and return cleanly to center.",
        ],
        "first_active": [
            "Clean first jack! Coordinate your side step and overhead reach together.",
            "Nice smooth start—keep your knees soft as you step wide.",
        ],
        "milestones": [
            "Great tempo{name_suffix}! Keep your shoulders relaxed away from your ears.",
            "Stay rhythmic and light on your feet as you sweep overhead.",
            "Strong finish ahead—keep full arm extension on these last reps.",
        ],
        "form_cues": {
            "visibility": "Step slightly farther back so both shoulders and ankles stay clearly visible.",
        },
        "set_complete": [
            "Low-Impact Jumping Jack set {set_num} done! Take a relaxing breath.",
            "Awesome energy{name_suffix}! Let your heart rate settle during rest.",
        ],
    },
    "bodyweight_squat": {
        "name": "Bodyweight Squat",
        "is_timed": False,
        "camera_cue": [
            "Turn 45 degrees or sideways to the camera so your hips, knees, and ankles stay in view.",
            "Step back into a side profile view so squat depth is tracked accurately.",
        ],
        "exercise_start": [
            "{name_prefix}let's begin Bodyweight Squats. Place feet shoulder-width apart and sit hips smoothly back.",
            "Set {set_num} of Bodyweight Squats. Keep weight balanced across your mid-foot and chest proud.",
            "Starting Bodyweight Squats for {goal_phrase}. {level_cue} at the bottom of every rep.",
        ],
        "first_active": [
            "Solid first squat! Keep tracking knees in line with toes.",
            "Great opening rep—drive steadily through the floor as you stand tall.",
        ],
        "milestones": [
            "Nice depth and rhythm{name_suffix}. Keep your chest proud.",
            "Halfway through this squat set—stay controlled on the descent.",
            "Strong legs{name_suffix}! Finish these last squats with full stand-up extension.",
        ],
        "form_cues": {
            "forward_lean": "Keep your chest proud rather than leaning too far forward at the bottom.",
            "shallow_depth": "Lower your hips a little deeper into the squat while keeping heels grounded.",
            "visibility": "Turn slightly toward a side profile so hips, knees, and ankles stay clear.",
        },
        "set_complete": [
            "Squat set {set_num} complete{name_suffix}! Shake out your legs and take your rest.",
            "Great strength work on Set {set_num}. Breathe deep during your recovery break.",
        ],
    },
    "reverse_lunge": {
        "name": "Reverse Lunge",
        "is_timed": False,
        "camera_cue": [
            "Stand seven feet back facing front or slightly angled so hips, knees, and feet remain visible.",
            "Adjust your distance so both legs stay in frame when you step backward.",
        ],
        "exercise_start": [
            "{name_prefix}let's begin your Reverse Lunges. Step back softly onto the ball of your foot and keep movement controlled.",
            "Set {set_num} of Reverse Lunges. Lower your back knee smoothly while keeping your torso upright.",
            "Starting Reverse Lunges for {goal_phrase}. Press cleanly through your front heel to return tall.",
        ],
        "first_active": [
            "Good start! Maintain your balance as you alternate legs.",
            "Clean first lunge—keep your front knee steady over your ankle.",
        ],
        "milestones": [
            "Nice work{name_suffix}, keep your movement smooth and balanced.",
            "Great stability through the hips—stay tall through your torso.",
            "Almost there—power smoothly through your front heel on these final lunges.",
        ],
        "form_cues": {
            "visibility": "Your legs moved partially out of view. Take one small step forward or back to center in frame.",
        },
        "set_complete": [
            "Reverse Lunge set {set_num} complete{name_suffix}! Take a short rest and hydrate.",
            "Excellent balance and leg control on Set {set_num}. Enjoy your recovery pause.",
        ],
    },
    "wall_sit": {
        "name": "Wall Sit",
        "is_timed": True,
        "camera_cue": [
            "Position your camera to the side so your shoulder, hip, knee, and ankle form a clear profile.",
            "Place your phone sideways along the wall with your full lower body visible.",
        ],
        "exercise_start": [
            "{name_prefix}slide cleanly into your Wall Sit. Press your back flat against the wall and breathe steadily.",
            "Set {set_num} of Wall Sit begins. Bend knees near ninety degrees and hold strong.",
            "Ready for Wall Sit—anchor your heels and keep your shoulders relaxed against the wall.",
        ],
        "first_active": [
            "Hold timer active! Keep breathing evenly and tension steady in your quads.",
            "Great wall position locked in—stay calm and keep knees stacked above ankles.",
        ],
        "milestones": [
            "Steady hold{name_suffix}! Keep your lower back gently pressed to the wall.",
            "Halfway through the hold—relax your hands off your thighs and stay strong.",
            "Final seconds of your Wall Sit—hold your depth all the way to the bell.",
        ],
        "form_cues": {
            "visibility": "Keep your hip, knee, and ankle visible in side view so the hold timer stays active.",
        },
        "set_complete": [
            "Wall Sit set {set_num} complete{name_suffix}! Stand smoothly and shake out those quads.",
            "Tough isometric hold finished! Take your recovery rest before the next round.",
        ],
    },
    "standing_side_leg_raise": {
        "name": "Standing Side Leg Raise",
        "is_timed": False,
        "camera_cue": [
            "Face the camera straight on with room on both sides to extend your leg laterally.",
            "Step back slightly facing the lens so hips and feet are fully visible.",
        ],
        "exercise_start": [
            "{name_prefix}starting Standing Side Leg Raises. Stand tall without leaning sideways as you lift.",
            "Set {set_num} of Standing Side Leg Raises. Point toes forward and squeeze outer glutes gently.",
            "Let's build hip stability with Standing Side Leg Raises. Lift smooth, pause briefly, and lower slowly.",
        ],
        "first_active": [
            "Clean first side raise! Keep your torso upright and core steady.",
            "Nice control—avoid hiking your hip as the leg lifts outward.",
        ],
        "milestones": [
            "Strong outer-hip control{name_suffix}! Keep movements slow and deliberate.",
            "Great balance! Keep your supporting knee soft and steady.",
            "Finish strong with clean, unhurried raises on these last reps.",
        ],
        "form_cues": {
            "visibility": "Step inside the center of the camera view so both hips and feet stay clearly framed.",
        },
        "set_complete": [
            "Standing Side Leg Raise set {set_num} finished! Relax your hips during rest.",
            "Nice hip stability work{name_suffix}. Take a brief breather.",
        ],
    },
    "hamstring_curl": {
        "name": "Standing Hamstring Curl",
        "is_timed": False,
        "camera_cue": [
            "Stand at a slight side angle so the camera clearly tracks your heel curling behind you.",
            "Use a 45-degree or side angle with hips, knees, and ankles in view.",
        ],
        "exercise_start": [
            "{name_prefix}begin Standing Hamstring Curls. Keep knees aligned and smoothly pull your heel toward glutes.",
            "Set {set_num} of Hamstring Curls. Use a chair or wall lightly if needed for balance.",
            "Starting Standing Hamstring Curls—focus on squeezing the back of the thigh cleanly.",
        ],
        "first_active": [
            "Good first curl! Keep both thighs parallel without swinging your hip forward.",
            "Tracking active—lower your foot smoothly after every curl.",
        ],
        "milestones": [
            "Steady rhythm{name_suffix}! Feel the hamstring engage without rushing the drop.",
            "Halfway there—keep standing tall with chest open.",
            "Just a few clean curls left to finish this set strong.",
        ],
        "form_cues": {
            "visibility": "Turn slightly sideways so your knee flexion and heel lift stay visible to the camera.",
        },
        "set_complete": [
            "Hamstring Curl set {set_num} complete{name_suffix}! Take a short break and breathe.",
            "Great posterior-chain focus on Set {set_num}. Enjoy your recovery pause.",
        ],
    },
    "hip_extension": {
        "name": "Standing Hip Extension",
        "is_timed": False,
        "camera_cue": [
            "Position yourself sideways to the camera so leg extension behind you is clearly visible.",
            "Keep full lower body framed in side profile.",
        ],
        "exercise_start": [
            "{name_prefix}starting Standing Hip Extensions. Brace your core and glide one straight leg back.",
            "Set {set_num} of Standing Hip Extensions. Squeeze the glute without overarching your lower back.",
            "Ready for Hip Extensions for {goal_phrase}. Move calmly and keep your pelvis square.",
        ],
        "first_active": [
            "Nice first extension! Keep ribs tucked down so your glutes do the work.",
            "Great start—return gently to neutral before the next rep.",
        ],
        "milestones": [
            "Clean glute control{name_suffix}! Avoid leaning forward too far as your leg extends.",
            "Halfway through this set—smooth extensions and neutral spine.",
            "Strong glute finish—keep these last extensions controlled.",
        ],
        "form_cues": {
            "visibility": "Show your full side profile from hips to ankles so backward leg travel is detected.",
        },
        "set_complete": [
            "Hip Extension set {set_num} complete! Relax your lower back and prepare for the next round.",
            "Smooth glute work{name_suffix}! Take your short recovery pause.",
        ],
    },
    "calf_raise": {
        "name": "Calf Raises",
        "is_timed": False,
        "camera_cue": [
            "Step back so both knees and ankles remain completely visible above the bottom edge.",
            "Show straight legs from hips down to feet in frame.",
        ],
        "exercise_start": [
            "{name_prefix}let's do Calf Raises. Stand upright, press through the balls of your feet, and lift heels high.",
            "Set {set_num} of Calf Raises. Pause cleanly at peak height and lower heels with control.",
            "Starting Calf Raises—keep legs straight and balance steady throughout every rep.",
        ],
        "first_active": [
            "Good lift! Get a crisp pause at the top before lowering slowly.",
            "Nice first calf raise—stay tall without bending your knees.",
        ],
        "milestones": [
            "Great calf burn{name_suffix}! Smooth lift up, controlled lower down.",
            "Halfway through this set—push evenly across all five toes.",
            "Strong ankles and calves—finish the final reps cleanly.",
        ],
        "form_cues": {
            "visibility": "Keep both knees and ankles clearly visible inside the bottom of the camera frame.",
            "geometry": "Stand tall with straight legs so the ankle lift registers cleanly.",
        },
        "set_complete": [
            "Calf Raise set {set_num} done{name_suffix}! Shake out your ankles gently during rest.",
            "Solid Set {set_num} completed! Rest briefly before moving on.",
        ],
    },
    "glute_bridge": {
        "name": "Glute Bridge",
        "is_timed": False,
        "camera_cue": [
            "Place the camera low facing your side along the floor mat, showing shoulder, hip, knee, and ankle.",
            "Adjust your mat sideways in view so hip elevation tracks clearly.",
        ],
        "exercise_start": [
            "{name_prefix}get comfortable on your back for Glute Bridges. Knees bent, feet planted hip-width apart.",
            "Set {set_num} of Glute Bridges begins. Drive through your heels and lift hips steadily.",
            "Starting Glute Bridges—squeeze glutes smoothly at the top without flaring your ribs.",
        ],
        "first_active": [
            "Nice bridge! Hold that strong top alignment for a beat before lowering.",
            "First rep logged—keep your feet flat and neck relaxed on the floor.",
        ],
        "milestones": [
            "Great glute engagement{name_suffix}! Control every lower back to the mat.",
            "Halfway through Set {set_num}—keep shoulder, hip, and knee forming a clean line.",
            "Strong final push—lift cleanly through your heels on these last bridges.",
        ],
        "form_cues": {
            "visibility": "Lower the camera closer to mat height in a side view covering shoulder to ankle.",
        },
        "set_complete": [
            "Glute Bridge set {set_num} complete{name_suffix}! Hug knees lightly or rest flat between sets.",
            "Great glute work on Set {set_num}. Enjoy your recovery pause.",
        ],
    },
    "sit_to_stand": {
        "name": "Sit to Stand",
        "is_timed": False,
        "camera_cue": [
            "Angle your camera at 45 degrees or sideways to the chair so hips and knees stay visible.",
            "Check that both sitting and full standing posture remain inside the frame.",
        ],
        "exercise_start": [
            "{name_prefix}let's start Sit to Stand. Sit tall near the chair edge, lean slightly forward, and stand smoothly.",
            "Set {set_num} of Sit to Stand. Control the descent gently onto the chair—no dropping down quickly.",
            "Starting functional Sit to Stands for {goal_phrase}. Drive evenly through both heels.",
        ],
        "first_active": [
            "Great first rep! Smooth stand-up and gentle tap back onto the seat.",
            "Nice form—keep knees tracking naturally over your feet.",
        ],
        "milestones": [
            "Consistent power{name_suffix}! Stay tall as you finish each stand.",
            "Halfway there—lower smoothly onto the seat on every repetition.",
            "Strong finish ahead—stand crisp and controlled on these last reps.",
        ],
        "form_cues": {
            "visibility": "Show a clear 45-degree or side view of the chair and your full body.",
        },
        "set_complete": [
            "Sit to Stand set {set_num} complete! Catch your breath comfortably.",
            "Great functional leg work{name_suffix}! Take your short rest.",
        ],
    },
    "wall_push_up": {
        "name": "Wall Push-Up",
        "is_timed": False,
        "camera_cue": [
            "Set the camera sideways facing the wall so your shoulder, elbow, wrist, and torso are clear.",
            "Frame your side silhouette from head to hips against the wall.",
        ],
        "exercise_start": [
            "{name_prefix}starting Wall Push-Ups. Place palms chest-height on the wall and keep your body in one straight line.",
            "Set {set_num} of Wall Push-Ups. Lower chest calmly toward the wall and press back to full arm extension.",
            "Ready for Wall Push-Ups. Keep your heels grounded and core braced smoothly.",
        ],
        "first_active": [
            "Clean first wall push-up! Keep elbows tucked comfortably at forty-five degrees.",
            "Great control—maintain a straight torso without bending at the waist.",
        ],
        "milestones": [
            "Smooth pushing rhythm{name_suffix}! Keep breathing out as you press away.",
            "Halfway through Set {set_num}—keep shoulders steady away from your ears.",
            "Almost complete—finish these last presses smoothly.",
        ],
        "form_cues": {
            "visibility": "Angle the camera toward your side profile so shoulder, elbow, and wrist stay clearly visible.",
        },
        "set_complete": [
            "Wall Push-Up set {set_num} complete{name_suffix}! Shake out your arms and shoulders during rest.",
            "Great upper-body control on Set {set_num}. Enjoy your recovery pause.",
        ],
    },
    "knee_push_up": {
        "name": "Knee Push-Ups",
        "is_timed": False,
        "camera_cue": [
            "Place your camera low on the floor in side view covering shoulder, elbow, hip, and knee.",
            "Ensure your side mat profile stays fully framed.",
        ],
        "exercise_start": [
            "{name_prefix}let's move into Knee Push-Ups. Form a straight line from shoulders through hips to your knees.",
            "Set {set_num} of Knee Push-Ups. Lower chest cleanly between your hands and press through your palms.",
            "Starting Knee Push-Ups—keep your neck neutral and abs lightly braced.",
        ],
        "first_active": [
            "Great opening rep! Keep your hips gliding smoothly with your chest.",
            "Good start—tuck elbows slightly rather than flaring them wide.",
        ],
        "milestones": [
            "Strong pressing{name_suffix}! Keep your core engaged through every rep.",
            "Halfway through Set {set_num}—steady descent, strong press up.",
            "Just a few solid Knee Push-Ups left—stay locked in through your core.",
        ],
        "form_cues": {
            "alignment": "Squeeze your glutes and brace your core to keep a straight line from shoulders to knees.",
            "visibility": "Keep shoulders, elbows, hips, and knees clear in low side camera view.",
        },
        "set_complete": [
            "Knee Push-Up set {set_num} finished! Roll your shoulders back gently and breathe.",
            "Strong upper-body work{name_suffix}! Rest well before the next set.",
        ],
    },
    "standard_push_up": {
        "name": "Push-Ups",
        "is_timed": False,
        "camera_cue": [
            "Set your camera low facing your side plank line from shoulders through ankles.",
            "Confirm shoulder, elbow, wrist, hip, and ankle fit inside the horizontal mat view.",
        ],
        "exercise_start": [
            "{name_prefix}let's hit Standard Push-Ups. Stack hands cleanly under shoulders and brace your full plank.",
            "Set {set_num} of Push-Ups begins. Lower chest smoothly with elbows around forty-five degrees and press strong.",
            "Starting Push-Ups for {goal_phrase}. Keep shoulders, hips, and heels moving together as one unit.",
        ],
        "first_active": [
            "Powerful first push-up! Keep that plank tight between reps.",
            "Great opening depth—drive evenly through your palms to lockout.",
        ],
        "milestones": [
            "Strong reps{name_suffix}! Keep hips level and avoid dropping your head.",
            "Halfway through Set {set_num}—smooth tempo all the way down and up.",
            "Finish strong on these final push-ups—lock in your core!",
        ],
        "form_cues": {
            "hip_sag": "Brace your core and squeeze glutes so your hips stay level without sagging.",
            "body_alignment": "Keep your torso and legs aligned in one straight plank line.",
            "visibility": "Lower the camera facing your side mat line so shoulder to ankle stays clearly visible.",
        },
        "set_complete": [
            "Push-Up set {set_num} complete{name_suffix}! Shake out your wrists and breathe deep.",
            "Serious upper-body effort on Set {set_num}! Take your recovery rest.",
        ],
    },
    "shoulder_press": {
        "name": "Shoulder Press",
        "is_timed": False,
        "camera_cue": [
            "Face front toward the camera with space overhead so raised hands stay fully inside the frame.",
            "Step back slightly facing front so hips, shoulders, elbows, and wrists remain visible.",
        ],
        "exercise_start": [
            "{name_prefix}starting Shoulder Press. Hold hands near shoulder height, stack ribs over hips, and press overhead.",
            "Set {set_num} of Shoulder Press. Exhale gently as arms extend up without arching your lower back.",
            "Ready for Shoulder Press. {level_cue} on both the press and controlled lowering.",
        ],
        "first_active": [
            "Clean first press! Keep shoulders down away from your ears at lockout.",
            "Good opener—lower weights calmly back toward your shoulders.",
        ],
        "milestones": [
            "Steady overhead strength{name_suffix}! Keep ribs stacked tight.",
            "Halfway through Set {set_num}—smooth vertical path overhead.",
            "Final reps ahead—control each overhead reach without leaning back.",
        ],
        "form_cues": {
            "back_arch": "Brace your core and stack your ribs cleanly over your hips instead of leaning back.",
            "visibility": "Step slightly back facing front so shoulders, elbows, and raised wrists fit clearly.",
        },
        "set_complete": [
            "Shoulder Press set {set_num} done{name_suffix}! Lower arms gently and roll shoulders out.",
            "Nice overhead control on Set {set_num}. Enjoy your rest period.",
        ],
    },
    "biceps_curl": {
        "name": "Biceps Curls",
        "is_timed": False,
        "camera_cue": [
            "Face the camera straight on or at a slight 45-degree angle with shoulders, elbows, wrists, and hips visible.",
            "Step back cleanly so curling forearms and torso stay framed.",
        ],
        "exercise_start": [
            "{name_prefix}starting Biceps Curls. Pin upper arms gently near your ribs and curl smoothly.",
            "Set {set_num} of Biceps Curls begins. Avoid swinging your torso and lower slowly to full extension.",
            "Ready for Biceps Curls for {goal_phrase}. Keep elbows quiet and squeeze biceps cleanly at top.",
        ],
        "first_active": [
            "Nice clean curl! Keep elbows anchored beside your ribs.",
            "Good start—control the lowering phase all the way down.",
        ],
        "milestones": [
            "Great arm tension{name_suffix}! Keep torso completely steady.",
            "Halfway through Set {set_num}—strict curls without momentum.",
            "Strong burn—finish these last reps with pure bicep control.",
        ],
        "form_cues": {
            "swinging": "Steady your torso and keep hips quiet instead of swinging the weight.",
            "elbow_drift": "Pin your upper arms closer to your ribs rather than letting elbows drift forward.",
            "visibility": "Show shoulders, elbows, wrists, and hips cleanly facing the camera.",
        },
        "set_complete": [
            "Biceps Curl set {set_num} complete{name_suffix}! Relax your grip and shake out your arms.",
            "Solid Set {set_num} done! Take a short rest before the next round.",
        ],
    },
    "plank": {
        "name": "Plank",
        "is_timed": True,
        "camera_cue": [
            "Position your camera low facing your side along the floor mat so shoulder, hip, knee, and ankle show cleanly.",
            "Check your full horizontal plank line fits inside the side camera angle.",
        ],
        "exercise_start": [
            "{name_prefix}drop cleanly into your Plank. Stack elbows under shoulders, draw abs in, and hold steady.",
            "Set {set_num} of Plank hold begins. Keep neck long and squeeze glutes subtly for spinal alignment.",
            "Ready for your Plank hold—breathe slowly through your nose while locking a flat torso line.",
        ],
        "first_active": [
            "Plank timer active! Hold steady alignment and smooth nasal breathing.",
            "Locked in—push the floor away lightly through your forearms.",
        ],
        "milestones": [
            "Rock-solid plank{name_suffix}! Keep hips aligned right between shoulders and ankles.",
            "Halfway through the hold—don't let your lower back dip.",
            "Last few seconds of your Plank—hold strong until completion!",
        ],
        "form_cues": {
            "visibility": "Keep your full side mat line from shoulders to ankles visible so hold timing stays active.",
        },
        "set_complete": [
            "Plank set {set_num} finished{name_suffix}! Lower knees gently and catch your breath.",
            "Awesome core hold on Set {set_num}! Rest well before the next hold.",
        ],
    },
}


def pick_non_repeating_variant(
    variants: list[str],
    recent_messages: list[str],
    *,
    fmt_kwargs: dict[str, Any] | None = None,
    seed_offset: int = 0,
) -> str:
    """Deterministically choose an unrepeated message variant given recent spoken lines."""
    if not variants:
        return ""
    kwargs = fmt_kwargs or {}
    rendered = [v.format(**kwargs) for v in variants]
    recent_set = set(recent_messages[-6:])

    ordered = rendered[seed_offset % len(rendered) :] + rendered[: seed_offset % len(rendered)]
    for candidate in ordered:
        if candidate not in recent_set:
            return candidate
    # If all variants appeared recently, avoid back-to-back exact duplicate.
    last = recent_messages[-1] if recent_messages else None
    for candidate in ordered:
        if candidate != last:
            return candidate
    return ordered[0]


def get_exercise_coaching_text(
    exercise_or_id: str | None,
    event: str,
    *,
    profile_context: dict[str, Any] | None = None,
    recent_messages: list[str] | None = None,
    set_num: int = 1,
    target_sets: int = 1,
    completed_count: int = 0,
    target_count: int = 0,
    rest_seconds: int = 45,
    form_key: str | None = None,
    next_exercise_name: str | None = None,
    seed_offset: int = 0,
) -> str:
    """Return personalized, exercise-specific coaching phrasing for any workout event."""
    ex_id = resolve_exercise_id(exercise_or_id)
    script = EXERCISE_COACHING_SCRIPTS.get(ex_id) or EXERCISE_COACHING_SCRIPTS["bodyweight_squat"]
    recent = list(recent_messages or [])
    pctx = _profile_context(profile_context)
    fmt = {
        **pctx,
        "exercise_name": script["name"],
        "set_num": int(set_num),
        "target_sets": int(target_sets),
        "next_set": min(int(target_sets), int(set_num) + 1),
        "completed": int(completed_count),
        "target": int(target_count),
        "remaining": max(0, int(target_count) - int(completed_count)),
        "rest_seconds": int(rest_seconds),
        "next_exercise_name": str(next_exercise_name or "your next movement"),
    }

    if event == "workout_started":
        variants = [
            "{name_prefix}welcome to FitVision AI Gym! We're starting {exercise_name} for {goal_phrase}.",
            "Session active{name_suffix}! First movement is {exercise_name}. {level_cue}.",
        ]
        return pick_non_repeating_variant(variants, recent, fmt_kwargs=fmt, seed_offset=seed_offset)

    if event == "exercise_started":
        return pick_non_repeating_variant(
            script["exercise_start"], recent, fmt_kwargs=fmt, seed_offset=seed_offset
        )

    if event == "camera_positioning":
        return pick_non_repeating_variant(
            script["camera_cue"], recent, fmt_kwargs=fmt, seed_offset=seed_offset
        )

    if event == "first_rep":
        return pick_non_repeating_variant(
            script["first_active"], recent, fmt_kwargs=fmt, seed_offset=seed_offset
        )

    if event == "rep_milestone":
        variants = list(script["milestones"])
        if target_count > 0:
            unit = "seconds" if script["is_timed"] else "reps"
            variants.insert(
                0,
                "{completed} of {target} " + unit + " on {exercise_name}! Keep steady control{name_suffix}.",
            )
        return pick_non_repeating_variant(variants, recent, fmt_kwargs=fmt, seed_offset=seed_offset)

    if event == "form_correction":
        cues = script.get("form_cues") or {}
        if form_key and form_key in cues:
            return cues[form_key]
        return cues.get("visibility") or pick_non_repeating_variant(
            script["camera_cue"], recent, fmt_kwargs=fmt, seed_offset=seed_offset
        )

    if event == "set_completed":
        return pick_non_repeating_variant(
            script["set_complete"], recent, fmt_kwargs=fmt, seed_offset=seed_offset
        )

    if event == "rest_started":
        if rest_seconds <= 0:
            return f"Set {set_num} complete on {script['name']}. Prepare right away for Set {fmt['next_set']}."
        variants = [
            f"Take {rest_seconds} seconds of rest before Set {fmt['next_set']} of {script['name']}. Control your breathing.",
            f"Set {set_num} done! Rest {rest_seconds} seconds and get ready for your next set of {script['name']}.",
        ]
        return pick_non_repeating_variant(variants, recent, fmt_kwargs=fmt, seed_offset=seed_offset)

    if event == "rest_ended":
        variants = [
            "Rest complete{name_suffix}! Step back into position for Set {set_num} of {exercise_name}.",
            "Time is up—set your stance and begin Set {set_num} of {exercise_name}.",
        ]
        return pick_non_repeating_variant(variants, recent, fmt_kwargs=fmt, seed_offset=seed_offset)

    if event == "next_exercise":
        variants = [
            "Nice transition{name_suffix}! Moving onward to {next_exercise_name}. Check your camera framing.",
            "Up next: {next_exercise_name}. Step into frame cleanly before starting Set 1.",
        ]
        return pick_non_repeating_variant(variants, recent, fmt_kwargs=fmt, seed_offset=seed_offset)

    if event == "exercise_completed":
        variants = [
            "Awesome job{name_suffix}! You completed all {target_sets} sets of {exercise_name}.",
            "{exercise_name} complete! Strong discipline across every set today.",
        ]
        return pick_non_repeating_variant(variants, recent, fmt_kwargs=fmt, seed_offset=seed_offset)

    if event == "workout_completed":
        variants = [
            "Workout complete{name_suffix}! Incredible consistency—hydrate well and enjoy your recovery.",
            "All planned movements finished! Great session on FitVision today{name_suffix}.",
        ]
        return pick_non_repeating_variant(variants, recent, fmt_kwargs=fmt, seed_offset=seed_offset)

    return pick_non_repeating_variant(script["exercise_start"], recent, fmt_kwargs=fmt, seed_offset=seed_offset)
