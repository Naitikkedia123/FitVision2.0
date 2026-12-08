# FitVision 2.0 — AI, ML & Computer Vision Deep Dive

## 1. Machine Learning Architecture (`fitness_predictor/ml/`)

FitVision uses **three specialized regression models** hosted on Hugging Face (`CoderNaitik/FitVision-models`, pinned revision `03a9d738190c96c154462c7fe2382bee4aa154fe`):

1. `sets_model_uncompressed.joblib` (~2.18 GB) -> predicts continuous Week-1 set count
2. `reps_model_uncompressed.joblib` (~1.82 GB) -> predicts continuous repetitions for rep-based movements
3. `duration_model.joblib` (~365 MB) -> predicts hold duration (seconds) for isometric/timed movements (`march_in_place`, `wall_sit`, `plank`)

### Features Used (20 Total Features)
- **User Features**: `age`, `height_cm`, `weight_kg`, `bmi`, `fitness_level`, `activity_level`, `workout_time_min`, `goal`
- **Exercise Metadata**: `exercise_id`, `measurement_type`, `difficulty`, `impact_level`, `knee_flexion_level`, `hip_load_level`, `shoulder_overhead_required`, `wrist_weight_bearing`, `back_load_level`, `ankle_load_level`, `floor_required`, `single_leg`

### Engineering Optimizations
- **Why Uncompressed `.joblib` + `mmap_mode="r"`**: Compressed sklearn pickles decompress completely into Python RAM (>2 GB per model -> OOM on free tiers). Memory-mapping uncompressed Random Forest bundles allows OS virtual paging with `~114 MB` peak Python RSS while running one model at a time (`predict_batch`).
- **Scheduled-Only Prediction**: `FourWeekPlanService` generates the 28-day exercise selection schedule *first*, then calls `MLDosagePredictor.predict_batch()` only on unique scheduled exercises—automatically skipping unused exercises and avoiding loading `duration_model.joblib` when no timed exercises appear.
- **Vectorized Batch Inference**: Single `pd.DataFrame` + `preprocessor.transform` + `model.predict` per model phase preserves bit-for-bit floating-point equivalence against single-row predictions while eliminating DataFrame overhead and noisy hot-loop prints.
- **Per-File Download Locking**: Concurrent requests for the same model synchronize behind per-file `threading.Lock` objects with clean error wrapping and empty-file cleanup.

---

## 2. Deterministic Safety Boundaries (Why ML Never Acts Alone)

Pure ML models can extrapolate awkwardly on edge-case combinations (e.g., suggesting 99 reps or unsafe squats for severe knee limitations). FitVision cleanly separates **probabilistic estimation** from **deterministic safety rules**:

1. **Pre-ML Filtering (`EligibilityService`)**:
   - Database exclusion rules (`exercise_exclusions`) + functional biomechanics (`FunctionalRestrictions`) + difficulty range (`get_difficulty_range(fitness_level)`) remove unsafe exercises *before* ML ever runs.
2. **Post-ML Validation (`DosageValidator`)**:
   - Rounds continuous ML outputs to positive integers clamped strictly to per-exercise safe bounds in `data/dosage_config.py`.
3. **Gradual Exposure Progression (`exposure_progression.py`)**:
   - Increases volume slowly across exposures of the *same* exercise (rather than sudden week-to-week spikes), still capped by safety ceilings.

---

## 3. Computer Vision Design (`ai_gym/`)

### Client-Side Pose Inference vs Server-Side Video Streaming
- Running `@mediapipe/tasks-vision` (`PoseLandmarker`) in the user's browser means **zero raw camera video leaves the user's device**, **zero GPU inference cost** on the host, and **no `streamlit-webrtc` / OpenCV frame latency**.
- Landmarks are rounded cleanly (`4 decimals`, `(x, y, visibility)`) cutting WebSocket payload size from `3,521 B` down to `1,453 B` (`-58.7%`).

### Geometry-Based State Machine Detectors (18 Exercises)
Each detector inherits from `BaseExercise` (`ai_gym/core/base_exercise.py`) and computes joint angles (`calculate_angle`), normalized displacement (`march_in_place`, `hip_extension`), or width ratios (`low_impact_jumping_jack`):
- **Hysteresis Thresholds + Cooldown (`MIN_REP_INTERVAL`)**: Separate trigger threshold (`DOWN_THRESHOLD`) and release threshold (`UP_THRESHOLD`) prevent double-counting jitter near boundaries.
- **Strict Limb-Group Visibility (`has_any_visible_group`)**: Requires an entire working limb chain (e.g., hip + knee + ankle) to clear `MIN_VISIBILITY`, emitting explicit `"body_not_visible"` tracking state instead of hallucinating `0°` offscreen angles.
- **Per-User Dynamic Baseline**: Exercises like Calf Raises, March in Place, and Hip Extensions learn the individual user's resting neutral posture on early frames so height/camera tilt variations don't skew counting.
