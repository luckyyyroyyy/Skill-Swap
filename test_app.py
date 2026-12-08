import os
os.environ["FLASK_ENV"] = "testing"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import pytest
from app import app, db
from models import (  # noqa: F401
    User,
    Skill,
    SwapRequest,
    Review,
    Badge,
    UserBadge,
    Notification,
    ChatMessage,
    SkillEndorsement,
    SwapRing,
    SwapRingMember,
    CreditTransaction,
    SkillBounty,
    SkillAssessment,
    Workshop,
    WorkshopEnrollment,
)
from werkzeug.security import generate_password_hash
from datetime import datetime, timedelta
from config import config


@pytest.fixture
def test_client():
    """Create a test client for the app."""
    from extensions import limiter, cache

    app.config.from_object(config["testing"])
    limiter.enabled = False

    with app.app_context():
        assert ":memory:" in str(db.engine.url), f"Refusing to run tests on {db.engine.url}"
        db.session.remove()
        cache.clear()
        # Clear database to prevent unique constraint failures
        db.drop_all()
        db.create_all()
        # Create default badges that exist by default in app
        from models import Badge

        default_badges = [
            Badge(
                name="First Swap",
                description="Completed first swap",
                icon="🎉",
            ),
            Badge(name="Rising Star", description="Earned 200 XP", icon="⭐"),
            Badge(name="Skill Master", description="Earned 500 XP", icon="🔥"),
            Badge(
                name="Trusted Mentor",
                description="Received 5 reviews",
                icon="🏆",
            ),
        ]
        db.session.add_all(default_badges)
        db.session.commit()

        yield app.test_client()
        db.session.remove()
        db.drop_all()


@pytest.fixture
def test_user(test_client):
    """Create a test user."""
    with app.app_context():
        user = User(
            username="testuser",
            email="test@example.com",
            password=generate_password_hash("testpassword123"),
        )
        db.session.add(user)
        db.session.commit()
        # Detach user so it can be merged in test sessions
        db.session.refresh(user)
        db.session.expunge(user)
        return user


@pytest.fixture
def test_user2(test_client):
    """Create a second test user."""
    with app.app_context():
        user = User(
            username="testuser2",
            email="test2@example.com",
            password=generate_password_hash("testpassword123"),
        )
        db.session.add(user)
        db.session.commit()
        # Detach user so it can be merged in test sessions
        db.session.refresh(user)
        db.session.expunge(user)
        return user


class TestAuth:
    """Test authentication routes."""

    def test_landing_page(self, test_client):
        """Test landing page loads."""
        response = test_client.get("/")
        assert response.status_code == 200

    def test_register_get(self, test_client):
        """Test registration page loads."""
        response = test_client.get("/register")
        assert response.status_code == 200

    def test_register_post_invalid(self, test_client):
        """Test registration with invalid data."""
        response = test_client.post(
            "/register",
            data={
                "username": "a",  # Too short
                "email": "invalidemail",
                "password": "short",
                "confirm_password": "short",
            },
        )
        # Should fail validation
        assert response.status_code in [200, 400]

    def test_register_post_success(self, test_client):
        """Test registration redirects to login page instead of dashboard."""
        response = test_client.post(
            "/register",
            data={
                "username": "freshuser",
                "email": "freshuser@example.com",
                "password": "validpassword123",
                "confirm_password": "validpassword123",
            },
            follow_redirects=False,
        )
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


    def test_login_get(self, test_client):
        """Test login page loads."""
        response = test_client.get("/login")
        assert response.status_code == 200

    def test_login_ajax_success(self, test_client, test_user):
        """Test AJAX login returns JSON with username for Apple animation."""
        response = test_client.post(
            "/login",
            data={
                "email": "test@example.com",
                "password": "testpassword123",
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert response.status_code == 200
        data = response.get_json()
        assert data["success"] is True
        assert data["username"] == "testuser"
        assert "/dashboard" in data["redirect_url"]

    def test_login_ajax_invalid(self, test_client, test_user):
        """Test AJAX login with incorrect password returns 401 JSON."""
        response = test_client.post(
            "/login",
            data={
                "email": "test@example.com",
                "password": "wrongpassword",
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        assert response.status_code == 401
        data = response.get_json()
        assert data["success"] is False
        assert "Invalid email or password" in data["message"]


class TestUserModel:
    """Test User model."""

    def test_user_creation(self, test_user):
        """Test user is created correctly."""
        with app.app_context():
            # Merge detached user into current session
            user = db.session.merge(test_user)
            assert user.username == "testuser"
            assert user.email == "test@example.com"
            assert user.xp == 0
            assert user.rating == 0.0

    def test_user_level(self, test_user):
        """Test user level calculation."""
        with app.app_context():
            user = db.session.merge(test_user)
            assert user.get_level() == "Beginner 🌱"

            user.xp = 150
            assert user.get_level() == "Skilled 🚀"

            user.xp = 400
            assert user.get_level() == "Expert 🔥"

            user.xp = 700
            assert user.get_level() == "Master 👑"


class TestSkillModel:
    """Test Skill model."""

    def test_skill_creation(self, test_user):
        """Test skill is created correctly."""
        with app.app_context():
            skill = Skill(
                name="Python Programming", type="offer", user_id=test_user.id
            )
            db.session.add(skill)
            db.session.commit()

            assert skill.name == "Python Programming"
            assert skill.type == "offer"
            assert skill.user_id == test_user.id


class TestSwapRequestModel:
    """Test SwapRequest model."""

    def test_swap_request_creation(self, test_user, test_user2):
        """Test swap request is created correctly."""
        with app.app_context():
            swap = SwapRequest(
                sender_id=test_user.id,
                receiver_id=test_user2.id,
                status="pending",
            )
            db.session.add(swap)
            db.session.commit()

            assert swap.sender_id == test_user.id
            assert swap.receiver_id == test_user2.id
            assert swap.status == "pending"


class TestReviewModel:
    """Test Review model."""

    def test_review_creation(self, test_user, test_user2):
        """Test review is created correctly."""
        with app.app_context():
            review = Review(
                reviewer_id=test_user.id,
                reviewed_user_id=test_user2.id,
                rating=5,
                comment="Great tutor!",
            )
            db.session.add(review)
            db.session.commit()

            assert review.rating == 5
            assert review.comment == "Great tutor!"


class TestMatchingAlgorithm:
    """Test skill matching algorithm."""

    def test_match_score_calculation(self, test_user, test_user2):
        """Test match score calculation."""
        from utils import calculate_match_score

        with app.app_context():
            # Add skills to test_user (wants Python)
            skill1 = Skill(name="python", type="want", user_id=test_user.id)
            db.session.add(skill1)

            # Add skills to test_user2 (offers Python)
            skill2 = Skill(name="python", type="offer", user_id=test_user2.id)
            db.session.add(skill2)
            db.session.commit()

            # Formally refresh objects and calculate match score
            merged_user1 = db.session.merge(test_user)
            merged_user2 = db.session.merge(test_user2)
            score = calculate_match_score(merged_user1, merged_user2)
            assert (
                score > 0
            )  # Should have positive score due to matching skills

    def test_find_matches(self, test_user, test_user2):
        """Test find matches function."""
        from utils import find_matches

        with app.app_context():
            # Add skills
            skill1 = Skill(
                name="javascript", type="want", user_id=test_user.id
            )
            skill2 = Skill(
                name="javascript", type="offer", user_id=test_user2.id
            )
            db.session.add_all([skill1, skill2])
            db.session.commit()

            merged_user1 = db.session.merge(test_user)
            matches = find_matches(merged_user1)
            assert len(matches) > 0
            assert matches[0][0].id == test_user2.id


class TestBadgeSystem:
    """Test badge system."""

    def test_badge_creation(self, test_client):
        """Test badge creation."""
        with app.app_context():
            # Test badge already exists from default initialization
            badge = Badge.query.filter_by(name="First Swap").first()
            assert badge is not None
            assert badge.name == "First Swap"

    def test_user_badge_creation(self, test_client, test_user):
        """Test user badge assignment."""
        with app.app_context():
            # Get default badge
            badge = Badge.query.filter_by(name="First Swap").first()

            user_badge = UserBadge(user_id=test_user.id, badge_id=badge.id)
            db.session.add(user_badge)
            db.session.commit()

            assert user_badge.user_id == test_user.id
            assert user_badge.badge_id == badge.id


class TestNotificationSystem:
    """Test notification system."""

    def test_notification_creation(self, test_user):
        """Test notification creation."""
        with app.app_context():
            notification = Notification(
                user_id=test_user.id,
                message="You have a new swap request!",
                is_read=False,
            )
            db.session.add(notification)
            db.session.commit()

            assert notification.message == "You have a new swap request!"
            assert notification.is_read is False


class TestDashboardAndSkillManagement:
    """Test dashboard loading and skill removal."""

    def test_dashboard_authenticated(self, test_client, test_user):
        """Test dashboard renders for authenticated user."""
        test_client.post(
            "/login",
            data={"email": "test@example.com", "password": "testpassword123"},
        )
        response = test_client.get("/dashboard")
        assert response.status_code == 200
        assert b"Cyber Command" in response.data or b"Two-Domain Skill Studio" in response.data

    def test_delete_skill(self, test_client, test_user):
        """Test user can delete a skill they created."""
        test_client.post(
            "/login",
            data={"email": "test@example.com", "password": "testpassword123"},
        )
        with app.app_context():
            skill = Skill(name="Rust", category="Tech", type="offer", proficiency_level="Intermediate", user_id=test_user.id)
            db.session.add(skill)
            db.session.commit()
            skill_id = skill.id

        response = test_client.post(f"/delete_skill/{skill_id}", follow_redirects=True)
        assert response.status_code == 200
        assert b"Removed skill Rust" in response.data

        with app.app_context():
            deleted = db.session.get(Skill, skill_id)
            assert deleted is None


class TestRoadmapInnovations:
    """Test the 5 high-impact roadmap improvements."""

    def test_pwa_assets(self, test_client):
        """Test PWA manifest and service worker are accessible both at root and /static/."""
        for path in ["/manifest.json", "/static/manifest.json"]:
            res = test_client.get(path)
            assert res.status_code == 200
            assert b"SkillSwap Pro" in res.data

        for path in ["/sw.js", "/static/sw.js"]:
            res = test_client.get(path)
            assert res.status_code == 200
            assert b"skillswap" in res.data

    def test_calendar_ics_export(self, test_client, test_user, test_user2):
        """Test RFC 5545 .ics calendar export."""
        test_client.post(
            "/login",
            data={"email": "test@example.com", "password": "testpassword123"},
        )
        with app.app_context():
            swap = SwapRequest(
                sender_id=test_user.id,
                receiver_id=test_user2.id,
                status="accepted",
                proposed_time=datetime.utcnow() + timedelta(days=1),
            )
            db.session.add(swap)
            db.session.commit()
            swap_id = swap.id

        response = test_client.get(f"/calendar/{swap_id}.ics")
        assert response.status_code == 200
        assert response.mimetype == "text/calendar"
        assert b"BEGIN:VCALENDAR" in response.data
        assert b"SUMMARY:SkillSwap Session" in response.data
        assert b"END:VCALENDAR" in response.data

    def test_workspace_access_and_notes(self, test_client, test_user, test_user2):
        """Test workspace authorization and session notes autosave."""
        test_client.post(
            "/login",
            data={"email": "test@example.com", "password": "testpassword123"},
        )
        with app.app_context():
            swap = SwapRequest(
                sender_id=test_user.id,
                receiver_id=test_user2.id,
                status="accepted",
            )
            db.session.add(swap)
            db.session.commit()
            swap_id = swap.id

        # Access workspace as participant
        response = test_client.get(f"/workspace/{swap_id}")
        assert response.status_code == 200
        assert b"Code Sandbox" in response.data
        assert b"Markdown Scratchpad" in response.data

        # Save collaborative notes
        notes_payload = {"notes": "# Architecture Review\n- Modular components\n- Realtime websockets"}
        save_res = test_client.post(f"/workspace/{swap_id}/save_notes", json=notes_payload)
        assert save_res.status_code == 200
        assert save_res.get_json()["status"] == "success"

        with app.app_context():
            saved_swap = db.session.get(SwapRequest, swap_id)
            assert "Modular components" in saved_swap.session_notes

    def test_complete_swap_settles_timebank_credits(self, test_client, test_user, test_user2):
        """Test completing swap settles +1 time-bank skill credit to both users."""
        test_client.post(
            "/login",
            data={"email": "test@example.com", "password": "testpassword123"},
        )
        with app.app_context():
            u1 = db.session.get(User, test_user.id)
            u2 = db.session.get(User, test_user2.id)
            u1.credits = 3
            u2.credits = 3
            swap = SwapRequest(
                sender_id=u1.id,
                receiver_id=u2.id,
                status="accepted",
                credits_settled=False,
            )
            db.session.add(swap)
            db.session.commit()
            swap_id = swap.id

        response = test_client.get(f"/complete/{swap_id}", follow_redirects=True)
        assert response.status_code == 200

        with app.app_context():
            updated_swap = db.session.get(SwapRequest, swap_id)
            assert updated_swap.status == "completed"
            assert updated_swap.credits_settled is True
            u1 = db.session.get(User, test_user.id)
            u2 = db.session.get(User, test_user2.id)
            assert u1.credits == 4
            assert u2.credits == 4

    def test_peer_verified_skill_endorsement(self, test_client, test_user, test_user2):
        """Test peer-verified skill endorsement increments endorsements count and awards bonus XP."""
        with app.app_context():
            skill = Skill(
                name="Kubernetes",
                category="Tech",
                type="offer",
                proficiency_level="Advanced",
                user_id=test_user2.id,
                endorsements_count=0,
            )
            db.session.add(skill)
            db.session.commit()
            skill_id = skill.id

        test_client.post(
            "/login",
            data={"email": "test@example.com", "password": "testpassword123"},
        )
        review_data = {
            "rating": 5,
            "comment": "Outstanding mentor in Kubernetes and container orchestration!",
            "endorsed_skill_id": skill_id,
        }
        res = test_client.post(f"/submit_review/{test_user2.id}", data=review_data, follow_redirects=True)
        assert res.status_code == 200

        with app.app_context():
            endorsed_skill = db.session.get(Skill, skill_id)
            assert endorsed_skill.endorsements_count == 1
            endorsements = SkillEndorsement.query.filter_by(skill_id=skill_id).all()
            assert len(endorsements) == 1
            assert endorsements[0].endorser_id == test_user.id


class TestAdvancedFeatures:
    """Comprehensive tests for all 6 flagship advanced SkillSwap features."""

    def test_swap_ring_discovery_and_completion(self, test_client, test_user, test_user2):
        """Test 3-way directed graph Swap Ring discovery, propose, accept, and completion settlement."""
        from utils import find_swap_rings

        with app.app_context():
            u3 = User(
                username="charlie3way",
                email="charlie@example.com",
                password=generate_password_hash("testpassword123"),
                credits=3,
            )
            db.session.add(u3)
            db.session.flush()
            u3_id = u3.id

            # A offers Python, wants Design
            # B offers Design, wants Music
            # C offers Music, wants Python
            db.session.add_all([
                Skill(name="Python", category="Programming", type="offer", proficiency_level="Expert", user_id=test_user.id),
                Skill(name="Design", category="Design", type="want", proficiency_level="Beginner", user_id=test_user.id),
                Skill(name="Design", category="Design", type="offer", proficiency_level="Expert", user_id=test_user2.id),
                Skill(name="Music", category="Music", type="want", proficiency_level="Beginner", user_id=test_user2.id),
                Skill(name="Music", category="Music", type="offer", proficiency_level="Expert", user_id=u3_id),
                Skill(name="Python", category="Programming", type="want", proficiency_level="Beginner", user_id=u3_id),
            ])
            db.session.commit()

            u1 = db.session.get(User, test_user.id)
            rings = find_swap_rings(u1)
            assert len(rings) >= 1

        # A proposes ring
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})
        res = test_client.post(
            "/rings/propose",
            data={
                "b_id": test_user2.id,
                "c_id": u3_id,
                "skill_ab": "Design",
                "skill_bc": "Music",
                "skill_ca": "Python",
                "synergy_score": 92,
            },
            follow_redirects=True,
        )
        assert res.status_code == 200

        with app.app_context():
            ring = SwapRing.query.first()
            assert ring is not None
            ring_id = ring.id
            assert ring.status == "proposed"

        # B accepts
        test_client.get("/logout")
        test_client.post("/login", data={"email": "test2@example.com", "password": "testpassword123"})
        test_client.post(f"/rings/{ring_id}/respond", data={"action": "accept"}, follow_redirects=True)

        # C accepts -> becomes active
        test_client.get("/logout")
        test_client.post("/login", data={"email": "charlie@example.com", "password": "testpassword123"})
        test_client.post(f"/rings/{ring_id}/respond", data={"action": "accept"}, follow_redirects=True)

        with app.app_context():
            ring = db.session.get(SwapRing, ring_id)
            assert ring.status == "active"

        # All 3 members confirm complete -> settles +2 credits each
        test_client.post(f"/rings/{ring_id}/complete", follow_redirects=True)
        test_client.get("/logout")
        test_client.post("/login", data={"email": "test2@example.com", "password": "testpassword123"})
        test_client.post(f"/rings/{ring_id}/complete", follow_redirects=True)
        test_client.get("/logout")
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})
        test_client.post(f"/rings/{ring_id}/complete", follow_redirects=True)

        with app.app_context():
            ring = db.session.get(SwapRing, ring_id)
            assert ring.status == "completed"
            assert db.session.get(User, test_user.id).credits == 5
            assert db.session.get(User, test_user2.id).credits == 5
            assert db.session.get(User, u3_id).credits == 5

    def test_bounty_escrow_claim_complete_and_cancel(self, test_client, test_user, test_user2):
        """Test Time-Bank escrow deduction, claim/payout, and cancellation refund."""
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})

        # Create bounty worth 2 credits -> creator balance 3 -> 1
        res = test_client.post(
            "/bounties/create",
            data={
                "title": "Debug Flask SQLAlchemy Query",
                "description": "Need help fixing N+1 query latency.",
                "category": "Programming",
                "reward_credits": 2,
            },
            follow_redirects=True,
        )
        assert res.status_code == 200

        with app.app_context():
            u1 = db.session.get(User, test_user.id)
            assert u1.credits == 1
            bounty = SkillBounty.query.filter_by(title="Debug Flask SQLAlchemy Query").first()
            assert bounty is not None
            b1_id = bounty.id

        # Create & cancel another 1-credit bounty -> refund 1 credit
        test_client.post(
            "/bounties/create",
            data={
                "title": "Cancelable Task",
                "description": "Will cancel this right away.",
                "category": "Design",
                "reward_credits": 1,
            },
            follow_redirects=True,
        )
        with app.app_context():
            b2 = SkillBounty.query.filter_by(title="Cancelable Task").first()
            b2_id = b2.id
            assert db.session.get(User, test_user.id).credits == 0

        test_client.post(f"/bounties/{b2_id}/cancel", follow_redirects=True)
        with app.app_context():
            assert db.session.get(User, test_user.id).credits == 1
            assert db.session.get(SkillBounty, b2_id).status == "cancelled"

        # User2 claims b1 and User1 completes payout -> User2 gets +2 credits
        test_client.get("/logout")
        test_client.post("/login", data={"email": "test2@example.com", "password": "testpassword123"})
        test_client.post(f"/bounties/{b1_id}/claim", follow_redirects=True)

        test_client.get("/logout")
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})
        test_client.post(f"/bounties/{b1_id}/complete", follow_redirects=True)

        with app.app_context():
            b1 = db.session.get(SkillBounty, b1_id)
            assert b1.status == "completed"
            u2 = db.session.get(User, test_user2.id)
            assert u2.credits == 5
            tx = CreditTransaction.query.filter_by(user_id=u2.id, tx_type="bounty_payout").first()
            assert tx is not None and tx.amount == 2

    def test_skill_verification_quiz_pass_and_fail(self, test_client, test_user):
        """Test timed assessment pass awards Verified badge + XP."""
        from utils import get_assessment_questions

        with app.app_context():
            skill = Skill(
                name="Flask APIs",
                category="Programming",
                type="offer",
                proficiency_level="Expert",
                user_id=test_user.id,
            )
            db.session.add(skill)
            db.session.commit()
            skill_id = skill.id

        questions = get_assessment_questions("Programming")
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})

        get_res = test_client.get(f"/verify_skill/{skill_id}")
        assert get_res.status_code == 200

        # Submit wrong answers -> fails
        wrong_payload = {f"q_{i}": (q["answer"] + 1) % 4 for i, q in enumerate(questions)}
        test_client.post(f"/verify_skill/{skill_id}", data=wrong_payload, follow_redirects=True)
        with app.app_context():
            assert db.session.get(Skill, skill_id).is_verified is False

        # Submit correct answers -> passes
        right_payload = {f"q_{i}": q["answer"] for i, q in enumerate(questions)}
        test_client.post(f"/verify_skill/{skill_id}", data=right_payload, follow_redirects=True)
        with app.app_context():
            sk = db.session.get(Skill, skill_id)
            assert sk.is_verified is True
            assert sk.verified_score == 100
            assert SkillAssessment.query.filter_by(skill_id=skill_id, passed=True).count() == 1

    def test_group_workshop_lifecycle(self, test_client, test_user, test_user2):
        """Test hosting, enrolling with credit escrow, launching room, and pooled payout."""
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})
        sched = (datetime.utcnow() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        res = test_client.post(
            "/workshops/create",
            data={
                "title": "System Design Sprint",
                "description": "Live architecture whiteboard session.",
                "category": "Programming",
                "scheduled_at": sched,
                "max_seats": 5,
                "credit_cost": 2,
            },
            follow_redirects=True,
        )
        assert res.status_code == 200

        with app.app_context():
            ws = Workshop.query.filter_by(title="System Design Sprint").first()
            assert ws is not None
            ws_id = ws.id

        # User2 enrolls (-2 credits) and enters workshop room
        test_client.get("/logout")
        test_client.post("/login", data={"email": "test2@example.com", "password": "testpassword123"})
        test_client.post(f"/workshops/{ws_id}/enroll", follow_redirects=True)
        room_res = test_client.get(f"/workshops/{ws_id}/room")
        assert room_res.status_code == 200

        with app.app_context():
            assert db.session.get(User, test_user2.id).credits == 1

        # Host completes workshop -> collects 2 pooled credits
        test_client.get("/logout")
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})
        test_client.post(f"/workshops/{ws_id}/complete", follow_redirects=True)

        with app.app_context():
            assert db.session.get(Workshop, ws_id).status == "completed"
            assert db.session.get(User, test_user.id).credits == 5

    def test_multi_axis_rubric_and_certificate(self, test_client, test_user, test_user2):
        """Test 4-axis rubric submission and public verifiable SHA-256 certificate route."""
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})
        test_client.post(
            f"/submit_review/{test_user2.id}",
            data={
                "rating": 5,
                "clarity_rating": 5,
                "practicality_rating": 4,
                "communication_rating": 5,
                "punctuality_rating": 5,
                "comment": "Crystal clear teaching!",
            },
            follow_redirects=True,
        )

        cert_res = test_client.get("/certificate/testuser2")
        assert cert_res.status_code == 200
        assert b"Official SkillSwap Transcript" in cert_res.data
        assert b"Credential ID:" in cert_res.data

        # Verify profile renders cleanly both with reviews (testuser2) and without reviews (testuser)
        prof_with = test_client.get("/profile/testuser2")
        assert prof_with.status_code == 200
        assert b"Clarity" in prof_with.data
        prof_empty = test_client.get("/profile/testuser")
        assert prof_empty.status_code == 200

    def test_discover_filters_and_workspace_studio_endpoints(self, test_client, test_user, test_user2):
        """Test Discover query/proficiency/grid filters and Workspace code/whiteboard/syllabus/dual signoff."""
        with app.app_context():
            db.session.add(Skill(name="Python", category="Programming", type="want", proficiency_level="Beginner", user_id=test_user.id))
            db.session.add(Skill(name="Python", category="Programming", type="offer", proficiency_level="Expert", user_id=test_user2.id))
            swap = SwapRequest(sender_id=test_user.id, receiver_id=test_user2.id, status="accepted")
            db.session.add(swap)
            db.session.commit()
            swap_id = swap.id

        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})

        disc_res = test_client.get("/discover?q=Python&proficiency=Expert&view=grid")
        assert disc_res.status_code == 200
        assert b"testuser2" in disc_res.data

        # Save code snapshot
        code_res = test_client.post(
            f"/workspace/{swap_id}/save_code",
            json={"code": "print('hello swap')", "language": "python"},
        )
        assert code_res.status_code == 200

        # Save whiteboard strokes
        wb_res = test_client.post(
            f"/workspace/{swap_id}/save_whiteboard",
            json={"strokes": [{"color": "#FF4F00", "width": 3, "points": [{"x": 0.1, "y": 0.1}, {"x": 0.4, "y": 0.4}]}]},
        )
        assert wb_res.status_code == 200

        # Toggle milestone + add custom milestone
        m_res = test_client.post(
            f"/workspace/{swap_id}/toggle_milestone",
            json={"title": "Deploy Flask App"},
        )
        assert m_res.status_code == 200
        assert any(m["title"] == "Deploy Flask App" for m in m_res.get_json()["milestones"])

        # Dual-confirmation signoff
        test_client.post(f"/workspace/{swap_id}/confirm_signoff", follow_redirects=True)
        with app.app_context():
            sw = db.session.get(SwapRequest, swap_id)
            assert sw.sender_confirmed is True
            assert sw.status == "accepted"

        test_client.get("/logout")
        test_client.post("/login", data={"email": "test2@example.com", "password": "testpassword123"})
        test_client.post(f"/workspace/{swap_id}/confirm_signoff", follow_redirects=True)

        with app.app_context():
            sw = db.session.get(SwapRequest, swap_id)
            assert sw.receiver_confirmed is True
            assert sw.status == "completed"
            assert sw.credits_settled is True

    def test_google_signup_and_oauth_flow(self, test_client, monkeypatch):
        """Test Sign up with Google button, unconfigured fallback, and OAuth 2.0 callback signup."""
        reg_res = test_client.get("/register")
        assert reg_res.status_code == 200
        assert b"Sign up with Google" in reg_res.data

        login_res = test_client.get("/login")
        assert login_res.status_code == 200
        assert b"Continue with Google" in login_res.data

        # Unconfigured OAuth redirects cleanly back to register with warning
        app.config["GOOGLE_CLIENT_ID"] = ""
        app.config["GOOGLE_CLIENT_SECRET"] = ""
        unconf_res = test_client.get("/auth/google?source=register")
        assert unconf_res.status_code == 302
        assert "/register" in unconf_res.headers["Location"]

        # Configured OAuth redirects to accounts.google.com and creates user on callback
        app.config["GOOGLE_CLIENT_ID"] = "mock-client-id"
        app.config["GOOGLE_CLIENT_SECRET"] = "mock-client-secret"

        auth_res = test_client.get("/auth/google?source=register")
        assert auth_res.status_code == 302
        assert "accounts.google.com/o/oauth2/v2/auth" in auth_res.headers["Location"]

        with test_client.session_transaction() as sess:
            state = sess["google_oauth_state"]

        class MockResp:
            def __init__(self, payload):
                self._payload = payload

            def raise_for_status(self):
                pass

            def json(self):
                return self._payload

        monkeypatch.setattr(
            "routes.auth.http_requests.post",
            lambda *args, **kwargs: MockResp({"access_token": "mock-token"}),
        )
        monkeypatch.setattr(
            "routes.auth.http_requests.get",
            lambda *args, **kwargs: MockResp({
                "email": "alice.google@example.com",
                "email_verified": True,
                "name": "Alice Google",
                "picture": "https://lh3.googleusercontent.com/alice-avatar.jpg",
            }),
        )

        cb_res = test_client.get(f"/auth/google/callback?code=abc123&state={state}")
        assert cb_res.status_code == 200
        assert b"playAppleAnimation" in cb_res.data
        assert b"/dashboard" in cb_res.data

        with app.app_context():
            u = User.query.filter_by(email="alice.google@example.com").first()
            assert u is not None
            assert u.username.isalpha()
            assert u.profile_pic == "https://lh3.googleusercontent.com/alice-avatar.jpg"
            uname = u.username

        # Dashboard and Profile both render the Google picture, and Explore is hidden
        dash_res = test_client.get("/dashboard")
        assert dash_res.status_code == 200
        assert b"https://lh3.googleusercontent.com/alice-avatar.jpg" in dash_res.data
        assert b">Explore<" not in dash_res.data

        prof_res = test_client.get(f"/profile/{uname}")
        assert prof_res.status_code == 200
        assert b"https://lh3.googleusercontent.com/alice-avatar.jpg" in prof_res.data

        landing_logged_in = test_client.get("/")
        assert landing_logged_in.status_code == 302
        assert "/dashboard" in landing_logged_in.headers["Location"]

    def test_healthcheck_security_headers_and_proxy(self, test_client):
        """Test production /health endpoint, security headers, and ProxyFix headers."""
        res = test_client.get("/health", headers={"X-Forwarded-Proto": "https"})
        assert res.status_code == 200
        payload = res.get_json()
        assert payload["status"] == "ok"
        assert payload["database"] == "ok"
        assert payload["cache"] == "SimpleCache"
        assert "worker_pid" in payload
        assert "instance" in payload
        assert res.headers.get("X-Content-Type-Options") == "nosniff"
        assert res.headers.get("X-Frame-Options") == "SAMEORIGIN"
        assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

        # Static asset caching headers
        css_res = test_client.get("/static/css/style.css")
        assert css_res.status_code == 200
        assert "max-age=86400" in css_res.headers.get("Cache-Control", "")

        sw_res = test_client.get("/sw.js")
        assert sw_res.status_code == 200
        assert sw_res.headers.get("Cache-Control") == "no-cache"

    def test_match_and_rubric_cache_invalidation(self, test_client, test_user, test_user2):
        """Test shared caching for match discovery & rubric breakdown with write invalidation."""
        from utils import find_matches, invalidate_match_cache, compute_review_rubric

        with app.app_context():
            u1 = db.session.get(User, test_user.id)
            assert find_matches(u1) == []

            # Add matching skills without clearing cache manually -> stale empty until invalidated
            db.session.add(Skill(name="Rust", category="Programming", type="want", proficiency_level="Beginner", user_id=test_user.id))
            db.session.add(Skill(name="Rust", category="Programming", type="offer", proficiency_level="Expert", user_id=test_user2.id))
            db.session.commit()
            invalidate_match_cache()

            matches = find_matches(db.session.get(User, test_user.id))
            assert len(matches) == 1
            assert matches[0][0].id == test_user2.id

            # Rubric caching returns consistent counts & invalidates cleanly
            r0 = compute_review_rubric(test_user2.id)
            assert r0["count"] == 0

    def test_profile_github_url_normalization_and_stats_render(self, test_client, test_user):
        """Test GitHub full URL normalization and top_languages string rendering on profile."""
        import json

        with app.app_context():
            u = db.session.get(User, test_user.id)
            u.github_username = "https://github.com/luckyyyroyyy/"
            u.github_stats_json = json.dumps({
                "username": "luckyyyroyyy",
                "public_repos": 12,
                "followers": 25,
                "total_stars": 19,
                "top_languages": ["Python", "JavaScript"],
                "top_repos": [
                    {"name": "ExpenseOrbit", "url": "https://github.com/luckyyyroyyy/ExpenseOrbit", "stars": 10, "language": "Python"}
                ],
            })
            db.session.commit()

        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})
        res = test_client.get("/profile/testuser")
        assert res.status_code == 200
        assert b"github.com/luckyyyroyyy" in res.data
        assert b"github.com/https://" not in res.data
        assert b"ExpenseOrbit" in res.data
        assert b"Python" in res.data

    def test_edit_portfolio_project(self, test_client, test_user, test_user2):
        """Test editing an existing portfolio project and blocking unauthorized edits."""
        from models import PortfolioProject

        with app.app_context():
            proj = PortfolioProject(
                user_id=test_user.id,
                title="ExpenseOrbit",
                description="Initial description",
                project_url="https://example.com/old",
            )
            db.session.add(proj)
            db.session.commit()
            proj_id = proj.id

        # Non-owner cannot edit
        test_client.post("/login", data={"email": "test2@example.com", "password": "testpassword123"})
        unauth = test_client.post(
            f"/edit_portfolio_project/{proj_id}",
            data={"title": "Hacked", "description": "Nope"},
            follow_redirects=True,
        )
        assert unauth.status_code == 200
        with app.app_context():
            assert db.session.get(PortfolioProject, proj_id).title == "ExpenseOrbit"

        # Owner can update title, description, and auto-prefixed URL
        test_client.get("/logout")
        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})
        edit_res = test_client.get("/edit_profile")
        assert edit_res.status_code == 200
        assert b"edit_portfolio_project" in edit_res.data

        ok_res = test_client.post(
            f"/edit_portfolio_project/{proj_id}",
            data={
                "title": "ExpenseOrbit Pro",
                "description": "Personal finance tracker built with Flask",
                "project_url": "expenseorbit.example.com",
            },
            follow_redirects=True,
        )
        assert ok_res.status_code == 200
        with app.app_context():
            updated = db.session.get(PortfolioProject, proj_id)
            assert updated.title == "ExpenseOrbit Pro"
            assert updated.description == "Personal finance tracker built with Flask"
            assert updated.project_url == "https://expenseorbit.example.com"

    def test_peer_avatars_visible_on_dashboard_and_discover(self, test_client, test_user, test_user2):
        """Test other users' real profile pictures render across Dashboard, Discover, and Swaps."""
        with app.app_context():
            u2 = db.session.get(User, test_user2.id)
            u2.profile_pic = "https://lh3.googleusercontent.com/peer-pic.jpg"
            db.session.add(Skill(name="Go", category="Programming", type="want", proficiency_level="Beginner", user_id=test_user.id))
            db.session.add(Skill(name="Go", category="Programming", type="offer", proficiency_level="Expert", user_id=test_user2.id))
            db.session.add(SwapRequest(sender_id=test_user.id, receiver_id=test_user2.id, status="accepted"))
            db.session.commit()

        test_client.post("/login", data={"email": "test@example.com", "password": "testpassword123"})

        for path in ("/dashboard", "/discover", "/discover?view=grid", "/my-swaps"):
            res = test_client.get(path)
            assert res.status_code == 200
            assert b"https://lh3.googleusercontent.com/peer-pic.jpg" in res.data


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

