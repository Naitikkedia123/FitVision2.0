"""Comprehensive regression tests for FitVision final completion features."""

from __future__ import annotations

from pathlib import Path
import shutil
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse
import uuid

import pytest
from streamlit.testing.v1 import AppTest

from ai_gym.services.coaching.exercise_instructions import (
    EXERCISE_COACHING_SCRIPTS,
    get_exercise_coaching_text,
    resolve_exercise_id,
)
from ai_gym.services.coaching.voice_coach import (
    PRIORITY_ENCOURAGEMENT,
    PRIORITY_FORM_CORRECTION,
    PRIORITY_LIFECYCLE,
    LiveVoiceCoach,
    detect_supported_form_key,
)
from ai_gym.services.execution.workout_controller import WorkoutCommand
from app.screens.trainer_screen import _end_active_workout
from fitness_predictor.data.exercise_catalog import EXERCISES
from fitness_predictor.services.auth_service import AuthService
from fitness_predictor.services.coach_service import FitVisionCoachService
from fitness_predictor.services.pkce_store import MemoryPKCEStorage, PKCEFlowStore
from shared.exercise_mapping import EXERCISE_EXECUTION_MAP

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MAIN_APP_PATH = str(PROJECT_ROOT / "app" / "main.py")


class _FakeOAuthAuthAPI:
    """Minimal PKCE-compliant auth fake modeling separate-session OAuth callbacks."""

    def __init__(self) -> None:
        self._storage_key = "sb-test-auth"
        self._storage = MemoryPKCEStorage()

    def sign_in_with_oauth(self, credentials: dict):
        redirect_to = credentials["options"]["redirect_to"]
        # Store unique verifier generated during this flow inside _storage.
        verifier = f"verifier_for_{redirect_to.split('oauth_flow=')[-1]}"
        self._storage.set_item(f"{self._storage_key}-code-verifier", verifier)
        return SimpleNamespace(
            url=f"https://accounts.google.com/o/oauth2/auth?redirect_to={redirect_to}&code_challenge=abc"
        )

    def exchange_code_for_session(self, params: dict):
        verifier = params.get("code_verifier") or self._storage.get_item(
            f"{self._storage_key}-code-verifier"
        )
        auth_code = params.get("auth_code")
        if not auth_code or not verifier:
            raise RuntimeError("invalid request: both auth code and code verifier should be non-empty")
        return SimpleNamespace(
            user=SimpleNamespace(
                id="oauth-user-1",
                email="athlete@fitvision.app",
                user_metadata={"full_name": "Naitik Athlete"},
            ),
            session=SimpleNamespace(
                access_token=f"access_{verifier}",
                refresh_token="refresh_tok",
                expires_at=9999999999,
            ),
        )


def test_pkce_cross_session_exchange_expiry_replay_and_concurrency():
    tmp_dir = PROJECT_ROOT / ".pytest_tmp" / f"pkce_{uuid.uuid4().hex[:8]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        store = PKCEFlowStore(store_dir=tmp_dir, ttl_seconds=120)

        # Session A starts OAuth; Session B concurrently starts another OAuth flow.
        client_start_a = SimpleNamespace(auth=_FakeOAuthAuthAPI())
        client_start_b = SimpleNamespace(auth=_FakeOAuthAuthAPI())

        auth_start_a = AuthService(client=client_start_a, pkce_store=store)
        auth_start_b = AuthService(client=client_start_b, pkce_store=store)

        with patch("fitness_predictor.services.auth_service.set_authenticated_session"):
            url_a = auth_start_a.get_google_oauth_url("http://localhost:8501")
            url_b = auth_start_b.get_google_oauth_url("http://localhost:8501")

            # Never leak PKCE verifier or tokens in generated OAuth URLs.
            assert "verifier" not in url_a
            assert "verifier" not in url_b

            redirect_a = parse_qs(urlparse(url_a).query)["redirect_to"][0]
            redirect_b = parse_qs(urlparse(url_b).query)["redirect_to"][0]
            flow_a = parse_qs(urlparse(redirect_a).query)["oauth_flow"][0]
            flow_b = parse_qs(urlparse(redirect_b).query)["oauth_flow"][0]
            assert flow_a != flow_b

            # Simulate brand-new Streamlit session with completely empty storage.
            fresh_client_b = SimpleNamespace(auth=_FakeOAuthAuthAPI())
            fresh_client_a = SimpleNamespace(auth=_FakeOAuthAuthAPI())
            res_b = AuthService(client=fresh_client_b, pkce_store=store).complete_oauth_login(
                "code_b", flow_id=flow_b
            )
            res_a = AuthService(client=fresh_client_a, pkce_store=store).complete_oauth_login(
                "code_a", flow_id=flow_a
            )
            assert res_b["session"].access_token == f"access_verifier_for_{flow_b}"
            assert res_a["session"].access_token == f"access_verifier_for_{flow_a}"

            # Reuse / replay of an already completed flow is strictly rejected.
            with pytest.raises(RuntimeError, match="already used|not found"):
                AuthService(client=fresh_client_a, pkce_store=store).complete_oauth_login(
                    "code_a", flow_id=flow_a
                )

            # Failed exchange STILL consumes and removes verifier so flow cannot be replayed.
            failing_api = _FakeOAuthAuthAPI()
            failing_api.exchange_code_for_session = lambda _p: (_ for _ in ()).throw(
                RuntimeError("upstream timeout")
            )
            url_fail = AuthService(client=SimpleNamespace(auth=_FakeOAuthAuthAPI()), pkce_store=store).get_google_oauth_url(
                "http://localhost:8501"
            )
            flow_fail = parse_qs(urlparse(parse_qs(urlparse(url_fail).query)["redirect_to"][0]).query)["oauth_flow"][0]
            with pytest.raises(RuntimeError, match="Google sign-in failed"):
                AuthService(client=SimpleNamespace(auth=failing_api), pkce_store=store).complete_oauth_login(
                    "bad_code", flow_id=flow_fail
                )
            with pytest.raises(RuntimeError, match="already used|not found"):
                AuthService(client=SimpleNamespace(auth=_FakeOAuthAuthAPI()), pkce_store=store).complete_oauth_login(
                    "code_retry", flow_id=flow_fail
                )

            # Expired flow fails cleanly and deletes temporary record.
            store.save_verifier("expired-flow", "secret-verifier", now=100.0)
            with pytest.raises(RuntimeError, match="expired"):
                store.consume_verifier("expired-flow", now=500.0)

            # Missing verifier in empty new session fails clearly without implicit fallback.
            with pytest.raises(RuntimeError, match="oauth_flow|missing|expired"):
                AuthService(client=None, pkce_store=store).complete_oauth_login("orphan_code", flow_id=None)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def test_instruction_library_covers_all_18_exercises_uniquely():
    catalog_ids = {ex["id"] for ex in EXERCISES}
    assert len(catalog_ids) == 18
    assert set(EXERCISE_COACHING_SCRIPTS.keys()) == catalog_ids

    start_lines = set()
    first_rep_lines = set()
    set_done_lines = set()

    for ex_id in catalog_ids:
        trainer_key = EXERCISE_EXECUTION_MAP[ex_id].trainer_exercise_type
        assert resolve_exercise_id(trainer_key) == ex_id

        for ev in (
            "workout_started",
            "exercise_started",
            "camera_positioning",
            "first_rep",
            "rep_milestone",
            "form_correction",
            "set_completed",
            "rest_started",
            "rest_ended",
            "next_exercise",
            "exercise_completed",
            "workout_completed",
        ):
            msg = get_exercise_coaching_text(
                ex_id,
                ev,
                profile_context={"first_name": "Naitik", "goal": "strength", "fitness_level": 3},
                set_num=1,
                target_sets=3,
                completed_count=5,
                target_count=10,
                rest_seconds=45,
                next_exercise_name="Glute Bridge",
            )
            assert msg and len(msg) > 10

        start_lines.add(get_exercise_coaching_text(ex_id, "exercise_started"))
        first_rep_lines.add(get_exercise_coaching_text(ex_id, "first_rep"))
        set_done_lines.add(get_exercise_coaching_text(ex_id, "set_completed"))

    assert len(start_lines) == 18
    assert len(first_rep_lines) == 18
    assert len(set_done_lines) == 18


def test_live_voice_coach_priority_anti_repeat_and_cooldowns():
    coach = LiveVoiceCoach(form_cooldown_seconds=8.0, encouragement_cooldown_seconds=4.0)

    # First tick triggers exercise_started lifecycle announcement.
    c1 = coach.evaluate_tick(
        exercise_or_id="reverse_lunge",
        metrics={"pose_detected": True, "tracking_state": "tracking"},
        set_num=1,
        target_sets=3,
        completed_sets=0,
        current_set_progress=0,
        target_per_set=10,
        is_time_based=False,
        now=10.0,
    )
    assert c1 is not None and c1.priority == PRIORITY_LIFECYCLE
    assert "Reverse Lunge" in c1.text

    # Same frame with valid posture immediately after returns None (no per-frame spam).
    assert (
        coach.evaluate_tick(
            exercise_or_id="reverse_lunge",
            metrics={"pose_detected": True, "tracking_state": "tracking"},
            set_num=1,
            target_sets=3,
            completed_sets=0,
            current_set_progress=0,
            target_per_set=10,
            is_time_based=False,
            now=11.0,
        )
        is None
    )

    # Critical form error on squat gets highest priority (PRIORITY_FORM_CORRECTION).
    key, cat = detect_supported_form_key("bodyweight_squat", {"pose_detected": True, "tracking_state": "tracking", "hip_angle": 52})
    assert key == "forward_lean" and cat == "form"

    squat_coach = LiveVoiceCoach(form_cooldown_seconds=8.0, encouragement_cooldown_seconds=0.0)
    squat_coach.evaluate_tick(
        exercise_or_id="bodyweight_squat",
        metrics={"pose_detected": True, "tracking_state": "tracking"},
        set_num=1,
        target_sets=2,
        completed_sets=0,
        current_set_progress=0,
        target_per_set=10,
        is_time_based=False,
        now=10.0,
    )
    c_form = squat_coach.evaluate_tick(
        exercise_or_id="bodyweight_squat",
        metrics={"pose_detected": True, "tracking_state": "tracking", "hip_angle": 50},
        set_num=1,
        target_sets=2,
        completed_sets=0,
        current_set_progress=1,
        target_per_set=10,
        is_time_based=False,
        now=20.0,
    )
    assert c_form is not None and c_form.priority == PRIORITY_FORM_CORRECTION
    assert "chest proud" in c_form.text.lower()

    # Unchanged persistent error must NOT repeat 3 seconds later.
    assert (
        squat_coach.evaluate_tick(
            exercise_or_id="bodyweight_squat",
            metrics={"pose_detected": True, "tracking_state": "tracking", "hip_angle": 50},
            set_num=1,
            target_sets=2,
            completed_sets=0,
            current_set_progress=1,
            target_per_set=10,
            is_time_based=False,
            now=23.0,
        )
        is None
    )

    # First rep announcement when clean.
    c_rep1 = squat_coach.evaluate_tick(
        exercise_or_id="bodyweight_squat",
        metrics={"pose_detected": True, "tracking_state": "tracking", "hip_angle": 120},
        set_num=1,
        target_sets=2,
        completed_sets=0,
        current_set_progress=1,
        target_per_set=10,
        is_time_based=False,
        now=26.0,
    )
    assert c_rep1 is not None and c_rep1.priority == PRIORITY_ENCOURAGEMENT

    # Paused state suppresses speech cleanly.
    assert (
        squat_coach.evaluate_tick(
            exercise_or_id="bodyweight_squat",
            metrics={"pose_detected": True, "tracking_state": "paused"},
            set_num=1,
            target_sets=2,
            completed_sets=1,
            current_set_progress=0,
            target_per_set=10,
            is_time_based=False,
            paused=True,
            now=30.0,
        )
        is None
    )


def test_coach_service_uses_active_groq_models():
    assert FitVisionCoachService.MODEL_NAME != "llama-3.3-70b-versatile"
    assert FitVisionCoachService.MODEL_NAME == "openai/gpt-oss-20b"


def test_landing_page_navigation_and_password_recovery_screen():
    with (
        patch("services.auth_service.AuthService.get_google_oauth_url", return_value="https://example.com/oauth"),
        patch("services.auth_service.AuthService.update_password"),
    ):
        # 1. Public Landing Page sections switch cleanly without exceptions
        at = AppTest.from_file(MAIN_APP_PATH, default_timeout=20)
        at.run()
        assert not at.exception
        feat_btn = [b for b in at.button if b.key == "landing_nav_features"]
        assert feat_btn
        feat_btn[0].click()
        at.run()
        assert not at.exception
        assert at.session_state["landing_section"] == "Features"

        # 2. Password recovery flow routes cleanly to dedicated reset form
        at_rec = AppTest.from_file(MAIN_APP_PATH, default_timeout=20)
        at_rec.session_state["authenticated"] = True
        at_rec.session_state["user_id"] = "rec-user-1"
        at_rec.session_state["password_recovery_mode"] = True
        at_rec.run()
        assert not at_rec.exception
        assert any(t.key == "rec_new_pw" for t in at_rec.text_input)


def test_end_active_workout_saves_once_and_preserves_auth(monkeypatch):
    import streamlit as st

    fake_state = {
        "authenticated": True,
        "user_id": "auth-user-7",
        "user_email": "athlete@fitvision.app",
        "workout_started": True,
        "active_workout_command": WorkoutCommand(
            exercise_id="bodyweight_squat",
            sets=3,
            target_reps=12,
            target_duration_seconds=None,
            workout_exercise_id="we-77",
            workout_day_id="day-7",
        ),
        "active_workout_exercise": {"id": "we-77", "exercise_id": "bodyweight_squat", "name": "Bodyweight Squat", "order_index": 1},
        "sets_completed": 1,
        "last_saved_sets_completed": 0,
        "_persisted_completed_sets": 0,
        "reps": 12,
        "exercise_started_at": 100.0,
    }
    fake_state["dashboard_plan_cache"] = {
        "days": [
            {
                "id": "day-7",
                "exercises": [
                    {"id": "we-77", "exercise_id": "bodyweight_squat", "order_index": 1, "status": "in_progress"},
                    {"id": "we-78", "exercise_id": "glute_bridge", "order_index": 2, "status": "pending", "name": "Glute Bridge"},
                ],
            }
        ]
    }
    monkeypatch.setattr(st, "session_state", fake_state)
    repo_mock = MagicMock()

    with (
        patch("fitness_predictor.database.repositories.workout_plan_repository.WorkoutPlanRepository", return_value=repo_mock),
        patch("ai_gym.services.tracking.metrics.update_dashboard_plan_cache"),
    ):
        _end_active_workout()

    repo_mock.update_exercise_progress.assert_called_once_with(
        workout_exercise_id="we-77", completed_sets=1
    )
    # In-memory cache resolves next exercise without an extra blocking DB query
    repo_mock.get_next_exercise.assert_not_called()
    assert fake_state["authenticated"] is True
    assert fake_state["user_id"] == "auth-user-7"
    assert fake_state["screen"] == "workout_summary"
    assert fake_state["last_workout_summary"]["sets_completed"] == 1
    assert fake_state["last_workout_summary"]["next_exercise"]["id"] == "we-78"
    assert fake_state["_ending_workout_in_progress"] is False

    # End Workout increments camera session nonce so a stopped component is never reused
    nonce_before = fake_state.get("_camera_session_nonce", 1)
    assert nonce_before >= 2
    assert fake_state.get("_force_camera_cleanup_once") is True

    # Simulate browser camera stop handshake on runner
    from ai_gym.services.execution.workout_runner import render_workout_runner

    cmd2 = WorkoutCommand(
        exercise_id="bodyweight_squat",
        sets=2,
        target_reps=10,
        target_duration_seconds=None,
        workout_exercise_id="we-78",
        workout_day_id="day-7",
    )
    fake_runner_state = {
        "_active_workout_command": cmd2,
        "workout_paused": False,
        "_ending_workout_in_progress": False,
        "_camera_session_nonce": 5,
    }
    monkeypatch.setattr(st, "session_state", fake_runner_state)
    with patch("ai_gym.services.execution.workout_runner.render_local_camera", return_value={"camera_stopped": True, "active_tracks": 0}) as mock_cam:
        ctx = render_workout_runner(cmd2)
    assert ctx.state.playing is False
    assert fake_runner_state["_camera_release_confirmed"] is True
    assert mock_cam.call_args.kwargs["key"] == "fitvision-local-camera-5"

    # Landing subpanels keep bright readability and zero blocking fade overlay
    css_txt = (PROJECT_ROOT / "app" / "styles" / "theme.css").read_text(encoding="utf-8")
    assert ".fv-landing-subpanel::after" in css_txt
    assert "display: none !important;" in css_txt
    assert ".fv-landing-hero > *:not(.fv-landing-athlete-art)" in css_txt

    # Network error during End Workout recovers cleanly without trapping user
    err_state = {
        "authenticated": True,
        "user_id": "auth-user-7",
        "workout_started": True,
        "active_workout_command": WorkoutCommand(
            exercise_id="bodyweight_squat",
            sets=3,
            target_reps=12,
            target_duration_seconds=None,
            workout_exercise_id="we-77",
            workout_day_id="day-7",
        ),
        "active_workout_exercise": {"id": "we-77", "exercise_id": "bodyweight_squat", "name": "Bodyweight Squat", "order_index": 1},
        "sets_completed": 2,
        "last_saved_sets_completed": 0,
        "_persisted_completed_sets": 0,
        "_ui_action_last_at": {},
    }
    monkeypatch.setattr(st, "session_state", err_state)
    failing_repo = MagicMock()
    failing_repo.update_exercise_progress.side_effect = RuntimeError("timeout")
    with patch("fitness_predictor.database.repositories.workout_plan_repository.WorkoutPlanRepository", return_value=failing_repo):
        _end_active_workout()
    assert err_state["_ending_workout_in_progress"] is False
    assert "_workout_save_error" in err_state
    assert err_state["screen"] == "workout_summary"
    fake_state.update(
        {
            "workout_started": True,
            "active_workout_command": WorkoutCommand(
                exercise_id="bodyweight_squat",
                sets=3,
                target_reps=12,
                target_duration_seconds=None,
                workout_exercise_id="we-77",
                workout_day_id="day-7",
            ),
            "active_workout_exercise": {"id": "we-77", "exercise_id": "bodyweight_squat", "name": "Bodyweight Squat", "order_index": 1},
            "sets_completed": 2,
            "last_saved_sets_completed": 0,
            "_persisted_completed_sets": 0,
            "_ui_action_last_at": {},
        }
    )
    failing_repo = MagicMock()
    failing_repo.update_exercise_progress.side_effect = RuntimeError("timeout")
    with patch("fitness_predictor.database.repositories.workout_plan_repository.WorkoutPlanRepository", return_value=failing_repo):
        _end_active_workout()
    assert fake_state["_ending_workout_in_progress"] is False
    assert "_workout_save_error" in fake_state
    assert fake_state["screen"] == "workout_summary"


def test_new_onboarding_gym_assets_compact_to_webp_uris():
    from app.utils.assets import asset_data_uri

    for rel in (
        "onboarding/8315f09c-818c-4da2-8c20-96c37af9d4a6.png",
        "onboarding/747753d3-5020-42ed-b0a8-38e6993f22a2.png",
        "onboarding/776cbe05-77eb-46fb-b260-b9fb833d6460.png",
    ):
        uri = asset_data_uri(rel, max_width=1280)
        assert uri.startswith("data:image/webp;base64,")
        assert len(uri) < 350_000


def test_github_readiness_gitignore_and_sanitized_env_example():
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    for pattern in (".env", ".venv/", "*.joblib", "*.task", "*.db", "*.log"):
        assert pattern in gitignore
    assert "sb_secret_b3v" not in env_example
    assert "gsk_LxUd" not in env_example
