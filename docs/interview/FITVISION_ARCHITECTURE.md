# FitVision 2.0 — System Architecture

## 1. High-Level Layered Architecture

```
+-----------------------------------------------------------------------+
|                       Browser Client (User Side)                      |
|  - Streamlit Web UI (Dark/Charcoal/Gold responsive CSS + Altair)      |
|  - Custom st.components.v2 Camera Component:                          |
|      * getUserMedia webcam capture (640x480)                          |
|      * MediaPipe PoseLandmarker (@mediapipe/tasks-vision GPU/CPU)     |
|      * Local skeleton overlay canvas (zero video leaves browser!)     |
|      * Compact 4-decimal (x, y, visibility) JSON -> ~1.45 KB / frame  |
+-----------------------------------+-----------------------------------+
                                    | Landmark Packets & UI Events
                                    v
+-----------------------------------------------------------------------+
|                   Streamlit App Layer (`app/`)                        |
|  app/main.py (router)                                                 |
|   ├── components/sidebar.py (single-host aligned nav)                 |
|   ├── utils/ (assets, guides, session & transition helpers)           |
|   └── screens/ (Auth, Onboarding, Dashboard, Plan, Warmup, Library,   |
|                 Progress, AI Coach, Settings, Live Trainer/Summary)   |
+-----------------+---------------------------------+-------------------+
                  |                                 |
                  v                                 v
+----------------------------------+  +---------------------------------+
|   Planner & ML Domain            |  |   AI Gym Execution Engine       |
|   (`fitness_predictor/`)         |  |   (`ai_gym/`)                   |
|  - Models: UserProfile           |  |  - LandmarkProcessor (lazy 18)  |
|  - Rules: Eligibility, DosageVal |  |  - 18 Exercise Detectors        |
|  - ML: model_downloader +        |  |  - WorkoutRunner / Controller   |
|        MLDosagePredictor (mmap)  |  |  - Metrics / Progress Sync      |
|  - Services: Auth, Profile, Plan,|  |  - Coaching: VoicePipeline,     |
|    Analytics, Coach, SessionCache|  |    Groq LLM + gTTS fallback     |
+-----------------+----------------+  +----------------+----------------+
                  |                                    |
                  +-----------------+------------------+
                                    | Shared Contract (`integration/` + `shared/`)
                                    v
+-----------------------------------------------------------------------+
|                Supabase PostgreSQL + Auth + RLS                       |
|  - Isolated client per user session (Session State / ContextVar)      |
|  - Tables: exercises, exercise_exclusions, fitness_profiles,          |
|            user_limitations, workout_plans, workout_days,             |
|            workout_exercises                                          |
+-----------------------------------------------------------------------+
```

---

## 2. Multi-User Security & Session Isolation Design

| Concern | Implementation | Why It Prevents Leaks |
| :--- | :--- | :--- |
| Supabase Client Caching | `st.session_state["_supabase_client"]` inside Streamlit, `ContextVar` outside | Prevents Thread/User B's `auth.set_session()` from overwriting User A's active token |
| Admin Privileges | `SUPABASE_SECRET_KEY` only inside server-only `get_supabase_admin_client()` | Never sent to browser JS; web app runs under anon/publishable key + user JWT + RLS |
| User Data Caching | `services/session_cache.py` writes only to `st.session_state` | Authenticated plans, profiles, and stats are never stored in process-global `@st.cache_data` |
| Stale Plan Consistency | Repository mutations (`create_plan`, `update_exercise_progress`, etc.) call `invalidate_plan_cache()` | Guarantees UI never serves stale workout progress after completion or edits |

---

## 3. Database Schema & Optimization

- **Read Optimization**: `DashboardService.get_active_plan()` loads `workout_plans` -> `workout_days` -> all `workout_exercises` in **3 flat queries** (`IN` clause) rather than 1 + 28 N+1 queries, then caches inside the active user's session.
- **Write Optimization**: `PlanPersistenceService.save_plan()` uses `create_days_batch()` and `create_exercises_batch()` to save 1 plan + 28 days + ~140 exercises in **3 batched HTTP requests** instead of 169 sequential round-trips.
- **Onboarding Check**: `has_active_plan()` queries only `.select("id").limit(1)` instead of loading the entire 28-day hierarchy just to decide onboarding routing.
