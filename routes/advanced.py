import json
import logging
import uuid
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from extensions import db
from models import (
    CreditTransaction,
    Review,
    Skill,
    SkillAssessment,
    SkillBounty,
    SwapRequest,
    SwapRing,
    SwapRingMember,
    User,
    Workshop,
    WorkshopEnrollment,
    utc_now,
)
from utils import (
    XP_COMPLETE_BOUNTY,
    XP_COMPLETE_RING,
    XP_HOST_WORKSHOP,
    XP_VERIFY_SKILL,
    award_xp,
    build_certificate_digest,
    check_and_award_badges,
    compute_review_rubric,
    create_notification,
    find_swap_rings,
    get_assessment_questions,
    invalidate_match_cache,
    record_credit_tx,
)

adv_bp = Blueprint("adv", __name__)
logger = logging.getLogger(__name__)


# =========================================================================
# 1. MULTI-WAY SWAP RINGS (A -> B -> C -> A)
# =========================================================================
@adv_bp.route("/rings")
@login_required
def rings():
    discovered_rings = find_swap_rings(current_user, limit=8)

    my_memberships = (
        SwapRingMember.query.filter_by(user_id=current_user.id)
        .order_by(SwapRingMember.id.desc())
        .all()
    )
    my_rings = [m.ring for m in my_memberships]

    return render_template(
        "rings.html",
        discovered_rings=discovered_rings,
        my_rings=my_rings,
    )


@adv_bp.route("/rings/propose", methods=["POST"])
@login_required
def propose_ring():
    try:
        b_id = request.form.get("b_id", type=int)
        c_id = request.form.get("c_id", type=int)
        skill_ab = request.form.get("skill_ab", "").strip()
        skill_bc = request.form.get("skill_bc", "").strip()
        skill_ca = request.form.get("skill_ca", "").strip()
        score = request.form.get("synergy_score", type=int) or 90

        b_user = db.session.get(User, b_id) if b_id else None
        c_user = db.session.get(User, c_id) if c_id else None
        if not b_user or not c_user or len({current_user.id, b_user.id, c_user.id}) != 3:
            flash("Invalid 3-way swap ring participants.", "danger")
            return redirect(url_for("adv.rings"))

        ring = SwapRing(
            title=f"{current_user.username} → {b_user.username} → {c_user.username}",
            status="proposed",
            synergy_score=score,
        )
        db.session.add(ring)
        db.session.flush()

        m_a = SwapRingMember(
            ring_id=ring.id,
            user_id=current_user.id,
            teaches_skill=skill_ca or "Core Skill",
            learns_skill=skill_ab or "Target Skill",
            teaches_to_user_id=c_user.id,
            learns_from_user_id=b_user.id,
            accepted=True,
        )
        m_b = SwapRingMember(
            ring_id=ring.id,
            user_id=b_user.id,
            teaches_skill=skill_ab or "Core Skill",
            learns_skill=skill_bc or "Target Skill",
            teaches_to_user_id=current_user.id,
            learns_from_user_id=c_user.id,
            accepted=False,
        )
        m_c = SwapRingMember(
            ring_id=ring.id,
            user_id=c_user.id,
            teaches_skill=skill_bc or "Core Skill",
            learns_skill=skill_ca or "Target Skill",
            teaches_to_user_id=b_user.id,
            learns_from_user_id=current_user.id,
            accepted=False,
        )
        db.session.add_all([m_a, m_b, m_c])
        db.session.commit()

        create_notification(
            b_user.id,
            f"🔄 {current_user.username} invited you to a 3-way Swap Ring ({ring.title})!",
        )
        create_notification(
            c_user.id,
            f"🔄 {current_user.username} invited you to a 3-way Swap Ring ({ring.title})!",
        )
        flash("3-Way Swap Ring proposed! Notifications sent to both peers.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error proposing swap ring: {e}")
        flash("Could not propose swap ring.", "danger")
    return redirect(url_for("adv.rings"))


@adv_bp.route("/rings/<int:ring_id>/respond", methods=["POST"])
@login_required
def respond_ring(ring_id):
    ring = db.session.get(SwapRing, ring_id)
    if not ring:
        abort(404)
    member = SwapRingMember.query.filter_by(ring_id=ring_id, user_id=current_user.id).first()
    if not member:
        abort(403)

    action = request.form.get("action")
    try:
        if action == "accept":
            member.accepted = True
            if all(m.accepted for m in ring.members):
                ring.status = "active"
                for m in ring.members:
                    if m.user_id != current_user.id:
                        create_notification(m.user_id, f"🎉 Swap Ring '{ring.title}' is now ACTIVE!")
            db.session.commit()
            flash("Accepted Swap Ring invitation!", "success")
        elif action == "decline":
            ring.status = "declined"
            db.session.commit()
            flash("Declined Swap Ring.", "info")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error responding to ring {ring_id}: {e}")
        flash("Could not update ring status.", "danger")
    return redirect(url_for("adv.rings"))


@adv_bp.route("/rings/<int:ring_id>/complete", methods=["POST"])
@login_required
def complete_ring(ring_id):
    ring = db.session.get(SwapRing, ring_id)
    if not ring:
        abort(404)
    member = SwapRingMember.query.filter_by(ring_id=ring_id, user_id=current_user.id).first()
    if not member:
        abort(403)

    if ring.status != "active":
        flash("Only active swap rings can be confirmed complete.", "warning")
        return redirect(url_for("adv.rings"))

    try:
        member.confirmed_complete = True
        if all(m.confirmed_complete for m in ring.members):
            ring.status = "completed"
            ring.completed_at = utc_now()
            for m in ring.members:
                u = db.session.get(User, m.user_id)
                if u:
                    record_credit_tx(u, 2, "ring_reward", f"Completed 3-Way Swap Ring: {ring.title}")
                    u.xp = (u.xp or 0) + XP_COMPLETE_RING
                    check_and_award_badges(u)
            flash(f"Swap Ring completed! All 3 members earned +{XP_COMPLETE_RING} XP & +2 Credits 🎉", "success")
        else:
            flash("Your completion signoff is recorded! Waiting for remaining ring members.", "info")
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error completing ring {ring_id}: {e}")
        flash("Could not complete ring.", "danger")
    return redirect(url_for("adv.rings"))


# =========================================================================
# 2. TIME-BANK ESCROW LEDGER & OPEN SKILL BOUNTIES
# =========================================================================
@adv_bp.route("/bounties")
@login_required
def bounties():
    status_filter = request.args.get("status", "open")
    query = SkillBounty.query
    if status_filter != "all":
        query = query.filter_by(status=status_filter)
    open_bounties = query.order_by(SkillBounty.created_at.desc()).all()

    my_bounties = (
        SkillBounty.query.filter(
            or_(SkillBounty.creator_id == current_user.id, SkillBounty.claimer_id == current_user.id)
        )
        .order_by(SkillBounty.created_at.desc())
        .all()
    )
    ledger = (
        CreditTransaction.query.filter_by(user_id=current_user.id)
        .order_by(CreditTransaction.created_at.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "bounties.html",
        bounties=open_bounties,
        my_bounties=my_bounties,
        ledger=ledger,
        status_filter=status_filter,
    )


@adv_bp.route("/bounties/create", methods=["POST"])
@login_required
def create_bounty():
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    category = request.form.get("category", "Programming")
    reward_credits = request.form.get("reward_credits", type=int) or 1

    if not title or not description or reward_credits < 1 or reward_credits > 20:
        flash("Provide a valid title, description, and 1–20 credit reward.", "danger")
        return redirect(url_for("adv.bounties"))

    current_credits = current_user.credits if current_user.credits is not None else 3
    if current_credits < reward_credits:
        flash("Insufficient Time-Bank Credits to lock in escrow for this bounty.", "warning")
        return redirect(url_for("adv.bounties"))

    try:
        bounty = SkillBounty(
            creator_id=current_user.id,
            title=title,
            description=description,
            category=category,
            reward_credits=reward_credits,
            status="open",
        )
        db.session.add(bounty)
        record_credit_tx(
            current_user,
            -reward_credits,
            "bounty_escrow",
            f"Escrowed {reward_credits} credits for bounty: {title}",
        )
        db.session.commit()
        flash(f"Bounty posted! {reward_credits} credits locked safely in escrow.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error creating bounty: {e}")
        flash("Could not create bounty.", "danger")
    return redirect(url_for("adv.bounties"))


@adv_bp.route("/bounties/<int:bounty_id>/claim", methods=["POST"])
@login_required
def claim_bounty(bounty_id):
    bounty = db.session.get(SkillBounty, bounty_id)
    if not bounty:
        abort(404)
    if bounty.creator_id == current_user.id:
        flash("You cannot claim your own bounty.", "warning")
        return redirect(url_for("adv.bounties"))
    if bounty.status != "open":
        flash("This bounty is no longer open.", "warning")
        return redirect(url_for("adv.bounties"))

    try:
        bounty.claimer_id = current_user.id
        bounty.status = "claimed"
        db.session.commit()
        create_notification(
            bounty.creator_id,
            f"🎯 {current_user.username} claimed your Skill Bounty: '{bounty.title}'!",
        )
        flash("Bounty claimed! Coordinate with the requester and deliver.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error claiming bounty {bounty_id}: {e}")
        flash("Could not claim bounty.", "danger")
    return redirect(url_for("adv.bounties"))


@adv_bp.route("/bounties/<int:bounty_id>/complete", methods=["POST"])
@login_required
def complete_bounty(bounty_id):
    bounty = db.session.get(SkillBounty, bounty_id)
    if not bounty:
        abort(404)
    if bounty.creator_id != current_user.id:
        abort(403)
    if bounty.status != "claimed" or not bounty.claimer:
        flash("Only claimed bounties can be marked completed.", "warning")
        return redirect(url_for("adv.bounties"))

    try:
        bounty.status = "completed"
        bounty.completed_at = utc_now()
        record_credit_tx(
            bounty.claimer,
            bounty.reward_credits,
            "bounty_payout",
            f"Earned {bounty.reward_credits} credits for completing bounty: {bounty.title}",
        )
        bounty.claimer.xp = (bounty.claimer.xp or 0) + XP_COMPLETE_BOUNTY
        check_and_award_badges(bounty.claimer)
        db.session.commit()
        create_notification(
            bounty.claimer.id,
            f"🪙 Escrow released! You received +{bounty.reward_credits} credits for '{bounty.title}'!",
        )
        flash(f"Escrow released! {bounty.claimer.username} received {bounty.reward_credits} credits.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error completing bounty {bounty_id}: {e}")
        flash("Could not complete bounty.", "danger")
    return redirect(url_for("adv.bounties"))


@adv_bp.route("/bounties/<int:bounty_id>/cancel", methods=["POST"])
@login_required
def cancel_bounty(bounty_id):
    bounty = db.session.get(SkillBounty, bounty_id)
    if not bounty:
        abort(404)
    if bounty.creator_id != current_user.id:
        abort(403)
    if bounty.status != "open":
        flash("Only open unclaimed bounties can be cancelled.", "warning")
        return redirect(url_for("adv.bounties"))

    try:
        bounty.status = "cancelled"
        record_credit_tx(
            current_user,
            bounty.reward_credits,
            "bounty_refund",
            f"Escrow refunded for cancelled bounty: {bounty.title}",
        )
        db.session.commit()
        flash(f"Bounty cancelled and {bounty.reward_credits} credits refunded.", "info")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error cancelling bounty {bounty_id}: {e}")
        flash("Could not cancel bounty.", "danger")
    return redirect(url_for("adv.bounties"))


# =========================================================================
# 3. SKILL VERIFICATION ASSESSMENTS
# =========================================================================
@adv_bp.route("/verify_skill/<int:skill_id>", methods=["GET", "POST"])
@login_required
def verify_skill(skill_id):
    skill = db.session.get(Skill, skill_id)
    if not skill or skill.user_id != current_user.id:
        abort(404 if not skill else 403)

    questions = get_assessment_questions(skill.category)

    if request.method == "POST":
        correct = 0
        for idx, q in enumerate(questions):
            ans = request.form.get(f"q_{idx}", type=int)
            if ans == q["answer"]:
                correct += 1
        total = len(questions)
        pct = round((correct / total) * 100) if total else 0
        passed = correct >= 2

        try:
            assessment = SkillAssessment(
                user_id=current_user.id,
                skill_id=skill.id,
                category=skill.category,
                score=correct,
                total_questions=total,
                passed=passed,
            )
            db.session.add(assessment)

            if passed:
                already_verified = skill.is_verified
                skill.is_verified = True
                skill.verified_score = pct
                if not already_verified:
                    current_user.xp = (current_user.xp or 0) + XP_VERIFY_SKILL
                    check_and_award_badges(current_user)
                db.session.commit()
                invalidate_match_cache()
                flash(
                    f"✅ Passed ({correct}/{total} • {pct}%)! '{skill.name}' now carries a Verified Skill seal.",
                    "success",
                )
                return redirect(url_for("user.dashboard"))
            else:
                db.session.commit()
                flash(
                    f"Scored {correct}/{total} ({pct}%). Score at least 2/{total} to verify '{skill.name}'. Try again!",
                    "warning",
                )
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error saving assessment: {e}")
            flash("Could not grade assessment.", "danger")

    return render_template("verify_skill.html", skill=skill, questions=questions)


# =========================================================================
# 4. LIVE GROUP MICRO-WORKSHOPS (1-TO-MANY)
# =========================================================================
@adv_bp.route("/workshops")
@login_required
def workshops():
    upcoming = Workshop.query.filter_by(status="upcoming").order_by(Workshop.scheduled_at.asc()).all()
    completed = Workshop.query.filter_by(status="completed").order_by(Workshop.scheduled_at.desc()).limit(6).all()
    enrolled_ids = {e.workshop_id for e in WorkshopEnrollment.query.filter_by(user_id=current_user.id).all()}
    return render_template(
        "workshops.html",
        upcoming=upcoming,
        completed=completed,
        enrolled_ids=enrolled_ids,
    )


@adv_bp.route("/workshops/create", methods=["POST"])
@login_required
def create_workshop():
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    category = request.form.get("category", "Programming")
    scheduled_str = request.form.get("scheduled_at", "").strip()
    max_seats = request.form.get("max_seats", type=int) or 6
    credit_cost = request.form.get("credit_cost", type=int) or 1

    if not title or not description or not scheduled_str:
        flash("Please complete all required workshop fields.", "danger")
        return redirect(url_for("adv.workshops"))

    try:
        scheduled_at = datetime.fromisoformat(scheduled_str)
        ws = Workshop(
            host_id=current_user.id,
            title=title,
            description=description,
            category=category,
            scheduled_at=scheduled_at,
            max_seats=max(2, min(25, max_seats)),
            credit_cost=max(1, min(10, credit_cost)),
            room_code=f"SkillSwap-Workshop-{uuid.uuid4().hex[:8]}",
            status="upcoming",
        )
        db.session.add(ws)
        db.session.commit()
        flash(f"Workshop '{title}' scheduled! Learners can now reserve seats.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error creating workshop: {e}")
        flash("Could not schedule workshop. Check date format.", "danger")
    return redirect(url_for("adv.workshops"))


@adv_bp.route("/workshops/<int:workshop_id>/enroll", methods=["POST"])
@login_required
def enroll_workshop(workshop_id):
    ws = db.session.get(Workshop, workshop_id)
    if not ws:
        abort(404)
    if ws.host_id == current_user.id:
        flash("You are the host of this workshop.", "info")
        return redirect(url_for("adv.workshops"))
    if ws.status != "upcoming":
        flash("Enrollment is closed for this workshop.", "warning")
        return redirect(url_for("adv.workshops"))
    if WorkshopEnrollment.query.filter_by(workshop_id=ws.id, user_id=current_user.id).first():
        flash("You are already enrolled in this workshop!", "info")
        return redirect(url_for("adv.workshops"))
    if len(ws.enrollments) >= ws.max_seats:
        flash("This workshop is full.", "warning")
        return redirect(url_for("adv.workshops"))

    current_credits = current_user.credits if current_user.credits is not None else 3
    if current_credits < ws.credit_cost:
        flash("Insufficient Time-Bank Credits to enroll.", "warning")
        return redirect(url_for("adv.workshops"))

    try:
        enrollment = WorkshopEnrollment(
            workshop_id=ws.id, user_id=current_user.id, credits_paid=ws.credit_cost
        )
        db.session.add(enrollment)
        record_credit_tx(
            current_user,
            -ws.credit_cost,
            "workshop_fee",
            f"Reserved seat in workshop: {ws.title}",
        )
        db.session.commit()
        create_notification(
            ws.host_id,
            f"🎓 {current_user.username} enrolled in your workshop '{ws.title}'!",
        )
        flash("Seat reserved! You can launch the live room when ready.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error enrolling in workshop {workshop_id}: {e}")
        flash("Could not enroll in workshop.", "danger")
    return redirect(url_for("adv.workshops"))


@adv_bp.route("/workshops/<int:workshop_id>/room")
@login_required
def workshop_room(workshop_id):
    ws = db.session.get(Workshop, workshop_id)
    if not ws:
        abort(404)
    is_enrolled = WorkshopEnrollment.query.filter_by(workshop_id=ws.id, user_id=current_user.id).first() is not None
    if ws.host_id != current_user.id and not is_enrolled:
        abort(403)
    return render_template("workshop_room.html", workshop=ws)


@adv_bp.route("/workshops/<int:workshop_id>/complete", methods=["POST"])
@login_required
def complete_workshop(workshop_id):
    ws = db.session.get(Workshop, workshop_id)
    if not ws:
        abort(404)
    if ws.host_id != current_user.id:
        abort(403)
    if ws.status != "upcoming":
        flash("Workshop already completed.", "warning")
        return redirect(url_for("adv.workshops"))

    try:
        ws.status = "completed"
        total_pool = sum(e.credits_paid for e in ws.enrollments)
        if total_pool > 0:
            record_credit_tx(
                ws.host,
                total_pool,
                "workshop_payout",
                f"Earned {total_pool} credits hosting workshop: {ws.title}",
            )
        ws.host.xp = (ws.host.xp or 0) + XP_HOST_WORKSHOP
        check_and_award_badges(ws.host)
        db.session.commit()
        flash(f"Workshop completed! +{XP_HOST_WORKSHOP} XP and +{total_pool} pooled credits awarded.", "success")
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error completing workshop {workshop_id}: {e}")
        flash("Could not complete workshop.", "danger")
    return redirect(url_for("adv.workshops"))


# =========================================================================
# 5. VERIFIABLE PUBLIC SKILL CERTIFICATE & TRANSCRIPT
# =========================================================================
@adv_bp.route("/certificate/<username>")
def certificate(username):
    user = User.query.filter_by(username=username).first_or_404()
    offered_skills = [s for s in user.skills if s.type == "offer"]
    verified_skills = [s for s in offered_skills if s.is_verified]
    completed_swaps = SwapRequest.query.filter(
        SwapRequest.status == "completed",
        or_(SwapRequest.sender_id == user.id, SwapRequest.receiver_id == user.id),
    ).count()
    rubric = compute_review_rubric(user.id)
    digest = build_certificate_digest(user, len(verified_skills), completed_swaps)

    return render_template(
        "certificate.html",
        user=user,
        offered_skills=offered_skills,
        verified_skills=verified_skills,
        completed_swaps=completed_swaps,
        rubric=rubric,
        digest=digest,
    )
