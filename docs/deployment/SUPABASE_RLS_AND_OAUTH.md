# Supabase Security, Secret Rotation, RLS & Google OAuth Setup Guide

This guide covers all manual Supabase Dashboard steps required before making **FitVision 2.0** public.

---

## 1. Rotate Any Previously Exposed Supabase Keys

If `.env` files containing an active `SUPABASE_SECRET_KEY` (`service_role`) or anon/publishable key were ever packaged or shared in an archive:

1. Open **Supabase Dashboard → Project Settings → API / API Keys**.
2. Rotate / regenerate your **service_role / secret key** immediately.
3. Update `.env` locally (never commit `.env`) and set the rotated value in the Render service's environment settings before production use.
4. **Never** pass `SUPABASE_SECRET_KEY` to browser-side JavaScript or client components. It must only run in trusted Python admin scripts such as `fitness_predictor/database/seed_exercises.py`.

---

## 2. Verify Row-Level Security (RLS) Policies

Ensure RLS is **ENABLED** on every user table:

```sql
ALTER TABLE fitness_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_limitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE workout_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE workout_days ENABLE ROW LEVEL SECURITY;
ALTER TABLE workout_exercises ENABLE ROW LEVEL SECURITY;
```

### Recommended RLS Policies

```sql
-- User-owned fitness profile
CREATE POLICY "Users manage own profile" ON fitness_profiles
FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

-- User-owned joint limitations
CREATE POLICY "Users manage own limitations" ON user_limitations
FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

-- User-owned workout plans
CREATE POLICY "Users manage own workout plans" ON workout_plans
FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

-- Workout days scoped through user's plan
CREATE POLICY "Users manage own workout days" ON workout_days
FOR ALL USING (
  EXISTS (
    SELECT 1 FROM workout_plans wp
    WHERE wp.id = workout_days.plan_id AND wp.user_id = auth.uid()
  )
)
WITH CHECK (
  EXISTS (
    SELECT 1 FROM workout_plans wp
    WHERE wp.id = workout_days.plan_id AND wp.user_id = auth.uid()
  )
);

-- Workout exercises scoped through workout_days -> workout_plans
CREATE POLICY "Users manage own workout exercises" ON workout_exercises
FOR ALL USING (
  EXISTS (
    SELECT 1 FROM workout_days wd
    JOIN workout_plans wp ON wp.id = wd.plan_id
    WHERE wd.id = workout_exercises.workout_day_id AND wp.user_id = auth.uid()
  )
)
WITH CHECK (
  EXISTS (
    SELECT 1 FROM workout_days wd
    JOIN workout_plans wp ON wp.id = wd.plan_id
    WHERE wd.id = workout_exercises.workout_day_id AND wp.user_id = auth.uid()
  )
);

-- Public/Authenticated read-only exercise catalog
ALTER TABLE exercises ENABLE ROW LEVEL SECURITY;
ALTER TABLE exercise_exclusions ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Authenticated users read exercises" ON exercises
FOR SELECT TO authenticated USING (true);

CREATE POLICY "Authenticated users read exclusions" ON exercise_exclusions
FOR SELECT TO authenticated USING (true);
```

### Recommended Performance Indexes

```sql
CREATE INDEX IF NOT EXISTS idx_workout_plans_user_status
  ON workout_plans (user_id, status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_workout_days_plan_day
  ON workout_days (plan_id, day_number);

CREATE INDEX IF NOT EXISTS idx_workout_exercises_day_order
  ON workout_exercises (workout_day_id, order_index);
```

### Allowed Day Statuses Check Constraint (for Rest & Skipped Days)

If your `workout_days.status` has a strict `CHECK` constraint limiting values to `('available', 'in_progress', 'completed')`, expand it cleanly to support FitVision 2.0 rest & skip planning:

```sql
ALTER TABLE workout_days DROP CONSTRAINT IF EXISTS workout_days_status_check;
ALTER TABLE workout_days
  ADD CONSTRAINT workout_days_status_check
  CHECK (status IN ('available', 'in_progress', 'completed', 'rest', 'skipped'));

-- Also allow archived status on workout_plans when regenerating plans cleanly
ALTER TABLE workout_plans DROP CONSTRAINT IF EXISTS workout_plans_status_check;
ALTER TABLE workout_plans
  ADD CONSTRAINT workout_plans_status_check
  CHECK (status IN ('active', 'archived', 'completed'));
```

---

## 3. Enable Google OAuth (Manual Dashboard Setup)

FitVision 2.0 already implements the full **Supabase PKCE OAuth flow** (`AuthService.get_google_oauth_url`, `AuthService.complete_oauth_login`, and `?code=` callback handling in `app/screens/auth_screen.py`).

To activate Google Sign-In on your deployed URL:

1. In **Google Cloud Console → APIs & Services → Credentials**:
   - Create an **OAuth 2.0 Client ID** (Web application).
   - Add Authorized Redirect URI:
     `https://<YOUR-SUPABASE-PROJECT-REF>.supabase.co/auth/v1/callback`
2. In **Supabase Dashboard → Authentication → Providers → Google**:
   - Toggle **Enable Google provider**.
   - Paste your Google **Client ID** and **Client Secret**.
3. In **Supabase Dashboard → Authentication → URL Configuration**:
   - Set **Site URL** to your production Streamlit URL (e.g., `https://fitvision-ai-gym.streamlit.app`).
   - Add Redirect URLs:
     - `http://localhost:8501`
     - `https://<your-app>.streamlit.app`
4. Set `FITVISION_APP_URL` in the Render service environment to the exact public app URL so OAuth and password-reset emails always return to the deployed app.
