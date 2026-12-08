# FitVision 2.0

FitVision is a Streamlit fitness planner and browser-based workout coach. It combines Supabase authentication and workout persistence, a safety-first exercise planner, Hugging Face-hosted ML models, and browser-side MediaPipe pose tracking.

## Run locally

Use Python 3.13, install the root dependencies, configure the required environment variables, then run:

```bash
python -m pip install -r requirements.txt
streamlit run app/main.py
```

For local development, copy `.env.example` to `.env` and replace the example values. Never commit `.env` files or `secrets.toml`.

## Render deployment

The root `render.yaml` defines a native Python web service in Singapore, linked to `main` with automatic deploys on commits. It runs `app/main.py`, binds Streamlit to `0.0.0.0:$PORT`, and uses Streamlit's `/_stcore/health` endpoint.

The Blueprint uses a paid `1c-2g` service and a 6 GB persistent disk for the Hugging Face model cache. This is required to retain the existing model-backed workout planning: the three model files total about 4.27 GiB. They are downloaded lazily from the pinned Hugging Face repository revision and are not stored in Git. A free Render service has 512 MB RAM and no persistent disk, so it cannot reliably support the complete model-backed application.

Set these variables in Render during Blueprint creation:

| Variable | Required | Purpose |
| --- | --- | --- |
| `SUPABASE_URL` | Yes | Supabase project URL |
| `SUPABASE_PUBLISHABLE_KEY` | Yes | Supabase public client key |
| `FITVISION_APP_URL` | Yes | Set automatically from Render's public service URL; used for OAuth and password-reset redirects |
| `GROQ_API_KEY` | No | Enables the optional Groq-powered AI coach; fallback coaching works without it |

The Blueprint sets `FITVISION_MODELS_DIR` to `/var/data/models` and derives `FITVISION_APP_URL` from Render's `RENDER_EXTERNAL_URL`. `FITVISION_MODEL_REPO_ID` and `FITVISION_MODEL_REVISION` have pinned defaults in the code and do not need to be configured. The app runtime does not need `SUPABASE_SECRET_KEY`; that server-only key is used by the manual database seed script and must not be added to the web service.

Before production, rotate any previously exposed Supabase credentials. In Supabase Auth, add the deployed Render URL to the allowed redirect URLs. Configure the Google OAuth provider callback in Google Cloud to use the Supabase Auth callback URL, and verify email confirmation and password recovery redirects against the deployed app URL.

After creating the Render service, add its generated URL to Supabase Auth's allowed redirect URLs and configure the Google OAuth provider. Publishing this repository does not create a Render service.
