from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import threading
import time

import pytest

from database import client as db_client
from models.user_profile import UserProfile
from services.auth_service import AuthService


def test_user_profile_validation_and_bmi():
    profile = UserProfile(
        age=22,
        sex=" Male ",
        height_cm=180.0,
        weight_kg=75.0,
        fitness_level=3,
        activity_level=4,
        goal=" Strength ",
        workout_time_min=30,
        limitations=[" Knee ", "BACK"],
        user_id="user-1",
    )
    assert profile.validate() is True
    assert profile.sex == "male"
    assert profile.goal == "strength"
    assert profile.limitations == ["knee", "back"]
    assert round(profile.bmi, 2) == 23.15


def test_user_profile_rejects_booleans_and_invalid_values():
    bad_age = UserProfile(
        age=True,
        sex="male",
        height_cm=175,
        weight_kg=70,
        fitness_level=3,
        activity_level=3,
        goal="general_fitness",
        workout_time_min=30,
    )
    with pytest.raises(ValueError, match="Age must be an integer"):
        bad_age.validate()

    bad_lim = UserProfile(
        age=25,
        sex="female",
        height_cm=165,
        weight_kg=60,
        fitness_level=2,
        activity_level=2,
        goal="endurance",
        workout_time_min=20,
        limitations=["elbow"],
    )
    with pytest.raises(ValueError, match="Invalid limitations"):
        bad_lim.validate()


def _make_fake_supabase_factory():
    class FakeAuth:
        def __init__(self):
            self.session = None
            self.signed_out = False

        def set_session(self, access_token, refresh_token):
            self.session = (access_token, refresh_token)
            return SimpleNamespace(
                session=SimpleNamespace(
                    access_token=access_token,
                    refresh_token=refresh_token,
                    expires_at=time.time() + 3600,
                )
            )

        def sign_out(self):
            self.signed_out = True
            self.session = None

    class FakeClient:
        def __init__(self):
            self.auth = FakeAuth()

    return FakeClient


def test_supabase_contextvar_isolation_across_threads(monkeypatch):
    fake_cls = _make_fake_supabase_factory()
    monkeypatch.setattr(db_client, "create_supabase_client", fake_cls)
    monkeypatch.setattr(db_client, "_get_streamlit_session_state", lambda: None)

    barrier = threading.Barrier(2)

    def worker(token, refresh):
        db_client.reset_context_client()
        client = db_client.set_authenticated_session(token, refresh)
        barrier.wait(timeout=5)
        # After both threads set their sessions, each thread must still read its own session.
        assert db_client.get_supabase_client() is client
        return client.auth.session

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(worker, "access-user-1", "refresh-user-1")
        f2 = pool.submit(worker, "access-user-2", "refresh-user-2")
        assert f1.result() == ("access-user-1", "refresh-user-1")
        assert f2.result() == ("access-user-2", "refresh-user-2")


def test_supabase_streamlit_session_isolation_and_logout(monkeypatch):
    fake_cls = _make_fake_supabase_factory()
    monkeypatch.setattr(db_client, "create_supabase_client", fake_cls)

    active_state = {}
    monkeypatch.setattr(db_client, "_get_streamlit_session_state", lambda: active_state)

    session_a = {}
    session_b = {}

    active_state = session_a
    client_a = db_client.set_authenticated_session("tok-a", "ref-a", expires_at=time.time() + 3600)

    active_state = session_b
    client_b = db_client.set_authenticated_session("tok-b", "ref-b", expires_at=time.time() + 3600)

    assert client_a is not client_b
    assert client_a.auth.session == ("tok-a", "ref-a")
    assert client_b.auth.session == ("tok-b", "ref-b")

    # Logout user A only; user B stays authenticated and isolated.
    active_state = session_a
    db_client.clear_authenticated_session()
    assert "_supabase_client" not in session_a
    assert session_b["_supabase_client"].auth.session == ("tok-b", "ref-b")


def test_auth_service_oauth_and_password_reset():
    class StubAuth:
        def sign_in_with_oauth(self, payload):
            assert payload["provider"] == "google"
            return SimpleNamespace(url="https://accounts.google.com/o/oauth2/auth?mock=1")

        def exchange_code_for_session(self, payload):
            assert payload["auth_code"] == "code-123"
            return SimpleNamespace(
                user=SimpleNamespace(
                    id="uid-google-1",
                    email="athlete@example.com",
                    user_metadata={"full_name": "Test Athlete"},
                ),
                session=SimpleNamespace(
                    access_token="g-acc",
                    refresh_token="g-ref",
                    expires_at=time.time() + 3600,
                ),
            )

        def reset_password_for_email(self, email, options=None):
            assert email == "athlete@example.com"

    stub_client = SimpleNamespace(auth=StubAuth())
    auth = AuthService(client=stub_client)

    url = auth.get_google_oauth_url("http://localhost:8501")
    assert url.startswith("https://accounts.google.com/")

    # Patch set_authenticated_session so we don't hit network
    auth.send_password_reset_email("ATHLETE@example.com")


def test_auth_service_complete_oauth_login(monkeypatch):
    fake_cls = _make_fake_supabase_factory()
    monkeypatch.setattr(db_client, "create_supabase_client", fake_cls)
    monkeypatch.setattr(db_client, "_get_streamlit_session_state", lambda: None)
    db_client.reset_context_client()

    client = db_client.get_supabase_client()
    client.auth.exchange_code_for_session = lambda payload: SimpleNamespace(
        user=SimpleNamespace(
            id="uid-google-1",
            email="athlete@example.com",
            user_metadata={"full_name": "Test Athlete"},
        ),
        session=SimpleNamespace(
            access_token="g-acc",
            refresh_token="g-ref",
            expires_at=time.time() + 3600,
        ),
    )

    auth = AuthService()
    res = auth.complete_oauth_login("code-123")
    assert res["user_id"] == "uid-google-1"
    assert res["full_name"] == "Test Athlete"
    assert client.auth.session == ("g-acc", "g-ref")
