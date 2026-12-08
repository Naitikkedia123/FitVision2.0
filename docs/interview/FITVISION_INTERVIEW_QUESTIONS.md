# FitVision 2.0 — Technical Interview Questions & Model Answers

## Q1: Why run MediaPipe in the browser instead of sending webcam frames to Python/OpenCV?
**Answer**: Streaming 30 FPS video frames over WebSockets to a Python backend creates high latency, eats bandwidth, forces TURN/WebRTC setup on cloud hosts, and spikes server CPU/GPU costs. By running MediaPipe `PoseLandmarker` inside the browser via WASM/WebGL (`st.components.v2`), video stays private on the user's device and only 33 lightweight 3-field landmarks (`1,453 bytes/frame`) are synced to Python every ~500 ms for stateful rep and form validation.

---

## Q2: Why did you choose Random Forest + rule-based DosageValidator instead of generating plans purely with an LLM?
**Answer**: An LLM can hallucinate dosages, miss subtle joint constraints, or vary wildly between identical requests. Using scikit-learn Random Forest regressors trained on 20 structured biomechanical & user features produces consistent continuous dosages, while `EligibilityService` and `DosageValidator` enforce strict deterministic safety boundaries before and after ML inference. The Groq LLM is reserved for what LLMs excel at: natural-language form feedback and personalized coaching grounded in real user state.

---

## Q3: Why are your Hugging Face model files uncompressed (2.1 GB), and how do you avoid running out of RAM?
**Answer**: Compressed `.joblib` files must be decompressed completely into RAM when loaded, which exceeds free cloud memory limits (~1 GB). Uncompressed `.joblib` bundles support `joblib.load(..., mmap_mode="r")`, letting the operating system map pages lazily on demand. In `predict_batch()`, `MLDosagePredictor` loads only one model at a time (`sets` -> `reps` -> `duration`), predicts in one vectorized batch, and deletes the bundle + calls `gc.collect()`, holding process RSS near `~114 MB`.

---

## Q4: What multi-user concurrency bugs existed originally, and how did you fix them?
**Answer**:
1. `database/client.py` used `@lru_cache(maxsize=1)` on a single Supabase client, so User B logging in overwrote User A's JWT session (`auth.set_session`). I replaced it with session-scoped resolution: `st.session_state` inside Streamlit and `contextvars.ContextVar` across threads, with repositories resolving `self.supabase` dynamically via `@property`.
2. `MLDosagePredictor.predict_batch()` mutated `self.sets_bundle` and set it to `None`, creating thread-safety hazards. I moved batch bundles to local method variables and guarded single-exercise `predict()` with a `threading.RLock`.
3. `model_downloader.py` used a shared `.write_probe` temp filename across threads causing Windows write-race fallback divergence; I added UUID+thread-scoped probe files inside per-file download locks.

---

## Q5: How do you protect Supabase user data without exposing admin privileges?
**Answer**: All user tables (`fitness_profiles`, `user_limitations`, `workout_plans`, `workout_days`, `workout_exercises`) enforce PostgreSQL Row-Level Security (`auth.uid() = user_id` directly or via join through `workout_plans`). The web application uses only `SUPABASE_PUBLISHABLE_KEY` + user JWT tokens, while `SUPABASE_SECRET_KEY` (`service_role`) is restricted strictly to offline admin seed scripts and excluded from Git via `.gitignore`.

---

## Q6: What real-camera computer vision bugs did you find and solve?
**Answer**:
1. Standing leg detectors originally checked `max(visibility)` over all 6 lower-body joints. When sitting at a laptop with only a face, shoulders, and top edge of one hip visible, `max()` passed and calculated invalid `0°` knee angles from offscreen `(0,0)` joints. Replacing that with `has_any_visible_group()` requiring at least one complete limb chain cleanly triggers `"body_not_visible"`.
2. `METRICS_FIELDS` in `workout_config.py` had stale keys (`back_angle`, `torso_angle`, `balance_status`) missing from detector dictionaries, causing `sync_metrics_update()` to show `"0° · TRACKING"` alongside `"Keep going."`. Aligning all 18 `METRICS_FIELDS` keys with real detector outputs and honoring `tracking_state` fixes both accuracy and UX trust.

---

## Q7: How would you scale FitVision if it reached 10,000+ daily active users?
**Answer**:
1. Replace large uncompressed 2.1 GB Random Forest bundles with compact gradient-boosted trees or distilled lightweight models (<20 MB) after verifying identical validation R² and safety compliance—eliminating slow cold-start HF downloads.
2. Add Redis/Valkey only if moving beyond Streamlit into separate stateless FastAPI worker pools; keep browser-side MediaPipe so CV compute scales horizontally at zero server GPU cost on users' own devices.
3. Add a dedicated `workout_sessions` / `set_logs` audit table in Supabase to store fine-grained time-series angle scores and repetition timestamps beyond daily set counts.
