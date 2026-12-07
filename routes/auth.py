from flask import Blueprint, render_template, redirect, url_for, flash, current_app, request, jsonify, session
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import logging
import re
import secrets
import string
from urllib.parse import urlencode
import requests as http_requests
from extensions import db, login_manager, limiter, mail
from models import User
from forms import RegistrationForm, LoginForm, ResetPasswordRequestForm, ResetPasswordForm
from flask_mail import Message

auth_bp = Blueprint("auth", __name__)
logger = logging.getLogger(__name__)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute")
def register():
    if current_user.is_authenticated:
        logout_user()

    form = RegistrationForm()
    if form.validate_on_submit():
        try:
            # Clear any session cookie so the user lands cleanly on the login page
            logout_user()

            user = User(
                username=form.username.data,
                email=form.email.data,
                password=generate_password_hash(form.password.data),
            )
            db.session.add(user)
            db.session.commit()

            logger.info(f"New user registered: {user.username}")
            flash("Account created successfully! Please log in.", "success")
            return redirect(url_for("auth.login"))

        except Exception as e:
            db.session.rollback()
            logger.error(f"Registration error: {e}")
            flash(
                "An error occurred during registration. Please try again.",
                "danger",
            )

    return render_template("register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    if current_user.is_authenticated:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json:
            return jsonify({
                "success": True,
                "username": current_user.username,
                "redirect_url": url_for("user.dashboard")
            })
        return redirect(url_for("user.dashboard"))

    form = LoginForm()
    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest" or request.is_json

    if form.validate_on_submit():
        try:
            user = User.query.filter_by(email=form.email.data).first()

            if user and check_password_hash(user.password, form.password.data):
                if not user.is_active:
                    if is_ajax:
                        return jsonify({"success": False, "message": "This account has been deactivated."}), 403
                    flash("This account has been deactivated.", "danger")
                    return render_template("login.html", form=form)

                session.permanent = True
                login_user(user, remember=True)
                logger.info(f"User logged in: {user.username}")

                if is_ajax:
                    return jsonify({
                        "success": True,
                        "username": user.username,
                        "redirect_url": url_for("user.dashboard")
                    })
                return redirect(url_for("user.dashboard"))

            logger.warning(
                f"Failed login attempt for email: {form.email.data}"
            )
            if is_ajax:
                return jsonify({"success": False, "message": "Invalid email or password."}), 401
            flash("Invalid email or password.", "danger")
        except Exception as e:
            logger.error(f"Login error: {e}")
            if is_ajax:
                return jsonify({"success": False, "message": "An error occurred during login. Please try again."}), 500
            flash(
                "An error occurred during login. Please try again.", "danger"
            )
    elif request.method == "POST" and is_ajax and form.errors:
        error_msgs = [err for errors in form.errors.values() for err in errors]
        return jsonify({"success": False, "message": error_msgs[0] if error_msgs else "Validation error."}), 400

    return render_template("login.html", form=form)


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("main.landing"))


def send_password_reset_email(user):
    token = user.get_reset_token()
    reset_url = url_for('auth.reset_password', token=token, _external=True)
    msg = Message(
        "🔐 Password Reset — SkillSwap Pro",
        sender=("SkillSwap Pro", current_app.config['MAIL_DEFAULT_SENDER']),
        recipients=[user.email]
    )
    msg.body = f'''Hi {user.username},

We received a request to reset your password. Click the link below:

{reset_url}

This link will expire in 30 minutes.

If you did not request this, please ignore this email.

— The SkillSwap Team
'''
    msg.html = f'''
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 600px; margin: 0 auto; background: #FFFFFF; border-radius: 16px; overflow: hidden; border: 2px solid #1C1C1C;">
      <!-- Header -->
      <div style="background: #FF4F00; padding: 40px 30px; text-align: center; border-bottom: 4px solid #FFC400;">
        <h1 style="color: #FFFFFF; margin: 0; font-size: 28px; font-weight: 800; letter-spacing: -0.5px;">🔄 SkillSwap Pro</h1>
        <p style="color: #FFFFFF; margin: 8px 0 0; font-size: 14px; font-weight: 700;">Password Reset Request</p>
      </div>

      <!-- Body -->
      <div style="padding: 40px 30px; background: #FFFFFF;">
        <p style="color: #1C1C1C; font-size: 16px; margin: 0 0 20px; line-height: 1.6;">
          Hi <strong style="color: #FF4F00;">{user.username}</strong>,
        </p>
        <p style="color: #1C1C1C; font-size: 15px; margin: 0 0 30px; line-height: 1.6;">
          We received a request to reset your password. Click the button below to create a new password. This link will expire in <strong style="color: #FF4F00;">30 minutes</strong>.
        </p>

        <!-- CTA Button -->
        <div style="text-align: center; margin: 35px 0;">
          <a href="{reset_url}" style="display: inline-block; background: #FF4F00; color: #FFFFFF; text-decoration: none; padding: 14px 40px; border-radius: 9999px; border: 2px solid #1C1C1C; font-size: 16px; font-weight: 700; letter-spacing: 0.3px;">
            Reset My Password
          </a>
        </div>

        <p style="color: #1C1C1C; font-size: 13px; margin: 30px 0 0; line-height: 1.6;">
          If the button doesn't work, copy and paste this link into your browser:
        </p>
        <p style="color: #FF4F00; font-size: 13px; word-break: break-all; margin: 8px 0 0; font-weight: 600;">
          {reset_url}
        </p>

        <!-- Divider -->
        <hr style="border: none; border-top: 2px solid #1C1C1C; margin: 30px 0;">

        <p style="color: #1C1C1C; font-size: 13px; margin: 0; line-height: 1.5;">
          🔒 If you didn't request a password reset, you can safely ignore this email. Your password will remain unchanged.
        </p>
      </div>

      <!-- Footer -->
      <div style="background: #FFC400; padding: 25px 30px; text-align: center; border-top: 2px solid #1C1C1C;">
        <p style="color: #1C1C1C; font-size: 12px; margin: 0; font-weight: 700;">
          © 2026 SkillSwap Pro — Swap skills, grow together.
        </p>
      </div>
    </div>
    '''
    try:
        mail.send(msg)
        logger.info(f"Password reset email sent to {user.email}")
    except Exception as e:
        logger.error(f"Error sending email to {user.email}: {e}")
        flash("We encountered an error sending the recovery email. Please try again later.", "warning")



@auth_bp.route("/reset_password_request", methods=["GET", "POST"])
def reset_password_request():
    if current_user.is_authenticated:
        return redirect(url_for("user.dashboard"))
    form = ResetPasswordRequestForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user:
            send_password_reset_email(user)
        # Always tell user to check email whether exists or not (security)
        flash("Check your email for the instructions to reset your password", "info")
        return redirect(url_for("auth.login"))
    return render_template("reset_password_request.html", form=form)


@auth_bp.route("/reset_password/<token>", methods=["GET", "POST"])
def reset_password(token):
    if current_user.is_authenticated:
        return redirect(url_for("user.dashboard"))
    user = User.verify_reset_token(token)
    if not user:
        flash("That is an invalid or expired token.", "danger")
        return redirect(url_for("auth.reset_password_request"))
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.password = generate_password_hash(form.password.data)
        db.session.commit()
        flash("Your password has been updated! You are now able to log in.", "success")
        return redirect(url_for("auth.login"))
    return render_template("reset_password.html", form=form)


def _generate_unique_google_username(name, email):
    """Derive a clean, unique alphabetic username for Google OAuth signups."""
    raw = re.sub(r"[^A-Za-z]", "", name or "")
    if len(raw) < 3:
        raw = re.sub(r"[^A-Za-z]", "", (email or "").split("@")[0])
    base = raw[:20] if len(raw) >= 3 else "SkillSwapUser"

    candidate = base
    while User.query.filter(User.username.ilike(candidate)).first():
        suffix = "".join(secrets.choice(string.ascii_lowercase) for _ in range(3))
        candidate = f"{base[:18]}{suffix}"
    return candidate


@auth_bp.route("/auth/google")
def google_login():
    """Initiate Google OAuth 2.0 authorization flow for signup or login."""
    client_id = current_app.config.get("GOOGLE_CLIENT_ID")
    client_secret = current_app.config.get("GOOGLE_CLIENT_SECRET")
    source = request.args.get("source", "register")
    fallback_endpoint = "auth.login" if source == "login" else "auth.register"

    if not client_id or not client_secret:
        flash(
            "Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in your .env file.",
            "warning",
        )
        return redirect(url_for(fallback_endpoint))

    state = secrets.token_urlsafe(24)
    session["google_oauth_state"] = state
    session["google_oauth_source"] = fallback_endpoint

    params = {
        "client_id": client_id,
        "redirect_uri": url_for("auth.google_callback", _external=True),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params))


@auth_bp.route("/auth/google/callback")
def google_callback():
    """Handle Google OAuth 2.0 callback, create/login user, and start session."""
    fallback_endpoint = session.pop("google_oauth_source", "auth.register")
    expected_state = session.pop("google_oauth_state", None)
    incoming_state = request.args.get("state")

    if not expected_state or incoming_state != expected_state:
        flash("Google authentication state mismatch. Please try again.", "danger")
        return redirect(url_for(fallback_endpoint))

    if request.args.get("error"):
        flash("Google sign-in was cancelled or denied.", "warning")
        return redirect(url_for(fallback_endpoint))

    code = request.args.get("code")
    if not code:
        flash("Missing authorization code from Google.", "danger")
        return redirect(url_for(fallback_endpoint))

    client_id = current_app.config.get("GOOGLE_CLIENT_ID")
    client_secret = current_app.config.get("GOOGLE_CLIENT_SECRET")

    try:
        token_resp = http_requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": url_for("auth.google_callback", _external=True),
                "grant_type": "authorization_code",
            },
            timeout=10,
        )
        token_resp.raise_for_status()
        access_token = token_resp.json().get("access_token")
        if not access_token:
            raise ValueError("Missing access token in Google response")

        userinfo_resp = http_requests.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        )
        userinfo_resp.raise_for_status()
        profile = userinfo_resp.json()
    except Exception as e:
        logger.error(f"Google OAuth token/userinfo exchange failed: {e}")
        flash("Could not verify your Google account. Please try again.", "danger")
        return redirect(url_for(fallback_endpoint))

    email = (profile.get("email") or "").strip().lower()
    picture = (profile.get("picture") or "").strip()
    if not email or not profile.get("email_verified", False):
        flash("Your Google account must have a verified email address.", "danger")
        return redirect(url_for(fallback_endpoint))

    user = User.query.filter(User.email.ilike(email)).first()
    if user:
        if not user.is_active:
            flash("This account has been deactivated.", "danger")
            return redirect(url_for("auth.login"))
        if picture and (
            not user.profile_pic
            or user.profile_pic == "default.png"
            or user.profile_pic.startswith(("http://", "https://"))
        ):
            user.profile_pic = picture
            db.session.commit()
        session.permanent = True
        login_user(user, remember=True)
        flash(f"Welcome back, {user.username}! Signed in with Google.", "success")
        return render_template(
            "oauth_welcome.html",
            username=user.username,
            redirect_url=url_for("user.dashboard"),
        )

    username = _generate_unique_google_username(profile.get("name", ""), email)
    user = User(
        username=username,
        email=email,
        password=generate_password_hash(secrets.token_urlsafe(32)),
        profile_pic=picture or "default.png",
    )
    db.session.add(user)
    db.session.commit()
    session.permanent = True
    login_user(user, remember=True)
    logger.info(f"New user registered via Google OAuth: {user.username}")
    flash(f"Account created with Google! Welcome to SkillSwap, {user.username} 🎉", "success")
    return render_template(
        "oauth_welcome.html",
        username=user.username,
        redirect_url=url_for("user.dashboard"),
    )
