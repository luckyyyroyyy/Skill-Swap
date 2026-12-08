import json
import os
import logging
from flask import (
    Blueprint,
    render_template,
    redirect,
    url_for,
    flash,
    current_app,
    request,
)
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from extensions import db
from models import User, Skill, AvailabilitySlot, PortfolioProject, SkillBounty, Workshop
from forms import SkillForm, EditProfileForm, AvailabilityForm, PortfolioProjectForm
from utils import (
    find_matches,
    find_swap_rings,
    check_and_award_badges,
    XP_ADD_SKILL,
    convert_availability_to_viewer_tz,
    compute_review_rubric,
    clean_github_username,
    fetch_github_stats,
    invalidate_match_cache,
)

user_bp = Blueprint("user", __name__)
logger = logging.getLogger(__name__)


@user_bp.route("/dashboard")
@login_required
def dashboard():
    from models import SwapRequest
    from forms import SkillForm

    form = SkillForm()
    all_matches = find_matches(current_user)
    matches = all_matches[:4]

    offers = [s for s in current_user.skills if s.type == "offer"]
    wants = [s for s in current_user.skills if s.type == "want"]
    received_requests = (
        SwapRequest.query.filter_by(receiver_id=current_user.id)
        .order_by(SwapRequest.created_at.desc())
        .all()
    )
    sent_requests = SwapRequest.query.filter_by(
        sender_id=current_user.id
    ).order_by(SwapRequest.created_at.desc()).all()

    # Active swap sessions
    active_swaps = [r for r in received_requests if r.status == "accepted"] + [s for s in sent_requests if s.status == "accepted"]
    pending_incoming = [r for r in received_requests if r.status == "pending"]

    # XP & Level thresholds
    xp = current_user.xp
    if xp < 100:
        current_rank = "Beginner 🌱"
        next_rank = "Skilled 🚀"
        rank_base = 0
        rank_target = 100
    elif xp < 300:
        current_rank = "Skilled 🚀"
        next_rank = "Expert 🔥"
        rank_base = 100
        rank_target = 300
    elif xp < 600:
        current_rank = "Expert 🔥"
        next_rank = "Master 👑"
        rank_base = 300
        rank_target = 600
    else:
        current_rank = "Master 👑"
        next_rank = "Grandmaster ⚡"
        rank_base = 600
        rank_target = 1000

    rank_progress_pct = min(100, max(5, int(((xp - rank_base) / (rank_target - rank_base)) * 100)))

    rings_count = len(find_swap_rings(current_user, limit=10))
    open_bounties_count = SkillBounty.query.filter_by(status="open").count()
    upcoming_workshops_count = Workshop.query.filter_by(status="upcoming").count()

    return render_template(
        "dashboard.html",
        matches=matches,
        all_matches_count=len(all_matches),
        form=form,
        offers=offers,
        wants=wants,
        received_requests=received_requests,
        pending_incoming=pending_incoming,
        sent_requests=sent_requests,
        active_swaps=active_swaps,
        current_rank=current_rank,
        next_rank=next_rank,
        rank_base=rank_base,
        rank_target=rank_target,
        rank_progress_pct=rank_progress_pct,
        rings_count=rings_count,
        open_bounties_count=open_bounties_count,
        upcoming_workshops_count=upcoming_workshops_count,
    )


@user_bp.route("/discover")
@login_required
def discover():
    category_filter = request.args.get("category")
    search_query = (request.args.get("q") or "").strip().lower()
    proficiency_filter = request.args.get("proficiency") or ""
    view_mode = request.args.get("view", "stack")

    all_matches = find_matches(current_user, category=category_filter)
    if search_query:
        all_matches = [
            (u, s)
            for (u, s) in all_matches
            if search_query in u.username.lower()
            or any(search_query in sk.name.lower() for sk in u.skills)
        ]
    if proficiency_filter:
        all_matches = [
            (u, s)
            for (u, s) in all_matches
            if any(sk.type == "offer" and sk.proficiency_level == proficiency_filter for sk in u.skills)
        ]

    return render_template(
        "discover.html",
        matches=all_matches,
        current_category=category_filter,
        search_query=request.args.get("q", ""),
        proficiency_filter=proficiency_filter,
        view_mode=view_mode,
    )


@user_bp.route("/profile/<username>")
@login_required
def profile(username):
    user = User.query.filter_by(username=username).first_or_404()
    offered_skills = [skill for skill in user.skills if skill.type == "offer"]
    wanted_skills = [skill for skill in user.skills if skill.type == "want"]
    
    from forms import ReviewForm
    from models import Review
    
    review_form = ReviewForm()
    has_reviewed = False
    
    if current_user.id != user.id:
        existing_review = Review.query.filter_by(
            reviewer_id=current_user.id, reviewed_user_id=user.id
        ).first()
        if existing_review:
            has_reviewed = True

    # Join Review with User to get the reviewer's details easily
    reviews_data = db.session.query(Review, User).join(
        User, Review.reviewer_id == User.id
    ).filter(
        Review.reviewed_user_id == user.id
    ).order_by(Review.created_at.desc()).all()

    # Availability calculation
    viewer_availability = []
    if current_user.is_authenticated and getattr(current_user, 'timezone', None):
        for slot in user.availability:
            new_day, new_start, new_end = convert_availability_to_viewer_tz(slot, user.timezone or "UTC", current_user.timezone)
            viewer_availability.append({
                'day_of_week': new_day,
                'start_time': new_start,
                'end_time': new_end
            })
    else:
        for slot in user.availability:
            viewer_availability.append({
                'day_of_week': slot.day_of_week,
                'start_time': slot.start_time,
                'end_time': slot.end_time
            })

    rubric = compute_review_rubric(user.id)
    gh_handle = clean_github_username(user.github_username)
    if gh_handle and gh_handle != user.github_username:
        user.github_username = gh_handle
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()

    github_stats = None
    if user.github_stats_json:
        try:
            github_stats = json.loads(user.github_stats_json)
        except Exception:
            github_stats = None
    if gh_handle and not github_stats and not current_app.config.get("TESTING"):
        fetched = fetch_github_stats(gh_handle)
        if fetched:
            github_stats = fetched
            user.github_stats_json = json.dumps(fetched)
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()

    return render_template(
        "profile.html",
        user=user,
        offered_skills=offered_skills,
        wanted_skills=wanted_skills,
        review_form=review_form,
        has_reviewed=has_reviewed,
        reviews_data=reviews_data,
        viewer_availability=viewer_availability,
        rubric=rubric,
        github_stats=github_stats,
        gh_handle=gh_handle,
    )


@user_bp.route("/profile/sync_github", methods=["POST"])
@login_required
def sync_github():
    gh_handle = clean_github_username(current_user.github_username)
    if not gh_handle:
        flash("Set your GitHub username in Edit Profile first.", "warning")
        return redirect(url_for("user.edit_profile"))

    current_user.github_username = gh_handle
    stats = fetch_github_stats(gh_handle)
    if not stats:
        flash("Could not reach GitHub API right now. Please check your username or try later.", "warning")
        return redirect(url_for("user.profile", username=current_user.username))

    try:
        current_user.github_stats_json = json.dumps(stats)
        db.session.commit()
        flash("Live GitHub repository telemetry synced!", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error syncing GitHub stats: {e}")
        flash("Could not save GitHub stats.", "danger")
    return redirect(url_for("user.profile", username=current_user.username))


@user_bp.route("/add_availability", methods=["POST"])
@login_required
def add_availability():
    form = AvailabilityForm()
    if form.validate_on_submit():
        try:
            slot = AvailabilitySlot(
                user_id=current_user.id,
                day_of_week=int(form.day_of_week.data),
                start_time=form.start_time.data,
                end_time=form.end_time.data
            )
            db.session.add(slot)
            db.session.commit()
            flash("Availability added successfully!", "success")
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error adding availability for user {current_user.id}: {e}")
            flash("An error occurred.", "danger")
    else:
        for error in form.errors.values():
            flash(str(error), "danger")
    return redirect(url_for("user.edit_profile"))


@user_bp.route("/remove_availability/<int:slot_id>", methods=["POST", "GET"])
@login_required
def remove_availability(slot_id):
    try:
        slot = db.session.get(AvailabilitySlot, slot_id)
        if slot and slot.user_id == current_user.id:
            db.session.delete(slot)
            db.session.commit()
            flash("Availability removed.", "info")
        else:
            flash("Invalid availability slot.", "warning")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error removing availability for user {current_user.id}: {e}")
        flash("An error occurred.", "danger")
    return redirect(url_for("user.edit_profile"))


@user_bp.route("/edit_profile", methods=["GET", "POST"])
@login_required
def edit_profile():
    form = EditProfileForm()
    if form.validate_on_submit():
        try:
            current_user.bio = form.bio.data
            current_user.timezone = form.timezone.data
            current_user.github_username = clean_github_username(form.github_username.data)
            current_user.linkedin_url = form.linkedin_url.data or None
            current_user.portfolio_url = form.portfolio_url.data or None

            if form.profile_pic.data:
                file = form.profile_pic.data

                # Validate image integrity and format using Pillow
                try:
                    from PIL import Image
                    img = Image.open(file)
                    img.verify()
                    if img.format not in ["JPEG", "PNG", "GIF", "WEBP"]:
                        flash(
                            "Invalid file type! Please upload a valid JPEG, PNG, or GIF image.",
                            "danger",
                        )
                        return redirect(url_for("user.edit_profile"))
                    file.seek(0)
                except Exception as img_err:
                    logger.warning(f"Invalid image uploaded: {img_err}")
                    flash(
                        "Corrupted or invalid image file! Please choose a valid image.",
                        "danger",
                    )
                    return redirect(url_for("user.edit_profile"))

                import uuid
                raw_filename = secure_filename(file.filename)
                filename = f"{uuid.uuid4().hex}_{raw_filename}"
                filepath = os.path.join(
                    current_app.config["UPLOAD_FOLDER"], filename
                )
                os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
                file.save(filepath)
                current_user.profile_pic = filename
                logger.info(
                    f"Profile picture updated for user {current_user.username}"
                )

            db.session.commit()
            logger.info(f"Profile updated for user {current_user.username}")
            flash("Profile updated successfully!", "success")
            return redirect(
                url_for("user.profile", username=current_user.username)
            )
        except Exception as e:
            db.session.rollback()
            logger.error(
                f"Error updating profile for user {current_user.id}: {e}"
            )
            flash("An error occurred. Please try again.", "danger")

    elif request.method == "GET":
        form.bio.data = current_user.bio
        form.timezone.data = current_user.timezone
        form.github_username.data = current_user.github_username
        form.linkedin_url.data = current_user.linkedin_url
        form.portfolio_url.data = current_user.portfolio_url

    availability_form = AvailabilityForm()
    portfolio_form = PortfolioProjectForm()
    return render_template("edit_profile.html", form=form, availability_form=availability_form, portfolio_form=portfolio_form)


def _save_portfolio_image(file):
    """Save an uploaded portfolio cover image cleanly and return its stored filename."""
    if not file or not getattr(file, "filename", None):
        return None
    import uuid
    raw_name = secure_filename(file.filename)
    if not raw_name:
        return None
    filename = f"{uuid.uuid4().hex}_{raw_name}"
    filepath = os.path.join(current_app.root_path, "static", "portfolio_pics", filename)
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    file.save(filepath)
    return filename


@user_bp.route("/add_portfolio_project", methods=["POST"])
@login_required
def add_portfolio_project():
    form = PortfolioProjectForm()
    if form.validate_on_submit():
        try:
            filename = _save_portfolio_image(form.image.data)
            url_val = (form.project_url.data or "").strip()
            if url_val and not url_val.startswith(("http://", "https://")):
                url_val = f"https://{url_val}"

            project = PortfolioProject(
                user_id=current_user.id,
                title=form.title.data.strip(),
                description=(form.description.data or "").strip() or None,
                project_url=url_val or None,
                image_url=filename,
            )
            db.session.add(project)
            db.session.commit()
            flash("Portfolio project added successfully!", "success")
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error adding portfolio project: {e}")
            flash("An error occurred.", "danger")
    return redirect(url_for("user.edit_profile"))


@user_bp.route("/edit_portfolio_project/<int:project_id>", methods=["POST"])
@login_required
def edit_portfolio_project(project_id):
    project = db.session.get(PortfolioProject, project_id)
    if not project or project.user_id != current_user.id:
        flash("Project not found or unauthorized.", "danger")
        return redirect(url_for("user.edit_profile"))

    title = (request.form.get("title") or "").strip()
    if not title or len(title) > 100:
        flash("Please provide a project title (1–100 characters).", "danger")
        return redirect(url_for("user.edit_profile"))

    try:
        project.title = title
        project.description = (request.form.get("description") or "").strip() or None
        url_val = (request.form.get("project_url") or "").strip()
        if url_val and not url_val.startswith(("http://", "https://")):
            url_val = f"https://{url_val}"
        project.project_url = url_val or None

        uploaded = request.files.get("image")
        new_img = _save_portfolio_image(uploaded)
        if new_img:
            project.image_url = new_img

        db.session.commit()
        flash(f"Updated '{project.title}' successfully! ✨", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error editing portfolio project {project_id}: {e}")
        flash("Could not update project. Please try again.", "danger")
    return redirect(url_for("user.edit_profile"))


@user_bp.route("/remove_portfolio_project/<int:project_id>", methods=["POST"])
@login_required
def remove_portfolio_project(project_id):
    project = db.session.get(PortfolioProject, project_id)
    if project and project.user_id == current_user.id:
        db.session.delete(project)
        db.session.commit()
        flash("Project removed.", "info")
    return redirect(url_for("user.edit_profile"))


@user_bp.route("/delete_account", methods=["POST"])
@login_required
def delete_account():
    try:
        current_user.is_active = False
        db.session.commit()
        logger.info(f"User {current_user.username} deactivated their account")
        flash("Your account has been deleted.", "info")
        from flask_login import logout_user

        logout_user()
        return redirect(url_for("main.landing"))
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting account for user {current_user.id}: {e}")
        flash("An error occurred. Please try again.", "danger")
        return redirect(url_for("user.edit_profile"))


@user_bp.route("/add_skill", methods=["POST"])
@login_required
def add_skill():
    form = SkillForm()
    if form.validate_on_submit():
        try:
            new_skill = Skill(
                name=form.name.data,
                category=form.category.data,
                type=form.type.data,
                proficiency_level=form.proficiency_level.data,
                user_id=current_user.id,
            )
            db.session.add(new_skill)
            current_user.xp += XP_ADD_SKILL
            check_and_award_badges(current_user)
            db.session.commit()
            invalidate_match_cache()
            logger.info(
                f"User {current_user.username} added skill: {new_skill.name}"
            )
            flash(
                f"Skill added successfully! +{XP_ADD_SKILL} XP 🚀", "success"
            )
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error adding skill for user {current_user.id}: {e}")
            flash("Error adding skill. Please try again.", "danger")
    else:
        for error in form.errors.values():
            flash(str(error), "danger")
    return redirect(request.referrer or url_for("user.dashboard"))


@user_bp.route("/delete_skill/<int:skill_id>", methods=["POST", "GET"])
@login_required
def delete_skill(skill_id):
    try:
        skill = db.session.get(Skill, skill_id)
        if not skill or skill.user_id != current_user.id:
            flash("Skill not found or unauthorized.", "danger")
            return redirect(url_for("user.dashboard"))
        skill_name = skill.name
        db.session.delete(skill)
        db.session.commit()
        invalidate_match_cache()
        logger.info(f"User {current_user.username} removed skill {skill_name}")
        flash(f"Removed skill {skill_name}.", "info")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error deleting skill {skill_id}: {e}")
        flash("An error occurred while removing the skill.", "danger")
    return redirect(request.referrer or url_for("user.dashboard"))
