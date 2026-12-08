# Stage 3 Learning Guide: Camera Tracking Fixes, Form States & AI Coach

## Fixing False "0° · TRACKING" When Seated at a Desk

### What Caused the Bug
1. **Weak Joint Group Visibility Check**: Five lower-body detectors (`lunges.py`, `hamstring_curl.py`, `hip_extension.py`, `standing_knee_raise.py`, `standing_side_leg_raise.py`) originally checked:
   ```python
   if max(visibility for i in required) < MIN_VISIBILITY
   ```
   When sitting in front of a laptop webcam with only your face, shoulders, and the top edge of one hip (`visibility >= 0.45`) in view while your knees and ankles had `visibility = 0.0`, `max(...)` passed! The detector then computed garbage angles from `(0, 0)` off-screen points.
2. **Stale `METRICS_FIELDS` Key Mismatch**: `workout_config.py` listed keys such as `"torso_angle"` and `"balance_status"` for Lunges and `"back_angle"` for Squats—keys that the detectors never emitted! On every update, `sync_metrics_update()` fell back to defaults (`0` and `"N/A"`), showing `0° · TRACKING` alongside `"Keep going."`.

### How We Solved It Cleanly
- Added a shared helper `BaseExercise.has_any_visible_group(landmarks, groups, min_visibility)` requiring at least **one complete leg chain** (e.g. left `(hip, knee, ankle)` OR right `(hip, knee, ankle)`) to meet `MIN_VISIBILITY`.
- Updated `LandmarkProcessor.process_landmarks()` to emit structured status fields:
  - `landmarks_visible: bool`
  - `tracking_state`: `"tracking"` | `"body_not_visible"` | `"no_pose"` | `"paused"` | `"waiting"`
- Aligned every single entry in `METRICS_FIELDS` and added `METRIC_META` (`label`, `unit`) verified directly by automated tests across all 18 detectors.
- Updated `sync_metrics_update()` so when `tracking_state != "tracking"`, live angle cards reset to `None` (`— · WAITING`) and display a clear repositioning banner (`Step back so legs are visible`) instead of misleading green checkmarks.

---

## Hybrid Groq + Local Context AI Coach (`coach_service.py`)
- Injects a compact factual snapshot of the user's `goal`, `fitness_level`, `limitations`, `current_day_number`, `current_streak`, and today's exercises.
- Calls Groq (`llama-3.3-70b-versatile` with `openai/gpt-oss-20b` fallback) when `GROQ_API_KEY` is configured.
- Gracefully falls back to deterministic rule-based coaching if offline, rate-limited, or unconfigured—so the AI Coach tab never crashes or turns into a dead UI!
