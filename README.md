<p align="center">
  <img src="https://github.com/luckyyyroyyy/Skill-Swap/actions/workflows/ci.yml/badge.svg" />
  <img src="https://img.shields.io/badge/Python-3.11+-1C1C1C?style=for-the-badge&logo=python&logoColor=FFC400" />
  <img src="https://img.shields.io/badge/Flask-3.1.2-FF4F00?style=for-the-badge&logo=flask&logoColor=white" />
  <img src="https://img.shields.io/badge/PostgreSQL%20%2F%20SQLite-1C1C1C?style=for-the-badge&logo=postgresql&logoColor=FFC400" />
  <img src="https://img.shields.io/badge/SocketIO%20%2B%20Redis-FF4F00?style=for-the-badge&logo=socket.io&logoColor=white" />
  <img src="https://img.shields.io/badge/Tests-33%20Passing-FFC400?style=for-the-badge" />
</p>

<h1 align="center">🐦‍🔥 SkillSwap Pro</h1>

<p align="center">
  <strong>A production-ready, mobile-responsive peer skill-exchange platform with 3-way swap rings, Time-Bank escrow bounties, real-time collaborative workspaces, verified skill assessments, and group workshops.</strong>
</p>

<p align="center">
  <a href="https://skill-swap-48ri.onrender.com" target="_blank">🌐 Live Demo</a> •
  <a href="#features-">Features</a> •
  <a href="#tech-stack-">Tech Stack</a> •
  <a href="#setup--installation-">Setup</a> •
  <a href="#project-structure-">Structure</a> •
  <a href="#api-routes-">API</a> •
  <a href="#production-deployment-on-render-">Deploy</a>
</p>

---

## Features ✨

### 🔐 Authentication, Google OAuth & Persistent Sessions
- **Sign up / Continue with Google (OAuth 2.0)** — CSRF-protected `state` validation, automatic unique username generation, automatic Google profile picture sync across Dashboard/Navbar/Profile, and a full-screen calligraphy welcome transition (`oauth_welcome.html`).
- **Email/Password Auth** — Werkzeug password hashing, persistent login sessions (`7-day` permanent sessions + `30-day` secure `remember_me` cookies), and styled HTML password-reset emails via Gmail SMTP.
- **Smart Route Guards** — Authenticated users visiting `/` (`Explore`) automatically redirect to `/dashboard`, and public landing navigation links hide once signed in.
- **Security Hardening** — Global CSRF protection (`Flask-WTF`), `Flask-Limiter` rate limiting, `ProxyFix` reverse-proxy awareness, and strict HTTP security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`).

### 🤝 Core Matching & 3-Way Swap Rings
- **Semantic Skill Matching (`/discover`)** — Matches mutual skill needs across 8 categories with keyword search (`q`), proficiency filters (`Beginner` / `Intermediate` / `Expert`), timezone compatibility bonuses, and **Stack vs. Grid** view toggle.
- **Multi-Way Swap Rings (`/rings`)** — Directed graph cycle finder (`A → B → C → A`) enabling 3 peers to teach and learn in closed loops, propose/accept/decline rings, and settle `+2` Time-Bank Credits + XP upon completion.

### 💻 Real-Time Collaborative Workspace Pro
- **4-Tab Collaborative Studio (`/workspace/<swap_id>`)**:
  - **Code Sandbox**: Persistent code/language snapshots (`/save_code`), Socket.IO real-time sync, and client-side JavaScript console preview runner.
  - **Shared Vector Whiteboard**: HTML5 Canvas synchronized live over Socket.IO (`sync_whiteboard_draw`, `sync_whiteboard_clear`, `sync_cursor_move`) with peer cursor badges and database persistence (`/save_whiteboard`).
  - **Session Syllabus**: Interactive skill-swap milestones with real-time completion toggles and custom milestone creation (`/toggle_milestone`).
  - **Markdown Scratchpad**: Auto-saved live collaborative notes with one-click `.md` export.
- **Live Video & Scheduling**: Embedded Jitsi Meet session room, countdown timer, Google Calendar deep-link, `.ics` calendar export, and **Dual-Confirmation Signoff** (`/confirm_signoff`) credit settlement.

### 🪙 Time-Bank Escrow Bounties & Group Micro-Workshops
- **Skill Bounties Marketplace (`/bounties`)** — Vault & horizontal ticket board where users escrow Time-Bank credits to post urgent learning requests, claim open tickets, refund unclaimed bounties, or release escrowed payouts backed by an immutable `CreditTransaction` audit ledger.
- **Group Micro-Workshops (`/workshops`)** — Cohort auditorium spotlight + tear-off calendar timeline where mentors host 1-to-many Jitsi sessions (`/workshops/<id>/room`), collect seat credit reservations, and settle pooled earnings on completion.

### 🎓 Proof-of-Skill Verification, GitHub Analyzer & Certificates
- **Timed Skill Assessments (`/verify_skill/<skill_id>`)** — Category-specific knowledge quizzes awarding `✓ Tested <score>%` seals across Dashboard, Discover, Profile, and Certificates.
- **Live GitHub Repo Analyzer (`/profile/sync_github`)** — Fetches live public repositories, total stars, followers, and top languages via GitHub REST API.
- **4-Axis Mentor Review Rubric** — Breaks down ratings across **Clarity**, **Practicality**, **Communication**, and **Punctuality**, paired with peer skill endorsements.
- **Public Verifiable Certificate (`/certificate/<username>`)** — Printable skill transcript secured by a deterministic `SHA-256` Credential ID.

### ⚡ Caching, Load Balancing & Mobile-First UI
- **High-Contrast Solid 4-Color Light Design** — Consistent light brutalist theme built strictly on `#FF4F00` (Bold Orange), `#FFC400` (Golden Yellow), `#FFFFFF` (Pure White), and `#1C1C1C` (Deep Black) with responsive mobile bottom navigation and desktop-locked layouts.
- **Load Balancing & Caching Ready** — Supports **Redis** (`REDIS_URL`) for shared `Flask-Caching` (with automatic `SimpleCache` fallback), Redis Socket.IO `message_queue` pub/sub across instances, shared `Flask-Limiter` storage, HTTP `Cache-Control` headers on static assets, and sticky-session [nginx.conf](nginx.conf).
- **24/7 Keep-Alive Monitoring** — `/health` endpoint reporting database, cache backend, pub/sub mode, instance hostname, and worker PID, paired with a 5-minute GitHub Actions ping workflow in [.github/workflows/keep_alive.yml](.github/workflows/keep_alive.yml).

---

## Tech Stack 🛠️

| Layer | Technology |
|-------|------------|
| **Backend** | Python 3.11+, Flask 3.1.2, Flask-Login, Flask-SQLAlchemy, Flask-Migrate |
| **Real-Time** | Flask-SocketIO, python-socketio, simple-websocket (`gthread`) + Jitsi Meet |
| **Database** | SQLite (dev) / PostgreSQL (production via Alembic migrations) |
| **Caching & Scaling** | Flask-Caching (`RedisCache` / `SimpleCache`), Redis Pub/Sub, Nginx (`ip_hash`) |
| **Auth & Email** | Google OAuth 2.0, Werkzeug Hashing, Flask-Mail (Gmail SMTP) |
| **Security** | Flask-WTF (CSRF), Flask-Limiter, ProxyFix, Secure Cookies & Headers |
| **Frontend** | Jinja2 Templates, Tailwind CSS + Custom Solid Light CSS, PWA (`manifest.json`, `sw.js`) |

---

## Setup & Installation 🚀

### Prerequisites
- Python 3.11+
- `pip`
- *(Optional)* Google Cloud OAuth 2.0 credentials for **Sign up with Google**
- *(Optional)* Gmail [App Password](https://myaccount.google.com/apppasswords) for password reset emails
- *(Optional)* Redis URL for multi-instance caching / load balancing

### Local Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/luckyyyroyyy/Skill-Swap.git
   cd Skills-Swap
   ```

2. **Create & activate virtual environment**
   ```bash
   python -m venv venv
   # Windows
   venv\Scripts\activate
   # macOS / Linux
   source venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   ```bash
   cp .env.example .env
   ```
   Fill `.env` with your local values (`SECRET_KEY`, optional `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`, optional `MAIL_*`).

5. **Run database migrations**
   ```bash
   python -m flask db upgrade
   ```

6. **Start the development server**
   ```bash
   python app.py
   ```
   Open **http://127.0.0.1:5000**.

---

## Project Structure 📁

```text
Skills-Swap/
├── .github/workflows/
│   ├── ci.yml                # Automated CI: lint, Jinja/color audit, Alembic & pytest
│   └── keep_alive.yml        # 5-minute /health ping workflow for Render uptime
├── migrations/
│   ├── versions/             # Alembic migration scripts (up to d4e8f1a29b0c)
│   ├── env.py
│   └── alembic.ini
├── routes/
│   ├── __init__.py           # Blueprint exports
│   ├── main.py               # Landing / authenticated redirect guard
│   ├── auth.py               # Email auth, Google OAuth 2.0, password reset
│   ├── user.py               # Dashboard, Discover, Profile, GitHub sync, Skills
│   ├── swap.py               # Swaps, Workspace APIs, Dual Signoff, Rubric Reviews
│   ├── chat.py               # Real-time swap chat & notifications
│   └── advanced.py           # Rings, Bounties, Skill Verification, Workshops, Certificate
├── static/
│   ├── css/                  # Solid 4-color stylesheets & animations
│   ├── js/                   # Frontend Socket.IO, animations, Tailwind bundle
│   ├── img/                  # App icons & PWA assets
│   ├── profile_pics/         # Uploaded user avatars (+ default.png)
│   ├── portfolio_pics/       # Uploaded portfolio thumbnails
│   ├── manifest.json         # PWA manifest
│   └── sw.js                 # Service worker
├── templates/                # 23 Jinja2 HTML templates (100% mobile responsive)
├── app.py                    # App factory, ProxyFix, Redis pub/sub, /health, security headers
├── config.py                 # Development, Production & Testing configs
├── events.py                 # Socket.IO handlers (chat, code, whiteboard, cursor, syllabus)
├── extensions.py             # SQLAlchemy, Migrate, Mail, LoginManager, Limiter, SocketIO, Cache
├── forms.py                  # WTForms validators
├── models.py                 # All 13+ SQLAlchemy models & User helpers
├── nginx.conf                # Sticky-session Nginx load balancer config
├── Procfile                  # Gunicorn + gthread/WebSocket start command
├── render.yaml               # Render Blueprint (Web + PostgreSQL + healthcheck)
├── requirements.txt          # Production Python dependencies
├── requirements-dev.txt      # Dev/lint dependencies
├── runtime.txt               # Python runtime version pin
├── seed.py                   # Default achievement badge seeder
├── test_app.py               # 33 isolated automated pytest tests
└── utils.py                  # Matching engine, ring cycle graph, rubric cache, GitHub & certs
```

---

## API Routes & WebSocket Events 📡

### Authentication & Landing
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/` | Public landing page (redirects to `/dashboard` when signed in) |
| `GET/POST` | `/register`, `/login`, `/logout` | Account registration, login & session logout |
| `GET` | `/auth/google`, `/auth/google/callback` | Google OAuth 2.0 signup/login & avatar sync |
| `GET/POST` | `/reset_password_request`, `/reset_password/<token>` | Email password recovery |

### User, Discovery & Profile
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/dashboard` | KPI telemetry, XP progression, Pro Hub & skill studio |
| `GET` | `/discover` | Search/proficiency-filtered matches (`view=stack` or `grid`) |
| `GET` | `/profile/<username>` | Public profile, GitHub telemetry, badges, rubric & reviews |
| `POST` | `/profile/sync_github` | Sync live GitHub repos/stars via REST API |
| `GET/POST` | `/edit_profile`, `/add_skill`, `/delete_skill/<id>` | Profile, avatar, availability & skill CRUD |

### Swaps & Collaborative Workspace
| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/send_swap/<user_id>` | Send swap request with optional time proposal |
| `GET` | `/my-swaps`, `/accept/<id>`, `/reject/<id>`, `/complete/<id>` | Swap management & Time-Bank credit settlement |
| `GET` | `/workspace/<swap_id>` | Live Jitsi + 4-tab collaborative studio |
| `POST` | `/workspace/<swap_id>/save_code` | Persist code sandbox & language snapshot |
| `POST` | `/workspace/<swap_id>/save_whiteboard` | Persist vector canvas strokes |
| `POST` | `/workspace/<swap_id>/toggle_milestone` | Toggle or add syllabus milestone |
| `POST` | `/workspace/<swap_id>/save_notes` | Persist Markdown scratchpad notes |
| `POST` | `/workspace/<swap_id>/confirm_signoff` | Two-sided swap completion confirmation |
| `GET` | `/workspace/<swap_id>/calendar.ics` | Download iCalendar invite |
| `POST` | `/submit_review/<user_id>` | Submit 4-axis rubric review & skill endorsement |

### Advanced Modules & Operations
| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET/POST` | `/rings`, `/rings/propose`, `/rings/<id>/respond`, `/rings/<id>/complete` | 3-way swap rings |
| `GET/POST` | `/bounties`, `/bounties/create`, `/bounties/<id>/claim`, `/bounties/<id>/complete`, `/bounties/<id>/cancel` | Time-Bank bounty escrow |
| `GET/POST` | `/verify_skill/<skill_id>` | Timed proof-of-skill quiz |
| `GET/POST` | `/workshops`, `/workshops/create`, `/workshops/<id>/enroll`, `/workshops/<id>/room`, `/workshops/<id>/complete` | Group micro-workshops |
| `GET` | `/certificate/<username>` | Public SHA-256 verifiable skill transcript |
| `GET/POST` | `/chat/<swap_id>`, `/notifications` | Real-time messaging & alerts |
| `GET` | `/health` | Load balancer & monitor health/cache/DB probe |

### Socket.IO Events
- **Chat**: `join_room`, `send_message`, `receive_message`, `new_notification`
- **Workspace Studio**: `join_workspace`, `peer_joined_workspace`, `sync_workspace_code`, `remote_code_update`, `sync_workspace_notes`, `remote_notes_update`, `sync_whiteboard_draw`, `remote_whiteboard_draw`, `sync_whiteboard_clear`, `remote_whiteboard_clear`, `sync_cursor_move`, `remote_cursor_move`, `sync_syllabus_update`, `remote_syllabus_update`

---

## Testing 🧪

Tests run strictly against an isolated in-memory database (`sqlite:///:memory:`) and never touch `instance/skillswap.db`:

```bash
python -m pytest test_app.py -q
```

Covers **33 test cases** across authentication, Google OAuth + avatar sync, explore guards, skill matching, 3-way swap rings, bounty escrow ledger, verification quizzes, group workshops, multi-axis rubrics, verifiable certificates, workspace studio endpoints, caching invalidation, and `/health` telemetry.

---

## Production Deployment on Render 🌐

1. Push your repository to GitHub (`origin/main`) — [ci.yml](.github/workflows/ci.yml) runs lint, template/palette audit, Alembic migrations, and all 33 tests automatically.
2. Create a free PostgreSQL database on [Neon](https://neon.tech) (configured in [config.py](config.py) with `pool_pre_ping` & `pool_recycle` for serverless resilience) or use Render Blueprint ([render.yaml](render.yaml)).
3. In [Render](https://render.com), select **New + → Web Service**, connect the repository, and run `flask db upgrade && gunicorn --worker-class gthread -w 1 --threads 20 --bind 0.0.0.0:$PORT app:app` with health check path `/health`.
4. Set environment variables (`FLASK_ENV=production`, `SECRET_KEY`, `DATABASE_URL`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `CORS_ALLOWED_ORIGINS`, optional `MAIL_*`, and optional `REDIS_URL`).
5. Add `https://<your-render-url>/auth/google/callback` to Google Cloud Console's Authorized Redirect URIs.
6. Keep-alive monitoring runs automatically every 5 minutes via [.github/workflows/keep_alive.yml](.github/workflows/keep_alive.yml) (set `APP_HEALTH_URL` in GitHub Repo **Settings → Variables → Actions**, or add a free 5-minute monitor on [cron-job.org](https://cron-job.org) / [UptimeRobot](https://uptimerobot.com)).
7. For custom VPS/multi-instance load balancing, run multiple workers with `REDIS_URL` behind [nginx.conf](nginx.conf).

---

## License 📄

This project is licensed under the MIT License — see [LICENSE](LICENSE).
