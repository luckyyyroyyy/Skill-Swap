import difflib
import hashlib
import json
import logging
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import or_

from extensions import db, cache
from models import (  # noqa: F401
    Badge,
    CreditTransaction,
    Notification,
    Review,
    Skill,
    SwapRequest,
    User,
    UserBadge,
)

logger = logging.getLogger(__name__)

# =====================
# XP AND SCORING CONSTANTS
# =====================
XP_ADD_SKILL = 10
XP_COMPLETE_SWAP = 50
XP_REVIEW = 50
XP_VERIFY_SKILL = 30
XP_COMPLETE_RING = 75
XP_COMPLETE_BOUNTY = 40
XP_HOST_WORKSHOP = 60

# Match scoring multipliers
MATCH_SKILL_MULTIPLIER = 25  # Points per mutual skill
MATCH_RATING_MULTIPLIER = 10  # Points per rating point
MATCH_XP_DIVISOR = 50  # XP points divided by this


# =========================
# XP SYSTEM
# =========================
def award_xp(user, points):
    """Award XP points to a user."""
    try:
        user.xp = (user.xp or 0) + points
        db.session.commit()
        logger.info(f"Awarded {points} XP to user {user.username}")
    except Exception as e:
        logger.error(f"Failed to award XP to user {user.id}: {e}")
        db.session.rollback()
        raise


# =========================
# TIME-BANK CREDIT LEDGER
# =========================
def record_credit_tx(user, amount, tx_type, description):
    """Adjust user's Time-Bank credits and append an immutable ledger entry."""
    if not user:
        return None
    user.credits = (user.credits if user.credits is not None else 3) + amount
    tx = CreditTransaction(
        user_id=user.id,
        amount=amount,
        tx_type=tx_type,
        description=description[:255],
    )
    db.session.add(tx)
    return tx


# =========================
# RATING & MULTI-AXIS RUBRIC SYSTEM
# =========================
def update_rating(user):
    """Calculate and update user's average rating."""
    try:
        reviews = Review.query.filter_by(reviewed_user_id=user.id).all()

        if reviews:
            total = sum(r.rating for r in reviews)
            user.rating = round(total / len(reviews), 2)
            user.total_reviews = len(reviews)
            db.session.commit()
            logger.info(f"Updated rating for user {user.username}: {user.rating}")
        else:
            user.rating = 0.0
            user.total_reviews = 0
            db.session.commit()
    except Exception as e:
        logger.error(f"Failed to update rating for user {user.id}: {e}")
        db.session.rollback()
        raise


def _cache_get(key):
    try:
        return cache.get(key)
    except Exception:
        return None


def _cache_set(key, value, timeout=120):
    try:
        cache.set(key, value, timeout=timeout)
    except Exception:
        pass


def _get_match_cache_version():
    ver = _cache_get("match_ver")
    if ver is None:
        ver = 1
        _cache_set("match_ver", ver, timeout=3600)
    return ver


def invalidate_match_cache():
    """Bump match cache version across workers/instances whenever skills change."""
    ver = _get_match_cache_version()
    _cache_set("match_ver", int(ver) + 1, timeout=3600)


def invalidate_rubric_cache(user_id):
    """Invalidate cached 4-axis review rubric for a user."""
    try:
        cache.delete(f"rubric:{user_id}")
    except Exception:
        pass


def compute_review_rubric(user_id):
    """Return cached average scores across the 4 review dimensions."""
    cache_key = f"rubric:{user_id}"
    cached = _cache_get(cache_key)
    if isinstance(cached, dict):
        return cached

    reviews = Review.query.filter_by(reviewed_user_id=user_id).all()
    if not reviews:
        result = {"count": 0, "clarity": 0.0, "practicality": 0.0, "communication": 0.0, "punctuality": 0.0}
    else:
        n = len(reviews)
        result = {
            "count": n,
            "clarity": round(sum((r.clarity_rating or r.rating or 5) for r in reviews) / n, 1),
            "practicality": round(sum((r.practicality_rating or r.rating or 5) for r in reviews) / n, 1),
            "communication": round(sum((r.communication_rating or r.rating or 5) for r in reviews) / n, 1),
            "punctuality": round(sum((r.punctuality_rating or r.rating or 5) for r in reviews) / n, 1),
        }
    _cache_set(cache_key, result, timeout=120)
    return result


# =========================
# MATCHING SYSTEM (2-WAY & 3-WAY RINGS)
# =========================
def _skill_similarity(s1, s2):
    a = s1.strip().lower()
    b = s2.strip().lower()
    if not a or not b:
        return 0.0
    sim = difflib.SequenceMatcher(None, a, b).ratio()
    if a in b or b in a:
        sim = max(sim, 0.85)
    return sim


def calculate_match_score(user_a, user_b):
    """
    Calculate compatibility score between two users.
    """
    try:
        a_wants = [(s.name.lower(), getattr(s, "proficiency_level", "Beginner")) for s in user_a.skills if s.type == "want"]
        a_offers = [(s.name.lower(), getattr(s, "proficiency_level", "Beginner")) for s in user_a.skills if s.type == "offer"]

        b_wants = [(s.name.lower(), getattr(s, "proficiency_level", "Beginner")) for s in user_b.skills if s.type == "want"]
        b_offers = [(s.name.lower(), getattr(s, "proficiency_level", "Beginner")) for s in user_b.skills if s.type == "offer"]

        def calc_mutual_score(wants, offers):
            score = 0
            for w_name, w_prof in wants:
                best_match = 0
                for o_name, o_prof in offers:
                    sim = _skill_similarity(w_name, o_name)
                    if sim > 0.6:
                        prof_bonus = 0
                        if w_prof in ["Beginner", "Intermediate"] and o_prof == "Expert":
                            prof_bonus = 0.25
                        elif w_prof == "Beginner" and o_prof == "Intermediate":
                            prof_bonus = 0.15
                        best_match = max(best_match, sim + prof_bonus)
                score += best_match
            return score

        mutual_1 = calc_mutual_score(a_wants, b_offers)
        mutual_2 = calc_mutual_score(b_wants, a_offers)

        timezone_bonus = 0
        if getattr(user_a, "timezone", None) and getattr(user_b, "timezone", None):
            if user_a.timezone == user_b.timezone and user_a.timezone != "UTC":
                timezone_bonus = 5

        skill_score = (mutual_1 + mutual_2) * 30
        rating_score = (user_b.rating or 0) * 8
        xp_score = (user_b.xp or 0) / MATCH_XP_DIVISOR

        total_score = skill_score + rating_score + xp_score + timezone_bonus
        return min(round(total_score), 100)
    except Exception as e:
        logger.error(f"Error calculating match score: {e}")
        return 0


def find_matches(current_user, limit=None, category=None):
    """Find compatible 2-way users for skill swaps (with shared TTL caching)."""
    try:
        ver = _get_match_cache_version()
        cache_key = f"matches:v{ver}:{current_user.id}:{category or 'all'}:{limit or 'all'}"
        cached_pairs = _cache_get(cache_key)
        if isinstance(cached_pairs, list):
            if not cached_pairs:
                return []
            ids = [uid for uid, _ in cached_pairs]
            user_map = {
                u.id: u for u in User.query.filter(User.id.in_(ids), User.is_active == True).all()  # noqa: E712
            }
            return [(user_map[uid], sc) for uid, sc in cached_pairs if uid in user_map]

        users = User.query.filter(User.id != current_user.id, User.is_active == True).all()  # noqa: E712

        if category:
            filtered_users = []
            for u in users:
                offers = [s for s in u.skills if s.type == "offer"]
                if any(s.category == category for s in offers):
                    filtered_users.append(u)
            users = filtered_users

        matches = []
        for user in users:
            score = calculate_match_score(current_user, user)
            if score > 0:
                matches.append((user, score))

        matches.sort(key=lambda x: x[1], reverse=True)
        if limit:
            matches = matches[:limit]

        _cache_set(cache_key, [(u.id, sc) for u, sc in matches], timeout=60)
        logger.info(f"Found {len(matches)} matches for user {current_user.username}")
        return matches
    except Exception as e:
        logger.error(f"Error finding matches for user {current_user.id}: {e}")
        return []


def find_swap_rings(current_user, limit=6):
    """
    Discover 3-way directed skill-swap cycles: A -> B -> C -> A.
    Edge U -> V exists when U wants a skill that V offers (best matching skill pair).
    Each participant teaches one skill and learns one desired skill around the ring.
    """
    try:
        users = User.query.filter(User.is_active == True).all()  # noqa: E712
        user_map = {u.id: u for u in users}
        offers_by_uid = {u.id: [s for s in u.skills if s.type == "offer"] for u in users}
        wants_by_uid = {u.id: [s for s in u.skills if s.type == "want"] for u in users}

        def best_directed_skill(learner_id, teacher_id):
            best_sim = 0.0
            best_skill = None
            for w in wants_by_uid.get(learner_id, []):
                for o in offers_by_uid.get(teacher_id, []):
                    sim = _skill_similarity(w.name, o.name)
                    if sim >= 0.65 and sim > best_sim:
                        best_sim = sim
                        best_skill = o.name
            return best_skill, best_sim

        # Build adjacency list: learner_id -> [(teacher_id, skill_name, sim)]
        adj = {uid: [] for uid in user_map}
        uids = list(user_map.keys())
        for u_id in uids:
            for v_id in uids:
                if u_id == v_id:
                    continue
                skill_name, sim = best_directed_skill(u_id, v_id)
                if skill_name:
                    adj[u_id].append((v_id, skill_name, sim))

        rings = []
        seen_pairs = set()
        a_id = current_user.id
        if a_id not in adj:
            return []

        for b_id, skill_from_b, sim_ab in adj[a_id]:
            for c_id, skill_from_c, sim_bc in adj.get(b_id, []):
                if c_id in (a_id, b_id):
                    continue
                for back_id, skill_from_a, sim_ca in adj.get(c_id, []):
                    if back_id != a_id:
                        continue
                    pair_key = (b_id, c_id)
                    if pair_key in seen_pairs:
                        continue
                    seen_pairs.add(pair_key)
                    b_user = user_map[b_id]
                    c_user = user_map[c_id]
                    avg_sim = (sim_ab + sim_bc + sim_ca) / 3.0
                    rating_bonus = ((b_user.rating or 4.0) + (c_user.rating or 4.0)) * 2
                    synergy_score = min(100, round(avg_sim * 85 + rating_bonus))
                    rings.append({
                        "title": f"{current_user.username} → {b_user.username} → {c_user.username}",
                        "synergy_score": synergy_score,
                        "nodes": [
                            {
                                "user": current_user,
                                "teaches_skill": skill_from_a,
                                "learns_skill": skill_from_b,
                                "teaches_to": c_user,
                                "learns_from": b_user,
                            },
                            {
                                "user": b_user,
                                "teaches_skill": skill_from_b,
                                "learns_skill": skill_from_c,
                                "teaches_to": current_user,
                                "learns_from": c_user,
                            },
                            {
                                "user": c_user,
                                "teaches_skill": skill_from_c,
                                "learns_skill": skill_from_a,
                                "teaches_to": b_user,
                                "learns_from": current_user,
                            },
                        ],
                    })

        rings.sort(key=lambda r: r["synergy_score"], reverse=True)
        return rings[:limit]
    except Exception as e:
        logger.error(f"Error finding swap rings for user {current_user.id}: {e}")
        return []


# =========================
# STRUCTURED SYLLABUS ENGINE
# =========================
def generate_swap_syllabus(swap):
    """Build or load a structured 4-milestone learning syllabus for a SwapRequest."""
    if swap.syllabus_json:
        try:
            data = json.loads(swap.syllabus_json)
            if isinstance(data, list) and data:
                return data
        except Exception:
            pass

    sender_offers = [s.name for s in swap.sender.skills if s.type == "offer"] if swap.sender else []
    receiver_offers = [s.name for s in swap.receiver.skills if s.type == "offer"] if swap.receiver else []
    skill_a = sender_offers[0] if sender_offers else "Core Foundations"
    skill_b = receiver_offers[0] if receiver_offers else "Applied Practice"

    milestones = [
        {"id": 1, "title": f"Goal Alignment & Baseline Check ({skill_a} ⇄ {skill_b})", "done": False},
        {"id": 2, "title": f"Deep-Dive Walkthrough: {skill_a} Fundamentals", "done": False},
        {"id": 3, "title": f"Hands-On Co-Build Lab: {skill_b} Mini-Project", "done": False},
        {"id": 4, "title": "Peer Code/Work Critique, Dual Signoff & Endorsement", "done": False},
    ]
    swap.syllabus_json = json.dumps(milestones)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
    return milestones


# =========================
# SKILL VERIFICATION ASSESSMENTS
# =========================
ASSESSMENT_BANK = {
    "Programming": [
        {
            "q": "Which data structure provides average O(1) lookup time for key-value pairs?",
            "options": ["Linked List", "Hash Map / Dictionary", "Binary Search Tree", "Stack"],
            "answer": 1,
        },
        {
            "q": "In RESTful APIs, which HTTP status code indicates a resource was successfully created?",
            "options": ["200 OK", "201 Created", "204 No Content", "302 Found"],
            "answer": 1,
        },
        {
            "q": "What is the primary purpose of database indexing?",
            "options": ["Encrypt column values", "Speed up query lookups", "Compress table rows", "Prevent SQL syntax errors"],
            "answer": 1,
        },
    ],
    "Design": [
        {
            "q": "Which visual design principle groups related elements closely together to show relationship?",
            "options": ["Proximity", "Chromatic Aberration", "Kerning", "Rasterization"],
            "answer": 0,
        },
        {
            "q": "What is the minimum WCAG AA contrast ratio recommended for normal body text?",
            "options": ["1.5:1", "2.5:1", "4.5:1", "10:1"],
            "answer": 2,
        },
        {
            "q": "In Figma, what feature allows buttons and cards to automatically resize around text changes?",
            "options": ["Auto Layout", "Boolean Union", "Slice Tool", "Drop Shadow"],
            "answer": 0,
        },
    ],
    "Languages": [
        {
            "q": "Which learning method uses progressively longer intervals between flashcard reviews?",
            "options": ["Cramming", "Spaced Repetition (SRS)", "Rote Transcription", "Passive Subtitling"],
            "answer": 1,
        },
        {
            "q": "In conversational fluency practice, what does 'comprehensible input' mean?",
            "options": ["Memorizing dictionaries", "Understanding messages slightly above current level", "Only studying grammar tables", "Translating word-for-word"],
            "answer": 1,
        },
        {
            "q": "Which technique builds natural pronunciation and rhythm by repeating audio immediately?",
            "options": ["Shadowing", "Skimming", "Proofreading", "Diagramming"],
            "answer": 0,
        },
    ],
    "Business": [
        {
            "q": "Which metric measures the total revenue expected from a single customer over their relationship?",
            "options": ["CAC", "LTV (Lifetime Value)", "Bounce Rate", "EBITDA Margin"],
            "answer": 1,
        },
        {
            "q": "What does MVP stand for in lean product development?",
            "options": ["Maximum Value Proposition", "Minimum Viable Product", "Managed Venture Portfolio", "Market Validation Plan"],
            "answer": 1,
        },
        {
            "q": "In B2B SaaS, what happens when net dollar retention exceeds 100%?",
            "options": ["Churn outpaces growth", "Existing customer expansion beats churn", "Marketing spend is zero", "Gross margin turns negative"],
            "answer": 1,
        },
    ],
    "Music": [
        {
            "q": "Which audio processor reduces the dynamic range by attenuating signals above a threshold?",
            "options": ["Compressor", "Reverb", "Arpeggiator", "Chorus"],
            "answer": 0,
        },
        {
            "q": "How many semitones are in a standard Western octave?",
            "options": ["8", "10", "12", "16"],
            "answer": 2,
        },
        {
            "q": "In a 4/4 time signature, how many quarter-note beats are in one measure?",
            "options": ["2", "3", "4", "6"],
            "answer": 2,
        },
    ],
    "Fitness": [
        {
            "q": "Which training principle involves gradually increasing resistance or volume over time?",
            "options": ["Progressive Overload", "Static Deconditioning", "Spot Reduction", "Isometric Lock"],
            "answer": 0,
        },
        {
            "q": "Which energy system dominates a 10-second maximal sprint?",
            "options": ["Aerobic Lipolysis", "ATP-PC (Phosphagen)", "Slow Glycolysis", "Ketogenesis"],
            "answer": 1,
        },
        {
            "q": "What is the primary role of protein intake after resistance training?",
            "options": ["Muscle protein synthesis & repair", "Immediate hydration only", "Increasing resting heart rate", "Replacing electrolytes exclusively"],
            "answer": 0,
        },
    ],
}

DEFAULT_ASSESSMENT = [
    {
        "q": "What is the fastest way to solidify a practical skill during a peer swap?",
        "options": ["Passive watching only", "Hands-on demonstration & immediate feedback", "Reading theory once", "Skipping practice"],
        "answer": 1,
    },
    {
        "q": "When teaching a beginner, how should complex concepts be introduced?",
        "options": ["All edge cases at once", "Scaffolded from core mental models to examples", "Without any exercises", "Using unexplained jargon"],
        "answer": 1,
    },
    {
        "q": "What makes a 60-minute skill exchange session most effective?",
        "options": ["No agenda", "Clear learning objectives and a concrete takeaway", "Zero interaction", "Skipping Q&A"],
        "answer": 1,
    },
]


def get_assessment_questions(category):
    """Return 3 verification questions tailored to the skill's category."""
    return ASSESSMENT_BANK.get(category, DEFAULT_ASSESSMENT)


# =========================
# LIVE GITHUB REPO ANALYZER
# =========================
def clean_github_username(raw):
    """Extract clean GitHub username from a handle, @mention, or full GitHub URL."""
    val = (raw or "").strip()
    if not val:
        return None
    for prefix in ("https://", "http://"):
        if val.lower().startswith(prefix):
            val = val[len(prefix):]
    if val.lower().startswith("www."):
        val = val[4:]
    if val.lower().startswith("github.com/"):
        val = val[len("github.com/"):]
    val = val.strip("/").split("/")[0].split("?")[0].lstrip("@").strip()
    return val or None


def fetch_github_stats(github_username):
    """Fetch public GitHub profile and top repositories via REST API with 10-min cache."""
    username = clean_github_username(github_username)
    if not username:
        return None

    cache_key = f"gh:{username.lower()}"
    cached = _cache_get(cache_key)
    if isinstance(cached, dict):
        return cached

    headers = {"User-Agent": "SkillSwapPro/4.0", "Accept": "application/vnd.github+json"}
    try:
        req_user = urllib.request.Request(f"https://api.github.com/users/{username}", headers=headers)
        with urllib.request.urlopen(req_user, timeout=4) as resp:
            user_data = json.loads(resp.read().decode("utf-8"))

        req_repos = urllib.request.Request(
            f"https://api.github.com/users/{username}/repos?sort=stars&per_page=6", headers=headers
        )
        with urllib.request.urlopen(req_repos, timeout=4) as resp:
            repos_data = json.loads(resp.read().decode("utf-8"))

        langs = {}
        top_repos = []
        total_stars = 0
        for repo in repos_data[:6]:
            stars = repo.get("stargazers_count", 0)
            total_stars += stars
            lang = repo.get("language")
            if lang:
                langs[lang] = langs.get(lang, 0) + 1
            top_repos.append({
                "name": repo.get("name"),
                "url": repo.get("html_url"),
                "stars": stars,
                "language": lang or "Text",
                "description": (repo.get("description") or "")[:90],
            })

        top_languages = [k for k, _ in sorted(langs.items(), key=lambda item: item[1], reverse=True)[:4]]
        result = {
            "username": user_data.get("login", username),
            "public_repos": user_data.get("public_repos", 0),
            "followers": user_data.get("followers", 0),
            "total_stars": total_stars,
            "top_languages": top_languages,
            "top_repos": top_repos[:4],
            "fetched_at": datetime.now(timezone.utc).strftime("%b %d, %Y %H:%M UTC"),
        }
        _cache_set(cache_key, result, timeout=600)
        return result
    except Exception as e:
        logger.warning(f"GitHub API fetch unavailable for {username}: {e}")
        return None


def build_certificate_digest(user, verified_skills_count, completed_swaps_count):
    """Generate a deterministic verifiable credential ID for a user's transcript."""
    payload = f"skillswap:{user.id}:{user.username}:{user.xp}:{verified_skills_count}:{completed_swaps_count}"
    return "SS-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12].upper()


# =========================
# BADGE SYSTEM
# =========================
def check_and_award_badges(user):
    """Check if user qualifies for any new badges and award them."""
    try:
        completed_swaps = SwapRequest.query.filter(
            SwapRequest.status == "completed",
            or_(
                SwapRequest.sender_id == user.id,
                SwapRequest.receiver_id == user.id,
            ),
        ).count()

        reviews_count = user.total_reviews or 0
        earned_badges = UserBadge.query.filter_by(user_id=user.id).all()
        earned_badge_ids = {b.badge_id for b in earned_badges}
        all_badges = Badge.query.all()

        new_badges = []
        for badge in all_badges:
            if badge.id in earned_badge_ids:
                continue

            should_award = False
            if badge.name == "First Swap" and completed_swaps >= 1:
                should_award = True
            elif badge.name == "Rising Star" and user.xp >= 200:
                should_award = True
            elif badge.name == "Skill Master" and user.xp >= 500:
                should_award = True
            elif badge.name == "Trusted Mentor" and reviews_count >= 5:
                should_award = True

            if should_award:
                new_badge = UserBadge(user_id=user.id, badge_id=badge.id)
                db.session.add(new_badge)
                new_badges.append(badge.name)

        if new_badges:
            db.session.commit()
            logger.info(f"Awarded badges to user {user.username}: {', '.join(new_badges)}")

    except Exception as e:
        logger.error(f"Error awarding badges to user {user.id}: {e}")
        db.session.rollback()
        raise


# =========================
# NOTIFICATION SYSTEM
# =========================
def create_notification(user_id, message):
    """Create a notification for a user and emit real-time Socket.IO event."""
    try:
        from extensions import socketio

        notification = Notification(user_id=user_id, message=message)
        db.session.add(notification)
        db.session.commit()
        logger.info(f"Created notification for user {user_id}")

        socketio.emit("new_notification", {"message": message}, room=f"user_{user_id}")
    except Exception as e:
        logger.error(f"Failed to create notification for user {user_id}: {e}")
        db.session.rollback()


# =========================
# TIMEZONE UTILITIES
# =========================
def convert_availability_to_viewer_tz(slot, owner_tz_str, viewer_tz_str):
    """Converts an availability slot from owner's timezone to viewer's timezone."""
    if owner_tz_str == viewer_tz_str:
        return slot.day_of_week, slot.start_time, slot.end_time

    try:
        owner_tz = ZoneInfo(owner_tz_str if owner_tz_str != "Other" else "UTC")
        viewer_tz = ZoneInfo(viewer_tz_str if viewer_tz_str != "Other" else "UTC")
    except Exception as e:
        logger.error(f"Invalid timezone strings during conversion: {e}")
        return slot.day_of_week, slot.start_time, slot.end_time

    now = datetime.now(owner_tz)
    days_ahead = slot.day_of_week - now.weekday()
    if days_ahead < 0:
        days_ahead += 7

    target_date = now + timedelta(days=days_ahead)
    dt_start = datetime.combine(target_date.date(), slot.start_time, tzinfo=owner_tz)
    dt_end = datetime.combine(target_date.date(), slot.end_time, tzinfo=owner_tz)

    if slot.end_time < slot.start_time:
        dt_end += timedelta(days=1)

    viewer_dt_start = dt_start.astimezone(viewer_tz)
    viewer_dt_end = dt_end.astimezone(viewer_tz)

    return viewer_dt_start.weekday(), viewer_dt_start.time(), viewer_dt_end.time()
