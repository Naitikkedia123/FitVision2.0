"""Public FitVision landing page, authentication card, OAuth PKCE callback, email verification, and password recovery."""

from __future__ import annotations

from html import escape
import os
import time

import streamlit as st

from app.utils.assets import asset_data_uri
from app.utils.session import (
    handle_authenticated_user,
    render_html,
    sign_out_user,
)
from services.auth_service import AuthService, append_query_params


def is_email_not_confirmed_error(exc: Exception) -> bool:
    message = str(exc).strip().lower()
    return (
        "email not confirmed" in message
        or "email_not_confirmed" in message
    )


def _get_oauth_redirect_url() -> str:
    explicit = os.getenv("FITVISION_APP_URL", "").strip()
    if explicit:
        return explicit
    try:
        secrets_url = str(st.secrets.get("FITVISION_APP_URL", "")).strip()
        if secrets_url:
            return secrets_url
    except Exception:
        pass
    return "http://localhost:8501"


def _set_auth_mode(mode: str) -> None:
    st.session_state["auth_mode"] = mode
    st.session_state["landing_section"] = "Home"


def _set_landing_section(section: str) -> None:
    st.session_state["landing_section"] = section


def _toggle_landing_glow() -> None:
    current = st.session_state.get("landing_theme_mode", "gold")
    st.session_state["landing_theme_mode"] = "obsidian" if current == "gold" else "gold"


def _back_to_signin(email: str) -> None:
    st.session_state["auth_mode"] = "signin"
    st.session_state["landing_section"] = "Home"
    st.session_state["login_email"] = email
    st.session_state["screen"] = "auth"
    st.session_state.pop("pending_confirmation_email", None)
    st.session_state.pop("confirmation_resend_available_at", None)


def _first_query_param(params, name: str) -> str | None:
    val = params.get(name)
    if isinstance(val, list):
        val = val[0] if val else None
    if val is None:
        return None
    cleaned = str(val).strip()
    return cleaned or None


def try_handle_oauth_or_recovery_callback() -> None:
    """Handle PKCE `?code=...&oauth_flow=...` OAuth or password-recovery callbacks safely."""
    params = st.query_params
    oauth_error = _first_query_param(params, "error_description") or _first_query_param(params, "error")
    if oauth_error:
        st.query_params.clear()
        st.session_state.pop("_session_google_oauth_url", None)
        st.session_state["auth_callback_error"] = f"Sign-in cancelled or failed: {oauth_error}"
        return

    auth_code = _first_query_param(params, "code")
    if not auth_code:
        return

    flow_id = _first_query_param(params, "oauth_flow")
    flow_type = _first_query_param(params, "type")
    st.session_state.pop("_session_google_oauth_url", None)

    try:
        with st.spinner("Completing secure sign-in..."):
            result = AuthService().complete_oauth_login(auth_code, flow_id=flow_id)
        st.query_params.clear()
        if flow_type == "recovery":
            st.session_state["password_recovery_mode"] = True
        handle_authenticated_user(result)
    except Exception as exc:
        st.query_params.clear()
        st.session_state["auth_callback_error"] = (
            f"Sign-in callback could not be completed: {exc}"
        )


def render_password_recovery() -> None:
    """Dedicated password update view after following a Supabase recovery email link."""
    logo_uri = asset_data_uri("brand/logo.webp")
    render_html(
        f"""
        <div class="fv-confirmation-hero">
            {f'<img src="{logo_uri}" alt="FitVision" style="height:44px;margin-bottom:14px;" />' if logo_uri else ''}
            <div class="fv-eyebrow">FITVISION / ACCOUNT RECOVERY</div>
            <h1 class="fv-confirmation-title">
                Set a new <span class="fv-auth-title-accent">password.</span>
            </h1>
            <div class="fv-accent-line"></div>
            <p class="fv-confirmation-description">
                Your recovery session is verified. Choose a new password below before entering your workspace.
            </p>
        </div>
        """
    )

    with st.form("recovery_update_pw_form", clear_on_submit=True):
        new_pw = st.text_input("New password", type="password", placeholder="Minimum 6 characters", key="rec_new_pw")
        confirm_pw = st.text_input("Confirm password", type="password", placeholder="Repeat new password", key="rec_confirm_pw")
        submitted = st.form_submit_button("UPDATE PASSWORD & CONTINUE →", type="primary", width="stretch")

    if submitted:
        if len(new_pw) < 6:
            st.error("Password must contain at least 6 characters.")
        elif new_pw != confirm_pw:
            st.error("Passwords do not match.")
        else:
            try:
                with st.spinner("Updating password..."):
                    AuthService().update_password(new_pw)
                st.session_state.pop("password_recovery_mode", None)
                st.session_state["screen"] = "dashboard"
                st.success("Password updated cleanly. Loading FitVision...")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not update password: {exc}")

    st.write("")
    st.button(
        "Cancel & Sign Out",
        key="recovery_cancel_signout",
        width="stretch",
        on_click=sign_out_user,
    )


@st.fragment(run_every=1)
def render_confirmation_actions(email: str) -> None:
    auth_service = AuthService()
    resend_available_at = float(
        st.session_state.get("confirmation_resend_available_at", 0.0)
    )
    remaining_seconds = max(0, int(resend_available_at - time.time()))
    busy = bool(st.session_state.get("_resend_busy", False))

    if remaining_seconds > 0:
        render_html(
            f"""
            <div class="fv-confirmation-cooldown">
                Resend confirmation email available in
                <strong>{remaining_seconds}s</strong>
            </div>
            """
        )
    else:
        render_html(
            """
            <div class="fv-confirmation-cooldown">
                Didn't receive it? Request a fresh confirmation link below.
            </div>
            """
        )

    if st.button(
        "RESEND CONFIRMATION EMAIL",
        type="primary",
        width="stretch",
        disabled=(remaining_seconds > 0 or busy),
        key="resend_confirmation_button",
    ):
        st.session_state["_resend_busy"] = True
        try:
            with st.spinner("Sending confirmation email..."):
                auth_service.resend_signup_confirmation(email)
            st.session_state["confirmation_resend_available_at"] = time.time() + 60
            st.success("A new confirmation link has been sent to your email.")
        except Exception as exc:
            message = str(exc)
            if (
                "rate limit" in message.lower()
                or "too many requests" in message.lower()
                or "60" in message.lower()
            ):
                st.session_state["confirmation_resend_available_at"] = time.time() + 60
                st.warning("Please wait 60 seconds before requesting another email.")
            else:
                st.error(message)
        finally:
            st.session_state["_resend_busy"] = False


def render_email_confirmation() -> None:
    email = st.session_state.get("pending_confirmation_email", "")
    bg_uri = asset_data_uri("onboarding/email_confirmation_background.webp")
    logo_uri = asset_data_uri("brand/logo.webp")

    if not email:
        st.session_state["screen"] = "auth"
        return

    hero_bg = (
        f"background-image: linear-gradient(135deg, rgba(10,12,15,0.92), rgba(10,12,15,0.75)), url('{bg_uri}'); "
        "background-size: cover; background-position: center;"
        if bg_uri
        else ""
    )

    render_html(
        f"""
        <div class="fv-confirmation-hero" style="{hero_bg}">
            {f'<img src="{logo_uri}" alt="FitVision" style="height:42px;margin-bottom:14px;" />' if logo_uri else ''}
            <div class="fv-eyebrow">FITVISION / EMAIL VERIFICATION</div>
            <h1 class="fv-confirmation-title">
                Check your <span class="fv-auth-title-accent">inbox.</span>
            </h1>
            <div class="fv-accent-line"></div>
            <p class="fv-confirmation-description">
                We've sent a verification link to your email address. Confirm your account before signing in.
            </p>
        </div>
        <div class="fv-confirmation-email">
            <span class="fv-confirmation-email-label">CONFIRMATION EMAIL</span>
            <span class="fv-confirmation-email-value">{escape(email)}</span>
        </div>
        """
    )

    st.write("")
    render_confirmation_actions(email)
    st.write("")

    st.button(
        "← BACK TO SIGN IN",
        width="stretch",
        key="confirmation_back_to_signin",
        on_click=_back_to_signin,
        args=(email,),
    )


def _render_landing_left_section(section: str, athlete_uri: str) -> None:
    """Render either the flagship hero or functional section content on the public landing page."""
    if section == "Features":
        render_html(
            """
            <div class="fv-landing-hero fv-landing-subpanel">
                <div class="fv-auth-kicker">FITVISION / CAPABILITIES</div>
                <h1 class="fv-auth-title">
                    Built for Real <span class="fv-auth-title-accent">Progress.</span>
                </h1>
                <div class="fv-accent-line"></div>
                <p class="fv-auth-lead">
                    Every component works together from fitness assessment through live camera form feedback and recovery analytics.
                </p>
                <div class="fv-landing-detail-grid">
                    <div class="fv-landing-detail-card">
                        <strong>Adaptive 28-Day ML Plans</strong>
                        <span>Predicts tailored sets, reps, and durations from age, BMI, experience, and goal while enforcing anatomical joint safety filters.</span>
                    </div>
                    <div class="fv-landing-detail-card">
                        <strong>18 Real-Time Pose Detectors</strong>
                        <span>Browser-native MediaPipe joint tracking evaluates squat depth, push-up alignment, curl control, and plank timing locally with zero video uploads.</span>
                    </div>
                    <div class="fv-landing-detail-card">
                        <strong>Spoken AI Trainer & Coach</strong>
                        <span>Exercise-specific spoken form corrections during active sets plus profile-grounded AI Coach chat powered by Groq with offline fallback.</span>
                    </div>
                    <div class="fv-landing-detail-card">
                        <strong>Per-Account Security</strong>
                        <span>Isolated Supabase Auth sessions, PKCE Google login, row-level data isolation, and instant workout persistence.</span>
                    </div>
                </div>
            </div>
            """
        )
        c1, c2 = st.columns(2, gap="small")
        with c1:
            st.button(
                "Create Free Account →",
                type="primary",
                width="stretch",
                key="features_get_started",
                on_click=_set_auth_mode,
                args=("signup",),
            )
        with c2:
            st.button(
                "← Back to Home Hero",
                type="secondary",
                width="stretch",
                key="features_back_home",
                on_click=_set_landing_section,
                args=("Home",),
            )
        return

    if section == "How It Works":
        render_html(
            """
            <div class="fv-landing-hero fv-landing-subpanel">
                <div class="fv-auth-kicker">FITVISION / 3-STEP FLOW</div>
                <h1 class="fv-auth-title">
                    From Profile to <span class="fv-auth-title-accent">Live Form.</span>
                </h1>
                <div class="fv-accent-line"></div>
                <p class="fv-auth-lead">
                    Start in under two minutes—your plan builds automatically and guides every repetition aloud.
                </p>
                <div class="fv-auth-features">
                    <div class="fv-auth-feature">
                        <div class="fv-auth-feature-index">01</div>
                        <div>
                            <div class="fv-auth-feature-title">Tell us your fitness baseline & joint needs</div>
                            <div class="fv-auth-feature-text">Select height, weight, experience, goal, session duration, and any knee, hip, back, shoulder, wrist, or ankle sensitivities.</div>
                        </div>
                    </div>
                    <div class="fv-auth-feature">
                        <div class="fv-auth-feature-index">02</div>
                        <div>
                            <div class="fv-auth-feature-title">Generate your 4-week structured program</div>
                            <div class="fv-auth-feature-text">FitVision excludes high-stress movements and prescribes progressive 28-day schedules across 18 camera-supported exercises.</div>
                        </div>
                    </div>
                    <div class="fv-auth-feature">
                        <div class="fv-auth-feature-index">03</div>
                        <div>
                            <div class="fv-auth-feature-title">Train live with spoken AI posture cues</div>
                            <div class="fv-auth-feature-text">Open AI Gym right in your browser—sets auto-count, spoken cues guide alignment, and streaks update immediately.</div>
                        </div>
                    </div>
                </div>
            </div>
            """
        )
        c1, c2 = st.columns(2, gap="small")
        with c1:
            st.button(
                "Start Onboarding →",
                type="primary",
                width="stretch",
                key="how_get_started",
                on_click=_set_auth_mode,
                args=("signup",),
            )
        with c2:
            st.button(
                "← Back to Home Hero",
                type="secondary",
                width="stretch",
                key="how_back_home",
                on_click=_set_landing_section,
                args=("Home",),
            )
        return

    if section == "Programs":
        render_html(
            """
            <div class="fv-landing-hero fv-landing-subpanel">
                <div class="fv-auth-kicker">FITVISION / TRAINING TRACKS</div>
                <h1 class="fv-auth-title">
                    Four Goals. <span class="fv-auth-title-accent">18 Exercises.</span>
                </h1>
                <div class="fv-accent-line"></div>
                <p class="fv-auth-lead">
                    Structured weekly progressions tuned to your recovery capacity and daily availability.
                </p>
                <div class="fv-landing-detail-grid">
                    <div class="fv-landing-detail-card">
                        <strong>Strength Foundation</strong>
                        <span>Higher tension reps across Bodyweight Squat, Reverse Lunge, Glute Bridge, Push-Ups, and Shoulder Press.</span>
                    </div>
                    <div class="fv-landing-detail-card">
                        <strong>Weight Management</strong>
                        <span>Balanced metabolic circuits pairing Low-Impact Jumping Jacks, March in Place, Sit to Stand, and core holds.</span>
                    </div>
                    <div class="fv-landing-detail-card">
                        <strong>Endurance Builder</strong>
                        <span>Sustained holds & steady aerobic tempo across Wall Sit, Plank, Calf Raises, and Standing Knee Raises.</span>
                    </div>
                    <div class="fv-landing-detail-card">
                        <strong>General Fitness & Warm-up</strong>
                        <span>Joint-friendly mobility and anytime un-tracked Warm-up Studio access across all 18 camera exercises.</span>
                    </div>
                </div>
            </div>
            """
        )
        st.button(
            "Sign In or Create Account →",
            type="primary",
            width="content",
            key="programs_back_home",
            on_click=_set_landing_section,
            args=("Home",),
        )
        return

    if section == "Contact":
        render_html(
            """
            <div class="fv-landing-hero fv-landing-subpanel">
                <div class="fv-auth-kicker">FITVISION / SUPPORT & PRIVACY</div>
                <h1 class="fv-auth-title">
                    Private by <span class="fv-auth-title-accent">Design.</span>
                </h1>
                <div class="fv-accent-line"></div>
                <p class="fv-auth-lead">
                    Your webcam video never leaves your browser—only lightweight pose landmarks and encrypted training progress sync with your private account.
                </p>
                <div class="fv-landing-detail-grid">
                    <div class="fv-landing-detail-card">
                        <strong>Technical Project</strong>
                        <span>FitVision combines MediaPipe Tasks Vision, Scikit-learn dosage models, Groq AI Coach, and Supabase Auth into one unified Streamlit experience.</span>
                    </div>
                    <div class="fv-landing-detail-card">
                        <strong>Need Account Help?</strong>
                        <span>Use "Forgot your password?" in the access card on the right, or reach your workspace administrator with your registered email.</span>
                    </div>
                </div>
            </div>
            """
        )
        st.button(
            "← Back to Home Hero",
            type="secondary",
            width="content",
            key="contact_back_home",
            on_click=_set_landing_section,
            args=("Home",),
        )
        return

    render_html(
        f"""
        <div class="fv-landing-hero">
            {f'<img src="{athlete_uri}" alt="FitVision Athlete" class="fv-landing-athlete-art" />' if athlete_uri else ''}
            <div class="fv-landing-hero-content">
                <div class="fv-auth-kicker">AI GYM TRAINER <span class="fv-kicker-line"></span></div>
                <h1 class="fv-landing-headline">
                    Your Training<br>
                    <span class="fv-auth-title-accent">Starts Here.</span>
                </h1>
                <div class="fv-landing-swoosh" aria-hidden="true"></div>
                <p class="fv-landing-lead">
                    Structured 4-week workouts tailored to your body, goals, and limitations,
                    paired with real-time browser pose coaching across 18 exercises.
                </p>
            </div>
        </div>
        """
    )

    cta_l, cta_r, _spacer = st.columns([0.95, 1.05, 0.55], gap="small")
    with cta_l:
        st.button(
            "Get Started →",
            type="primary",
            width="stretch",
            key="landing_cta_get_started",
            on_click=_set_auth_mode,
            args=("signup",),
        )
    with cta_r:
        st.button(
            "▷  See How It Works",
            type="secondary",
            width="stretch",
            key="landing_cta_how_it_works",
            on_click=_set_landing_section,
            args=("How It Works",),
        )

    render_html(
        """
        <div class="fv-landing-pillar-row">
            <div class="fv-landing-pillar">
                <div class="fv-landing-pillar-icon">🏋</div>
                <strong>Adaptive ML<br>Programming</strong>
            </div>
            <div class="fv-landing-pillar">
                <div class="fv-landing-pillar-icon">◉</div>
                <strong>Live Pose<br>Tracking</strong>
            </div>
            <div class="fv-landing-pillar">
                <div class="fv-landing-pillar-icon">🛡</div>
                <strong>Private &amp;<br>Secure</strong>
            </div>
        </div>
        """
    )


def render_auth_home() -> None:
    try_handle_oauth_or_recovery_callback()
    auth_service = AuthService()

    auth_mode = st.session_state.setdefault("auth_mode", "signin")
    landing_section = st.session_state.setdefault("landing_section", "Home")
    glow_mode = st.session_state.get("landing_theme_mode", "gold")

    logo_uri = asset_data_uri("brand/logo.webp")
    athlete_uri = asset_data_uri("onboarding/8315f09c-818c-4da2-8c20-96c37af9d4a6.png", max_width=1280)

    render_html(
        f'<div class="fv-screen-marker fv-landing-screen fv-glow-{escape(glow_mode)}"></div>'
    )

    # Top public navigation bar matching Reference Image 1 cleanly
    nav_brand, nav_links, nav_toggle = st.columns([1.45, 2.7, 0.45], gap="small", vertical_alignment="center")
    with nav_brand:
        render_html(
            f"""
            <div class="fv-landing-brand">
                {f'<img src="{logo_uri}" alt="FitVision" class="fv-landing-logo" />' if logo_uri else ''}
                <div>
                    <strong>FITVISION</strong>
                    <span>AI PERSONAL TRAINER</span>
                </div>
            </div>
            """
        )

    with nav_links:
        with st.container(key="landing-top-nav"):
            nav_items = ["Home", "Features", "How It Works", "Programs", "Contact"]
            n_cols = st.columns(len(nav_items), gap="small")
            for idx, label in enumerate(nav_items):
                with n_cols[idx]:
                    is_active = landing_section == label
                    st.button(
                        label,
                        key=f"landing_nav_{label.lower().replace(' ', '_')}",
                        type="primary" if is_active else "secondary",
                        width="stretch",
                        on_click=_set_landing_section,
                        args=(label,),
                    )

    with nav_toggle:
        st.button(
            "☀" if glow_mode == "gold" else "☾",
            key="landing_theme_toggle",
            type="secondary",
            help="Toggle warm gold spotlight intensity",
            width="stretch",
            on_click=_toggle_landing_glow,
        )

    callback_err = st.session_state.pop("auth_callback_error", None)
    if callback_err:
        st.warning(callback_err)

    left_col, right_col = st.columns([1.32, 0.88], gap="large", vertical_alignment="top")

    with left_col:
        _render_landing_left_section(landing_section, athlete_uri)

    with right_col:
        with st.container(key="landing-auth-card"):
            subtitle = (
                "Sign in to continue your personalized training journey."
                if auth_mode == "signin"
                else (
                    "Create your FitVision workspace in seconds."
                    if auth_mode == "signup"
                    else "Request a password recovery email link."
                )
            )
            heading = (
                "Welcome Back"
                if auth_mode == "signin"
                else ("Join FitVision" if auth_mode == "signup" else "Reset Password")
            )
            render_html(
                f"""
                <div class="fv-auth-card-brand">
                    {f'<img src="{logo_uri}" alt="FitVision" />' if logo_uri else ''}
                    <div>
                        <strong>FITVISION</strong>
                        <span>AI PERSONAL TRAINER</span>
                    </div>
                </div>
                <div class="fv-auth-card-title">{escape(heading)}</div>
                <div class="fv-auth-card-subtitle">{escape(subtitle)}</div>
                """
            )

            redirect_url = _get_oauth_redirect_url()

            if auth_mode == "signin":
                with st.form("signin_form", clear_on_submit=False):
                    email = st.text_input("Email", placeholder="Email", label_visibility="collapsed", key="login_email")
                    password = st.text_input(
                        "Password",
                        type="password",
                        placeholder="Password",
                        label_visibility="collapsed",
                        key="login_password",
                    )
                    submitted = st.form_submit_button(
                        "Sign In →",
                        type="primary",
                        width="stretch",
                        disabled=bool(st.session_state.get("_auth_busy", False)),
                    )

                if submitted:
                    if not email.strip() or not password:
                        st.error("Please enter both your email and password.")
                    else:
                        st.session_state["_auth_busy"] = True
                        try:
                            with st.spinner("Signing you in..."):
                                result = auth_service.sign_in(
                                    email=email.strip().lower(),
                                    password=password,
                                )
                            handle_authenticated_user(result)
                        except Exception as exc:
                            if is_email_not_confirmed_error(exc):
                                st.session_state["pending_confirmation_email"] = email.strip().lower()
                                st.session_state["confirmation_resend_available_at"] = 0.0
                                st.session_state["screen"] = "email_confirmation"
                                st.rerun()
                            else:
                                st.error(str(exc))
                        finally:
                            st.session_state["_auth_busy"] = False

                fp_cols = st.columns([1.0, 1.0])
                with fp_cols[1]:
                    st.button(
                        "Forgot your password?",
                        key="auth_open_forgot",
                        type="tertiary",
                        width="stretch",
                        on_click=_set_auth_mode,
                        args=("forgot",),
                    )

            elif auth_mode == "signup":
                with st.form("signup_form", clear_on_submit=False):
                    full_name = st.text_input("Full name (optional)", placeholder="Full name (optional)", label_visibility="collapsed", key="signup_full_name")
                    signup_email = st.text_input("Email", placeholder="Email", label_visibility="collapsed", key="signup_email")
                    signup_password = st.text_input("Password", type="password", placeholder="Password (min. 6 chars)", label_visibility="collapsed", key="signup_password")
                    signup_submitted = st.form_submit_button(
                        "Create Account →",
                        type="primary",
                        width="stretch",
                        disabled=bool(st.session_state.get("_auth_busy", False)),
                    )

                if signup_submitted:
                    if not signup_email.strip() or not signup_password:
                        st.error("Email and password are required.")
                    elif len(signup_password) < 6:
                        st.error("Password must contain at least 6 characters.")
                    else:
                        email_value = signup_email.strip().lower()
                        st.session_state["_auth_busy"] = True
                        try:
                            with st.spinner("Creating your FitVision account..."):
                                result = auth_service.sign_up(
                                    email=email_value,
                                    password=signup_password,
                                    full_name=full_name.strip() or None,
                                )
                            if result.get("session") is not None:
                                handle_authenticated_user(result)
                            else:
                                st.session_state["pending_confirmation_email"] = email_value
                                st.session_state["confirmation_resend_available_at"] = time.time() + 60
                                st.session_state["screen"] = "email_confirmation"
                                st.rerun()
                        except Exception as exc:
                            message = str(exc)
                            lower = message.lower()
                            if "user already registered" in lower:
                                st.warning("An account already exists for this email. Switch to Sign In below.")
                            elif "rate limit" in lower or "too many requests" in lower:
                                st.warning("Too many signup attempts were made. Please wait a moment.")
                            else:
                                st.error(message)
                        finally:
                            st.session_state["_auth_busy"] = False

            else:
                with st.form("forgot_password_form", clear_on_submit=False):
                    reset_email = st.text_input(
                        "Account email",
                        value=str(st.session_state.get("login_email") or "").strip(),
                        placeholder="you@example.com",
                        key="forgot_password_email",
                    )
                    reset_submitted = st.form_submit_button(
                        "Send Reset Link →",
                        type="primary",
                        width="stretch",
                    )
                if reset_submitted:
                    if not reset_email.strip():
                        st.warning("Enter your account email address first.")
                    else:
                        try:
                            with st.spinner("Sending recovery email..."):
                                auth_service.send_password_reset_email(
                                    reset_email.strip().lower(),
                                    redirect_to=append_query_params(redirect_url, {"type": "recovery"}),
                                )
                            st.success("If an account exists for that email, a recovery link has been sent.")
                        except Exception as exc:
                            st.error(f"Could not send reset link: {exc}")

            render_html('<div class="fv-auth-divider"><span>OR</span></div>')

            # Generate fresh per-attempt PKCE flow URL if none is cached or if previous URL expired (>7m).
            oauth_cache_ts = float(st.session_state.get("_session_google_oauth_url_ts") or 0.0)
            google_oauth_url = st.session_state.get("_session_google_oauth_url", "")
            if not google_oauth_url or (time.time() - oauth_cache_ts > 420):
                try:
                    google_oauth_url = auth_service.get_google_oauth_url(redirect_url)
                    st.session_state["_session_google_oauth_url"] = google_oauth_url
                    st.session_state["_session_google_oauth_url_ts"] = time.time()
                except Exception:
                    google_oauth_url = ""

            if google_oauth_url:
                st.link_button(
                    "Continue with Google",
                    url=google_oauth_url,
                    width="stretch",
                    type="secondary",
                )
            else:
                st.button(
                    "Continue with Google (Configure Supabase OAuth)",
                    disabled=True,
                    width="stretch",
                    key="google_oauth_unconfigured",
                )

            st.write("")
            if auth_mode == "signin":
                f_l, f_r = st.columns([1.2, 1.0], vertical_alignment="center")
                with f_l:
                    render_html('<span class="fv-auth-footer-note">New to FitVision?</span>')
                with f_r:
                    st.button(
                        "Create Account",
                        key="auth_switch_signup",
                        type="tertiary",
                        width="stretch",
                        on_click=_set_auth_mode,
                        args=("signup",),
                    )
            else:
                f_l, f_r = st.columns([1.2, 1.0], vertical_alignment="center")
                with f_l:
                    render_html('<span class="fv-auth-footer-note">Already have an account?</span>')
                with f_r:
                    st.button(
                        "Sign In",
                        key="auth_switch_signin",
                        type="tertiary",
                        width="stretch",
                        on_click=_set_auth_mode,
                        args=("signin",),
                    )
