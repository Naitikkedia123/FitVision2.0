# FitVision 2.0 — Complete Project Explanation (Interview Pitch & Walkthrough)

## 1. Two-Minute Technical Elevator Pitch
> "FitVision 2.0 is a full-stack AI fitness planner and real-time computer vision workout coach built with Python, Streamlit, Supabase, Scikit-learn/Hugging Face, Groq, and browser-side MediaPipe.  
> First, a user signs up and completes onboarding—biometrics, fitness level, goal, daily time budget, and any joint limitations across 6 body areas. My safety-first rule engine filters out unsafe exercises, after which three Random Forest ML models served lazily from Hugging Face (`sets`, `reps`, and `duration`) predict personalized Week-1 dosages, capped by deterministic safety bounds and progressed cumulatively over a 28-day schedule stored in Supabase under Row-Level Security.  
> During execution, MediaPipe runs directly in the user's browser via WebAssembly/GPU inside a custom Streamlit component (`st.components.v2`), extracting compact pose landmarks and streaming only 1.45 KB JSON packets per frame to Python's stateful exercise detectors across 18 exercises. This eliminates backend GPU costs while tracking reps, timed holds, rest timers, streaks, badges, and live voice/AI coaching."

---

## 2. Complete End-to-End User Flow

1. **Authentication (`auth_screen.py`, `auth_service.py`)**:
   - Email/password sign-in, sign-up with confirmation email cooldown, Forgot/Reset Password, and PKCE Google OAuth support.
   - Each session receives an isolated Supabase client (`st.session_state` inside Streamlit, `ContextVar` across threads) so multi-user sign-ins never interfere.
2. **Onboarding & Safety Filtering (`onboarding_screen.py`, `user_limitation_service.py`, `eligibility.py`)**:
   - Captures age (from DOB), sex, height, weight (computed BMI), fitness level (1–5), daily activity (1–5), goal, and session duration.
   - Records joint limitations (`knee`, `hip`, `shoulder`, `wrist`, `back`, `ankle`) and filters exercises via database exclusions (`exercise_exclusions`), functional restrictions, and difficulty bounds.
3. **ML Dosage & 4-Week Plan Generation (`ml_predictor.py`, `dosage_validator.py`, `four_week_plan_service.py`)**:
   - Schedules only supported AI Gym exercises across 28 days (`weekly_scheduler.py`).
   - Downloads only needed HF `.joblib` models (`CoderNaitik/FitVision-models`, revision-pinned with thread locks) and runs vectorized batch prediction sequentially with `mmap_mode="r"` to keep process RSS around `~114 MB`.
   - Clamps raw continuous predictions inside `DosageValidator` bounds, builds gradual exposure-based overload (`exposure_progression.py`), and persists the whole 28-day plan in 3 batched DB calls (`plan_persistence_service.py`).
4. **Daily Training Dashboard & Plan Management (`dashboard_screen.py`, `workout_plan_screen.py`)**:
   - Shows today's focus workout, dynamic estimated session duration, active streak, weekly completion chart, and AI daily tip.
   - Lets the user swap exercises safely within limitations, mark rest/skip days, reschedule dates, or regenerate plans.
5. **AI Gym Live Execution (`trainer_screen.py`, `local_camera_component.py`, `landmark_processor.py`)**:
   - Runs `@mediapipe/tasks-vision` in the browser; transfers compact 4-decimal `(x, y, visibility)` landmarks to Python.
   - Tracks explicit states (`waiting`, `body_not_visible`, `paused`, `tracking`), counts reps/holds via 18 dedicated detectors, runs automatic between-set rest timers, persists completed sets to Supabase, provides optional Groq/local voice cues (`gTTS`), and presents a post-workout summary with one-click Next Exercise transition.
6. **Analytics, Exercise Library, Warm-up & AI Coach (`progress_screen.py`, `library_screen.py`, `warmup_screen.py`, `coach_screen.py`, `settings_screen.py`)**:
   - Track volume, streaks, and 6 achievement badges, practice any exercise safely in non-persisted Warm-up mode, ask a profile/plan-grounded AI Coach questions, or adjust camera cadence & rest preferences.
