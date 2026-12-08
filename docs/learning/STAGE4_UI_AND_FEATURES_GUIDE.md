# Stage 4 Learning Guide: Modular UI Redesign & New Features

## Refactoring the 3,536-Line Monolith Safely
Originally, `app/main.py` contained all CSS markers, asset encoding, authentication, onboarding, dashboard, warm-up, and live trainer logic in one giant file.

Instead of rewriting into another framework or breaking student readability, we split `app/` into straightforward modules matching FitVision's existing Python style:
- `app/utils/assets.py`: WebP asset loader, `exercise_image_uri()`, and `EXERCISE_GUIDES` instructions & camera tips for all 18 exercises.
- `app/utils/session.py`: Authentication transitions, safe plan/profile loaders (`DashboardService` + session cache), and `launch_persisted_exercise_workout()`.
- `app/components/sidebar.py`: Single-container styled button rail (`Dashboard`, `Workout Plan`, `Warm-up`, `Exercise Library`, `Progress`, `AI Coach`, `Profile & Settings`, `Sign Out`) — removing fragile transparent hitbox overlays so clicks always land accurately on desktop and mobile.
- `app/screens/`: Focused screens (`auth_screen.py`, `onboarding_screen.py`, `dashboard_screen.py`, `workout_plan_screen.py`, `warmup_screen.py`, `library_screen.py`, `progress_screen.py`, `coach_screen.py`, `settings_screen.py`, `trainer_screen.py`).
- `app/main.py`: ~118-line clean screen router.

---

## New & Upgraded Features Added
1. **Fixed Dashboard Bugs**: Fixed the broken Day 28 jump (replaced with `select_focus_day()`), fixed the `~ 28 min` hardcoded duration (computed dynamically from sets, reps, rest, and holds), fixed weekly stats always reading zero, and removed banner image text collision.
2. **Interactive 4-Week Workout Plan (`workout_plan_screen.py`)**: Week 1–4 pills, Start any available exercise, Mark Rest / Skip / Restore days, Reschedule dates, Safe Exercise Swaps filtered by user limitations, and one-click Plan Regeneration.
3. **18-Exercise Library (`library_screen.py`)**: Searchable/filterable movement encyclopedia with target muscles, equipment, camera angles, joint safety badges, and direct Warm-up launch.
4. **Progress & Achievement Badges (`progress_screen.py`)**: Altair weekly charts, streak calculation, per-exercise completion table, and 6 earned/locked milestone badges.
5. **AI Coach & Settings (`coach_screen.py`, `settings_screen.py`)**: Grounded chat with quick prompts + optional gTTS audio, profile/limitation editing with plan rebuild, camera FPS/cadence settings, rest timer slider, and password updates.
6. **Live Trainer Upgrades (`trainer_screen.py`)**: Pause/resume button, automatic rest countdown between sets with Skip button, camera framing bar, accurate `tracking_state` indicators, and Post-Workout Summary screen with **Next Exercise** transition.
