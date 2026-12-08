# Render Deployment and Resource Notes

FitVision is prepared for Render's native Python runtime. The root `render.yaml` is the deployment source of truth; do not configure a second hosting provider.

## Browser-side workout tracking

The main app's live workout component runs `@mediapipe/tasks-vision` in the user's browser. It loads the versioned JavaScript and WASM files from jsDelivr and the pose landmarker Lite model from Google's public MediaPipe model bucket. Camera access therefore does not use a local webcam device or a Python-side model path on Render. The local `ai_gym/ml_models/pose_landmarker_full.task` file is used only by the separate offline video-processing path and is excluded from Git.

## Model-backed workout planning

The app lazily downloads only the required `.joblib` files from `CoderNaitik/FitVision-models`, pinned to revision `03a9d738190c96c154462c7fe2382bee4aa154fe`. Local copies are ignored by Git. The current three local files total about 4.27 GiB, and the Render Blueprint mounts a 6 GB persistent disk at `/var/data` with `FITVISION_MODELS_DIR=/var/data/models` so model downloads survive restarts.

The Free Render compute plan has 512 MB RAM and does not support persistent disks. It is not suitable for the complete model-backed application. The Blueprint therefore uses the paid `1c-2g` plan and a persistent disk. Render's compute and disk charges apply. The models remain lazily loaded, so initial service startup does not download them; the first plan-generation request that needs a model triggers its download.

## Render environment variables

Required:

- `SUPABASE_URL`
- `SUPABASE_PUBLISHABLE_KEY`
- `FITVISION_APP_URL` (set automatically by the Blueprint from Render's public service URL)

Optional:

- `GROQ_API_KEY` (enables Groq coaching; rule-based fallback remains available)

The app does not need `SUPABASE_SECRET_KEY` at runtime. It is only used by the manual seed script. Do not add it to the Render web service. Rotate previously exposed Supabase credentials before production deployment.

## OAuth setup

The Blueprint derives `FITVISION_APP_URL` from Render's public service URL. Add that URL (and the app's callback paths as needed) to Supabase Auth's redirect URL allowlist. In Google Cloud, keep the OAuth redirect URI pointed at the Supabase Auth callback endpoint. Verify signup confirmation and password recovery with the deployed URL before production use.
