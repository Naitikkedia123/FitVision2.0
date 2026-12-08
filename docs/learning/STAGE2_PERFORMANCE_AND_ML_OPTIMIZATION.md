# Stage 2 Learning Guide: Performance, ML Inference & Data Caching

## Key Principle: Measure Before & After
Performance work is never guesswork. We measured baselines first against `CoderNaitik/FitVision-models` (read-only weights) and `LandmarkProcessor` before changing code:

| Metric | BEFORE | AFTER | Why It Improved |
| :--- | :---: | :---: | :--- |
| Full 18-exercise ML `predict_batch` | `38.698s` | `35.760s` | Single vectorized DataFrame + `transform` + `predict` per phase instead of 36 single-row DataFrames + removed hot-loop stdout `print()` |
| Scheduled rep-only subset (5 exercises) | `38.698s` (ran all 18) | `19.882s` | `FourWeekPlanService` skips exercises not selected in the 28-day schedule and skips loading/downloading `duration_model.joblib` (364 MB) completely |
| Peak process RSS during ML batch | `114.6 MB` | `113.9 MB` | Preserved sequential `mmap_mode="r"` + explicit bundle deletion & `gc.collect()` so only one large `.joblib` file is mapped at a time |
| Landmark JSON payload per frame | `3,521 bytes` | `1,453 bytes` (**-58.7%**) | Dropped unused `z` & `presence` fields and rounded `x`, `y`, `visibility` to 4 decimals |
| Plan save Supabase HTTP calls | ~`169` sequential calls | `3` batched calls | `PlanPersistenceService` uses `create_days_batch` + `create_exercises_batch` |
| `LandmarkProcessor` initialization | `0.19 ms` | `0.10 ms` | `_LazyDetectorRegistry` instantiates each exercise detector only when first selected |

---

## Important Design Lessons for Interviews

### Why Keep Uncompressed Joblib Files With `mmap_mode="r"`?
Compressed `.joblib` files (460 MB) look smaller on disk, **but** scikit-learn cannot memory-map compressed pickles—loading one decompresses the entire ~2+ GB random forest tree array directly into RAM, causing Out-Of-Memory (OOM) crashes on 1 GB cloud containers. Using `sets_model_uncompressed.joblib` + `reps_model_uncompressed.joblib` with `mmap_mode="r"` lets OS virtual memory page only needed tree nodes, keeping Python RSS near `~114 MB`!

### Why Never Use Global `@st.cache_data` for Authenticated User Data?
A global `@st.cache_data` cache without careful user-token scoping risks leaking User A's plan/profile to User B on cache hit. Instead, `services/session_cache.py` stores per-user plan, profile, and limitation caches **exclusively inside `st.session_state`** (when inside an active `ScriptRunContext`) and automatically invalidates them on every repository mutation (`update_exercise_progress`, `mark_day_completed`, `replace_day_exercise`, profile updates).
