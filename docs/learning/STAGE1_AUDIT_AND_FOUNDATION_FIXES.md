# Stage 1 Learning Guide: Repository Audit & Core Foundation Fixes

## What Problems Existed Initially
When inspecting the project before modifying anything, five core issues stood out:
1. **Missing `UserProfile` source file**: Modules imported `from models.user_profile import UserProfile`, which was missing from `fitness_predictor/models/` in the archive.
2. **Cross-user Supabase session leak**: `database/client.py` cached one global Supabase client via `@lru_cache(maxsize=1)`. When User B signed in inside the same Python process, `client.auth.set_session(...)` overwrote User A's session!
3. **Environment & secret hygiene**: Raw `.env` files were present without `.env.example` templates and without `.streamlit/secrets.toml` / nested env rules in `.gitignore`.
4. **Windows console & detector test glitches**: Printing emojis under Windows `cp1252` crashed root test scripts; `MarchInPlaceDetector` failed single-frame knee-lift tests when `baseline` started too high.
5. **Broken standalone `ai_gym/main.py` import**: `Groq()` was called without `from groq import Groq`, and CSS/font paths used current-working-directory relative strings.

---

## How We Fixed Them & Why It Matters

### 1. Reconstructed `UserProfile` & Package Marker
- Recovered `fitness_predictor/models/user_profile.py` and added `fitness_predictor/models/__init__.py`.
- Preserved exact feature fields (`age`, `sex`, `height_cm`, `weight_kg`, `bmi()`, `fitness_level`, `activity_level`, `goal`, `workout_time_min`, `limitations`) and added strict `isinstance(..., bool)` rejection so `True`/`False` never slips in as integer `1`/`0`.

### 2. Per-Session Supabase Client Isolation (`database/client.py` & `auth_service.py`)
- Replaced `@lru_cache(maxsize=1)` with **per-session resolution**:
  - Inside Streamlit (`ScriptRunContext` present): client is stored in `st.session_state["_supabase_client"]` (private per browser session).
  - Outside Streamlit (tests, CLI scripts, worker threads): client is stored in Python `contextvars.ContextVar` (isolated per thread/async task).
- Updated all 7 repositories to look up `self.supabase` / `self.client` via `@property` dynamically instead of storing a stale client reference inside `__init__`.
- Added clean `clear_authenticated_session()`, `refresh_session()`, `get_google_oauth_url()`, `complete_oauth_login()`, and password-reset methods in `AuthService`.

### 3. Why `SUPABASE_SECRET_KEY` Stays Server-Only
- Only `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` are safe for client-authenticated sessions governed by Row-Level Security (`RLS`).
- `SUPABASE_SECRET_KEY` (`service_role`) bypasses RLS completely—so `get_supabase_admin_client()` is kept strictly isolated for CLI/admin seeding (`seed_exercises.py`), never sent to the browser or web UI.
