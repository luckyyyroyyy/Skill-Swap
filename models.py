from datetime import datetime, timezone
from extensions import db
from flask_login import UserMixin


def utc_now():
    """Return current UTC timestamp (naive UTC for SQLAlchemy DateTime columns)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# =========================
# USER MODEL
# =========================
class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)

    bio = db.Column(db.Text)
    xp = db.Column(db.Integer, default=0)
    credits = db.Column(db.Integer, default=3)
    badge = db.Column(db.String(50), default="Beginner")
    profile_pic = db.Column(db.String(500), default="default.png")
    rating = db.Column(db.Float, default=0.0)
    total_reviews = db.Column(db.Integer, default=0)
    timezone = db.Column(db.String(50), default="UTC")

    github_username = db.Column(db.String(100), nullable=True)
    github_stats_json = db.Column(db.Text, nullable=True)
    linkedin_url = db.Column(db.String(255), nullable=True)
    portfolio_url = db.Column(db.String(255), nullable=True)

    is_active = db.Column(db.Boolean, default=True)

    created_at = db.Column(db.DateTime, default=utc_now)

    # Relationships
    sent_requests = db.relationship(
        "SwapRequest",
        foreign_keys="SwapRequest.sender_id",
        backref="sender",
        lazy=True,
        cascade="all, delete",
    )
    received_requests = db.relationship(
        "SwapRequest",
        foreign_keys="SwapRequest.receiver_id",
        backref="receiver",
        lazy=True,
        cascade="all, delete",
    )
    badges = db.relationship(
        "UserBadge", backref="user", lazy=True, cascade="all, delete"
    )
    skills = db.relationship(
        "Skill", backref="user", lazy=True, cascade="all, delete"
    )
    availability = db.relationship(
        "AvailabilitySlot", backref="user", lazy=True, cascade="all, delete"
    )
    portfolio_projects = db.relationship(
        "PortfolioProject", backref="user", lazy=True, cascade="all, delete"
    )

    # Level System
    def get_level(self):
        if self.xp < 100:
            return "Beginner 🌱"
        elif self.xp < 300:
            return "Skilled 🚀"
        elif self.xp < 600:
            return "Expert 🔥"
        else:
            return "Master 👑"

    def get_reset_token(self):
        from flask import current_app
        from itsdangerous import URLSafeTimedSerializer as Serializer
        s = Serializer(current_app.config['SECRET_KEY'])
        return s.dumps({'user_id': self.id})

    @staticmethod
    def verify_reset_token(token, max_age=1800):
        from flask import current_app
        from itsdangerous import URLSafeTimedSerializer as Serializer
        s = Serializer(current_app.config['SECRET_KEY'])
        try:
            data = s.loads(token, max_age=max_age)
        except Exception:
            return None
        return db.session.get(User, data['user_id'])

    def has_custom_avatar(self):
        return bool(self.profile_pic and self.profile_pic != "default.png")

    def get_avatar_url(self):
        if self.profile_pic and self.profile_pic.startswith(("http://", "https://")):
            return self.profile_pic
        pic = self.profile_pic or "default.png"
        return f"/static/profile_pics/{pic}"


# =========================
# SKILL MODEL
# =========================
class Skill(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False, default="Other")
    type = db.Column(db.String(20), nullable=False)  # offer / want
    proficiency_level = db.Column(db.String(20), default="Intermediate")  # Beginner / Intermediate / Expert
    endorsements_count = db.Column(db.Integer, default=0)
    is_verified = db.Column(db.Boolean, default=False)
    verified_score = db.Column(db.Integer, nullable=True)

    user_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )


# =========================
# PORTFOLIO PROJECT MODEL
# =========================
class PortfolioProject(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)
    project_url = db.Column(db.String(255), nullable=True)
    image_url = db.Column(db.String(255), nullable=True)

    created_at = db.Column(db.DateTime, default=utc_now)

    user_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )


# =========================
# SWAP REQUEST MODEL
# =========================
class SwapRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    sender_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )
    receiver_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )

    status = db.Column(
        db.String(20), default="pending"
    )  # pending / accepted / rejected / completed

    accepted_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    proposed_time = db.Column(db.DateTime)
    credits_settled = db.Column(db.Boolean, default=False)
    sender_confirmed = db.Column(db.Boolean, default=False)
    receiver_confirmed = db.Column(db.Boolean, default=False)

    session_notes = db.Column(db.Text, nullable=True)
    sandbox_code = db.Column(db.Text, nullable=True)
    sandbox_language = db.Column(db.String(30), default="python")
    whiteboard_data = db.Column(db.Text, nullable=True)
    syllabus_json = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, default=utc_now)


# =========================
# SKILL ENDORSEMENT MODEL
# =========================
class SkillEndorsement(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    skill_id = db.Column(
        db.Integer, db.ForeignKey("skill.id"), nullable=False, index=True
    )
    endorser_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )
    swap_id = db.Column(
        db.Integer, db.ForeignKey("swap_request.id"), nullable=True, index=True
    )

    created_at = db.Column(db.DateTime, default=utc_now)

    skill = db.relationship("Skill", backref=db.backref("endorsements", cascade="all, delete-orphan"))
    endorser = db.relationship("User", foreign_keys=[endorser_id])
    swap = db.relationship("SwapRequest")


# =========================
# REVIEW MODEL (WITH MULTI-AXIS RUBRIC)
# =========================
class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    reviewer_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )
    reviewed_user_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )

    rating = db.Column(db.Integer)
    clarity_rating = db.Column(db.Integer, default=5)
    practicality_rating = db.Column(db.Integer, default=5)
    communication_rating = db.Column(db.Integer, default=5)
    punctuality_rating = db.Column(db.Integer, default=5)
    comment = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=utc_now)


# =========================
# BADGE MODEL
# =========================
class Badge(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.String(200))
    icon = db.Column(db.String(50))  # emoji or icon class


# =========================
# USER BADGE (MANY-TO-MANY)
# =========================
class UserBadge(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )
    badge_id = db.Column(
        db.Integer, db.ForeignKey("badge.id"), nullable=False, index=True
    )

    earned_at = db.Column(db.DateTime, default=utc_now)

    badge = db.relationship("Badge")


# =========================
# NOTIFICATION MODEL
# =========================
class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True)
    message = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, default=False)

    created_at = db.Column(db.DateTime, default=utc_now)

    user = db.relationship("User", backref="notifications")


# =========================
# CHAT MESSAGE MODEL
# =========================
class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    swap_id = db.Column(
        db.Integer,
        db.ForeignKey("swap_request.id"),
        nullable=False,
        index=True,
    )

    sender_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )

    message = db.Column(db.Text, nullable=False)

    created_at = db.Column(db.DateTime, default=utc_now)

    is_read = db.Column(db.Boolean, default=False)

    sender = db.relationship("User")
    swap = db.relationship("SwapRequest", backref="messages")


# =========================
# AVAILABILITY SLOT MODEL
# =========================
class AvailabilitySlot(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False, index=True
    )

    day_of_week = db.Column(db.Integer, nullable=False)  # 0=Monday, 6=Sunday
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)

    created_at = db.Column(db.DateTime, default=utc_now)


# =========================
# 1. MULTI-WAY SWAP RINGS (3-WAY GRAPH CYCLES)
# =========================
class SwapRing(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    status = db.Column(db.String(20), default="proposed")  # proposed / active / completed / declined
    synergy_score = db.Column(db.Integer, default=90)
    created_at = db.Column(db.DateTime, default=utc_now)
    completed_at = db.Column(db.DateTime, nullable=True)

    members = db.relationship(
        "SwapRingMember", backref="ring", lazy=True, cascade="all, delete-orphan"
    )


class SwapRingMember(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ring_id = db.Column(db.Integer, db.ForeignKey("swap_ring.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    teaches_skill = db.Column(db.String(100), nullable=False)
    learns_skill = db.Column(db.String(100), nullable=False)
    teaches_to_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    learns_from_user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    accepted = db.Column(db.Boolean, default=False)
    confirmed_complete = db.Column(db.Boolean, default=False)

    user = db.relationship("User", foreign_keys=[user_id])
    teaches_to = db.relationship("User", foreign_keys=[teaches_to_user_id])
    learns_from = db.relationship("User", foreign_keys=[learns_from_user_id])


# =========================
# 2. TIME-BANK ESCROW LEDGER & SKILL BOUNTIES
# =========================
class CreditTransaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)  # positive or negative
    tx_type = db.Column(db.String(30), nullable=False)  # swap_reward / bounty_escrow / bounty_payout / bounty_refund / workshop_fee / workshop_payout / ring_reward
    description = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now)

    user = db.relationship("User", backref=db.backref("credit_transactions", lazy=True, cascade="all, delete-orphan"))


class SkillBounty(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    creator_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    claimer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True, index=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), default="Programming")
    reward_credits = db.Column(db.Integer, default=2, nullable=False)
    status = db.Column(db.String(20), default="open")  # open / claimed / completed / cancelled
    created_at = db.Column(db.DateTime, default=utc_now)
    completed_at = db.Column(db.DateTime, nullable=True)

    creator = db.relationship("User", foreign_keys=[creator_id], backref="created_bounties")
    claimer = db.relationship("User", foreign_keys=[claimer_id], backref="claimed_bounties")


# =========================
# 3. SKILL VERIFICATION ASSESSMENTS
# =========================
class SkillAssessment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    skill_id = db.Column(db.Integer, db.ForeignKey("skill.id"), nullable=False, index=True)
    category = db.Column(db.String(50), nullable=False)
    score = db.Column(db.Integer, nullable=False)
    total_questions = db.Column(db.Integer, nullable=False)
    passed = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=utc_now)

    user = db.relationship("User", backref=db.backref("assessments", lazy=True, cascade="all, delete-orphan"))
    skill = db.relationship("Skill", backref=db.backref("assessments", lazy=True, cascade="all, delete-orphan"))


# =========================
# 4. GROUP MICRO-WORKSHOPS (1-TO-MANY)
# =========================
class Workshop(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    host_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), default="Programming")
    scheduled_at = db.Column(db.DateTime, nullable=False)
    duration_minutes = db.Column(db.Integer, default=60)
    max_seats = db.Column(db.Integer, default=6)
    credit_cost = db.Column(db.Integer, default=1)
    status = db.Column(db.String(20), default="upcoming")  # upcoming / completed / cancelled
    room_code = db.Column(db.String(80), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now)

    host = db.relationship("User", foreign_keys=[host_id], backref="hosted_workshops")
    enrollments = db.relationship(
        "WorkshopEnrollment", backref="workshop", lazy=True, cascade="all, delete-orphan"
    )


class WorkshopEnrollment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    workshop_id = db.Column(db.Integer, db.ForeignKey("workshop.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    credits_paid = db.Column(db.Integer, default=1)
    joined_at = db.Column(db.DateTime, default=utc_now)

    user = db.relationship("User", foreign_keys=[user_id], backref="workshop_enrollments")
