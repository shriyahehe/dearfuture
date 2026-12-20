# dear, future.

**A little note to tomorrow.**

A digital time-capsule web app for creating messages and memories that become available at a future date.

[Live application](https://dearfuture-mki8.onrender.com/) · [Source code](https://github.com/shriyahehe/dearfuture)

## Overview

Dear Future lets people create personal capsules for their future selves. A capsule can hold a letter, note, link, photo, audio recording or video. Users can keep a capsule as a draft, seal it for a future opening date, and return when its countdown ends.

The application is built with Django and server-rendered templates, with a deliberately lightweight frontend using HTML, CSS and vanilla JavaScript. It does not use React or TypeScript.

## Features

- Account registration, email verification, login, password reset and account deletion.
- Personal dashboard, archive, memory universe and profile settings.
- Create capsules with a scheduled opening date.
- Add letters, notes, links, photos, audio and video memories.
- Draft editing and sealed capsule lifecycle.
- Countdown and reveal experience for capsules.
- Server-side ownership and opening-time checks. Sealed contents are not made available early through client-side timers.
- Private media delivery through an authenticated, owner-checked endpoint.
- Upload validation and per-file limits: 5 MB for photos, 5 MB for audio and 25 MB for video.
- An application-level aggregate upload cap of 800 MB per account.
- Scheduled email reminders and capsule-ready notifications.
- Retryable cleanup of uploaded media after account deletion.
- Responsive interface with an editorial visual direction and custom illustrations.

## Architecture

```mermaid
flowchart TD
    U[Browser] --> D[Django application]
    D --> A[Authentication and capsule rules]
    D --> DB[(PostgreSQL)]
    D --> R2[(Private Cloudflare R2)]
    D -. legacy read fallback .-> S[(Private Supabase Storage)]
    G[GitHub Actions] --> N[Capsule notifications]
    G --> C[Pending media cleanup]
    N --> DB
    N --> E[Brevo email API]
    C --> DB
    C --> R2
    C -. legacy objects .-> S
```

### Stack

| Layer | Technology |
|---|---|
| Backend | Python, Django |
| Frontend | Django templates, HTML, CSS, vanilla JavaScript |
| Database | PostgreSQL (SQLite fallback for local development) |
| Private object storage | Cloudflare R2 |
| Legacy media fallback | Supabase Storage |
| Transactional email | Brevo API via django-anymail |
| Static files | WhiteNoise |
| Hosting | Render |
| Scheduled jobs and CI | GitHub Actions |

## Private media storage

Production uploads are written to a private Cloudflare R2 bucket. The application uses server-side S3-compatible credentials; these credentials must never be exposed to browser code or committed to the repository.

Older media objects remain readable through a private Supabase Storage fallback while legacy references exist. The migration command copies database-referenced objects to R2 and verifies their size and SHA-256 digest. Source objects are retained by default.

The 800 MB aggregate cap is an application limit, not a provider billing cap. Storage access remains private and is mediated by Django authorization checks.

## Local development

### Requirements

- Python 3.12
- pip
- PostgreSQL for a PostgreSQL-backed local environment (optional; SQLite is used when `DATABASE_URL` is unset)

### Setup

```bash
git clone https://github.com/shriyahehe/dearfuture.git
cd dearfuture

python -m venv .venv
```

Activate the environment:

```bash
# Windows PowerShell
.venv\\Scripts\\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

Install dependencies and configure the environment:

```bash
pip install -r requirements.txt
cp .env.example .env
```

Set a unique `DJANGO_SECRET_KEY` in `.env`. For PostgreSQL, set `DATABASE_URL`; leave it unset to use the local SQLite database.

Apply migrations and start the development server:

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000.

## Environment configuration

The full variable list is in [`.env.example`](.env.example).

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Django signing key |
| `DJANGO_DEBUG` | Debug mode; set to `False` in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated allowed hostnames |
| `CSRF_TRUSTED_ORIGINS` | Trusted HTTPS origins |
| `DATABASE_URL` | PostgreSQL connection URL; optional locally |
| `DJANGO_EMAIL_BACKEND` | Email backend; Brevo in production |
| `DEFAULT_FROM_EMAIL` | Verified sender address |
| `BREVO_API_KEY` | Brevo API credential |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME` | Private Cloudflare R2 access |
| `SUPABASE_S3_ACCESS_KEY_ID`, `SUPABASE_S3_SECRET_ACCESS_KEY` | Legacy private Supabase media fallback |

Never commit real credentials. Keep storage credentials on the server only.

## Tests and maintenance

Run Django's system checks and test suite:

```bash
python manage.py check
python manage.py test
```

GitHub Actions runs the Django test suite on repository changes. Additional manual workflows support production migrations and the one-time Supabase-to-R2 media migration.

The scheduled capsule-maintenance workflow runs every 15 minutes. It sends due notifications and retries pending media deletions. Its repository secrets must be configured for the workflow to operate:

- `DJANGO_SECRET_KEY`
- `DATABASE_URL`
- `BREVO_API_KEY`
- `DEFAULT_FROM_EMAIL`
- `R2_ACCOUNT_ID`
- `R2_ACCESS_KEY_ID`
- `R2_SECRET_ACCESS_KEY`
- `SUPABASE_S3_ACCESS_KEY_ID`
- `SUPABASE_S3_SECRET_ACCESS_KEY`

The notification command records delivery timestamps to avoid routine duplicate sends. Delivery is at-least-once if a process stops after the email provider accepts a message but before the database transaction commits.

## Deployment

The application is deployed at [dearfuture-mki8.onrender.com](https://dearfuture-mki8.onrender.com/).

The repository includes [`render.yaml`](render.yaml) and [`build.sh`](build.sh) for Render configuration. Production uses Render for the Django service, PostgreSQL for persistent application data, Brevo for transactional email and private Cloudflare R2 for uploaded media.

The Render free web service may sleep after inactivity and can take time to wake. It is suitable for a low-cost demonstration, not an availability-critical service. Production credentials and environment values are configured in the hosting and GitHub settings, not stored in this repository.

## Current scope

Dear Future is a deployed MVP and portfolio project. It has automated Django tests and production workflows for notifications, migrations and media cleanup. It is not presented as a certified high-availability service. Before handling sensitive or high-volume user data, additional work such as independent security review, monitoring, backup/restore drills, abuse controls and accessibility testing would be appropriate.

---

Built as a personal project with Django, Python and a little hope for tomorrow.
