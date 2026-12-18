# dear, future.

An animated time-capsule web application built with Python, Django, PostgreSQL, server-rendered HTML, CSS and vanilla JavaScript. The project deliberately avoids React and TypeScript.

## Current foundation

- Django authentication: signup, email verification, login, password reset, verification resend and account deletion.
- Personal dashboard, archive, memory universe and profile settings.
- Create capsules with future opening dates and add letters, notes, links, photos or audio.
- Draft and sealed capsule lifecycle with draft editing and reveal experience.
- Server-side ownership and opening-time checks. Sealed memory contents are withheld until the opening time.
- Private local uploads served through an authenticated owner-checked endpoint, with image/audio content validation.
- Responsive editorial UI, CSS motion, floating envelope, mailbox mascot and 3D card hover tilt.
- PostgreSQL support through DATABASE_URL, with SQLite fallback for quick local setup.

## Local setup

1. Create and activate a Python virtual environment.
2. Install dependencies: `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and set a unique DJANGO_SECRET_KEY.
4. Create a PostgreSQL database named `dear_future` and set DATABASE_URL in `.env`. Leave it unset to use SQLite locally.
5. Run `python manage.py migrate`.
6. Create an admin account: `python manage.py createsuperuser`.
7. Start the app: `python manage.py runserver`.
8. Visit `http://127.0.0.1:8000`.

## Checks

```powershell
python manage.py check
python manage.py test
```

## UI direction

The visual system uses Concert One for display headings, Nunito for body text, a warm cream/ink/coral/violet palette, floating CSS illustrations, 3D card tilt and reduced-motion support. The goal is a UI-intensive, scroll-led product experience. GSAP ScrollTrigger and Vanta.js will be introduced as a dedicated motion layer after the full page system is integrated.

## Scheduled notifications

Run `python manage.py send_capsule_notifications` periodically (for example, every 15 minutes through the hosting platform's scheduler). It sends one reminder within 24 hours of opening and one ready notification after opening. The command uses database timestamps to avoid routine duplicate sends. Delivery is at-least-once if a process crashes after sending but before the database commit.

## Production work still required

This is an MVP foundation, not a production-certified service. Configure a real transactional email provider, a shared rate-limit/cache backend, private object storage, database backups, error monitoring, malware scanning, accessibility review and deployment hardening. Configure DEBUG=False, a strong secret, correct hosts, HTTPS, secure cookies and trusted proxy settings. Test scheduled jobs and email delivery in the deployed environment.

The default email backend prints messages to the server console. It does not deliver to real inboxes. Set DJANGO_EMAIL_BACKEND, DEFAULT_FROM_EMAIL and the provider's SMTP environment variables before launch.

Private uploads must never be moved into a public media directory or exposed based only on client-side timers.
