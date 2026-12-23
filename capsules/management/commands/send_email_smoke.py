from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import EmailValidator
from django.utils import timezone


class Command(BaseCommand):
    help = "Send one explicitly addressed email through the configured Brevo backend."

    def add_arguments(self, parser):
        parser.add_argument(
            "--to",
            required=True,
            help="A single email address you control for this delivery check.",
        )

    def handle(self, *args, **options):
        recipient = options["to"].strip()
        try:
            EmailValidator()(recipient)
        except ValidationError:
            raise CommandError("--to must be a valid email address.")

        if "anymail.backends.brevo.EmailBackend" not in settings.EMAIL_BACKEND:
            raise CommandError("The configured email backend is not Brevo.")
        if not settings.ANYMAIL.get("BREVO_API_KEY"):
            raise CommandError("BREVO_API_KEY is not configured.")
        if not settings.DEFAULT_FROM_EMAIL or settings.DEFAULT_FROM_EMAIL.endswith(".local"):
            raise CommandError("DEFAULT_FROM_EMAIL is not configured for production.")

        try:
            sent = send_mail(
                subject="Dear Future email delivery check",
                message=(
                    "This is a one-time delivery check initiated by an operator. "
                    f"Requested at {timezone.now().isoformat()}."
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient],
                fail_silently=False,
            )
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            diagnostic = (
                f"HTTP {status_code}"
                if isinstance(status_code, int) and 100 <= status_code <= 599
                else "no HTTP status available"
            )
            raise CommandError(
                f"Brevo did not accept the test message "
                f"({exc.__class__.__name__}; {diagnostic}). "
                "Check the Brevo API key, account permissions, and IP allowlist."
            ) from None

        if sent != 1:
            raise CommandError("The email backend did not report one accepted message.")

        self.stdout.write(self.style.SUCCESS(
            "Brevo accepted one test message. Check the recipient inbox and Brevo event logs "
            "to confirm delivery; API acceptance alone does not prove inbox delivery."
        ))
