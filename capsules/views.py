import logging
import mimetypes
from pathlib import Path
from anymail.exceptions import AnymailError
from django.conf import settings
from django.contrib.auth.views import PasswordResetView
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import logout
from django.contrib.auth.views import LoginView
from django.db import connection, transaction, DatabaseError
from django.db.models import Q, Sum
from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.core.validators import EmailValidator
from django.http import FileResponse, Http404, HttpResponse, HttpResponseForbidden, HttpResponseNotAllowed
from django.views.decorators.http import require_http_methods
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from .forms import SignUpForm, CapsuleForm, MemoryForm, ProfileForm, EmailVerificationAuthenticationForm, SafePasswordResetForm
from .media_cleanup import schedule_media_deletion
from .models import Capsule, Memory, UploadPolicy
from .rate_limits import is_rate_limited

logger = logging.getLogger(__name__)

_login_view = LoginView.as_view(authentication_form=EmailVerificationAuthenticationForm)



@staff_member_required(login_url="/admin/login/")
@require_http_methods(["GET", "POST"])
def email_smoke_view(request):
    if not settings.EMAIL_SMOKE_VIEW_ENABLED:
        raise Http404

    context = {"sent": False, "error": ""}
    if request.method == "POST":
        recipient = request.POST.get("recipient", "").strip()
        try:
            EmailValidator()(recipient)
        except ValidationError:
            context["error"] = "Enter a valid recipient email address."
        else:
            if "anymail.backends.brevo.EmailBackend" not in settings.EMAIL_BACKEND:
                context["error"] = "The configured email backend is not Brevo."
            elif not settings.ANYMAIL.get("BREVO_API_KEY"):
                context["error"] = "Brevo API credentials are not configured."
            elif not settings.DEFAULT_FROM_EMAIL or settings.DEFAULT_FROM_EMAIL.endswith(".local"):
                context["error"] = "The production sender address is not configured."
            elif is_rate_limited(
                "email-smoke-staff",
                request.user.pk,
                limit=2,
                window_seconds=3600,
            ):
                context["error"] = "Email smoke checks are limited to two per hour."
            else:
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
                    logger.warning(
                        "Brevo email smoke check failed: error_type=%s diagnostic=%s",
                        exc.__class__.__name__,
                        diagnostic,
                    )
                    context["error"] = (
                        f"Brevo did not accept the test message "
                        f"({exc.__class__.__name__}; {diagnostic})."
                    )
                else:
                    if sent == 1:
                        context["sent"] = True
                    else:
                        context["error"] = "The email backend did not report one accepted message."

    response = render(request, "capsules/email_smoke.html", context)
    response["Cache-Control"] = "no-store"
    return response


def login_view(request, *args, **kwargs):
    if request.method == "POST":
        remote_ip = request.META.get("REMOTE_ADDR", "")
        username = request.POST.get("username", "")
        ip_limited = is_rate_limited("login-ip", remote_ip, limit=30, window_seconds=900)
        account_limited = is_rate_limited("login-account", username, limit=10, window_seconds=900)
        if ip_limited or account_limited:
            return HttpResponse("Too many login attempts. Try again later.", status=429)
    return _login_view(request, *args, **kwargs)


def password_reset_view(request, *args, **kwargs):
    if request.method == "POST":
        ip_limited = is_rate_limited("password-reset-ip", request.META.get("REMOTE_ADDR", ""), limit=20, window_seconds=3600)
        email_limited = is_rate_limited("password-reset-email", request.POST.get("email", ""), limit=5, window_seconds=3600)
        if ip_limited or email_limited:
            return HttpResponse("Too many password reset requests. Try again later.", status=429)
    return PasswordResetView.as_view(form_class=SafePasswordResetForm)(request, *args, **kwargs)

def home(request):
    return redirect("dashboard") if request.user.is_authenticated else render(request, "home.html")

def signup(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    if request.method == "POST" and is_rate_limited("signup", request.META.get("REMOTE_ADDR", ""), limit=10, window_seconds=3600):
        return HttpResponse("Too many signup attempts. Try again later.", status=429)
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.is_active = False
        user.save()
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        verification_url = settings.PUBLIC_BASE_URL + reverse("verify_email", kwargs={"uidb64": uid, "token": token}) if settings.PUBLIC_BASE_URL else request.build_absolute_uri(
            reverse("verify_email", kwargs={"uidb64": uid, "token": token})
        )
        try:
            send_mail(
                "Verify your dear, future. account",
                render_to_string("registration/email_verification_email.txt", {
                    "user": user,
                    "verification_url": verification_url,
                }),
                settings.DEFAULT_FROM_EMAIL,
                [user.email],
                fail_silently=False,
            )
        except AnymailError:
            logger.exception("Verification email delivery failed for user_id=%s", user.pk)
            return render(
                request,
                "registration/verification_sent.html",
                {"email": user.email, "delivery_failed": True},
            )
        return render(request, "registration/verification_sent.html", {"email": user.email})
    return render(request, "registration/signup.html", {"form": form})

def verification_user(uidb64, token):
    try:
        user_id = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=user_id, is_active=False)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return None
    return user if default_token_generator.check_token(user, token) else None

def verify_email(request, uidb64, token):
    user = verification_user(uidb64, token)
    if user is None:
        return render(request, "registration/verification_invalid.html")
    if request.method == "GET":
        return render(request, "registration/email_verification_confirm.html")
    if request.method != "POST":
        return HttpResponseNotAllowed(["GET", "POST"])
    user.is_active = True
    user.save(update_fields=["is_active"])
    login(request, user)
    messages.success(request, "Your email is verified. Your account is ready.")
    return redirect("dashboard")

def resend_verification(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        ip_limited = is_rate_limited("verification-resend-ip", request.META.get("REMOTE_ADDR", ""), limit=10, window_seconds=3600)
        email_limited = is_rate_limited("verification-resend-email", email, limit=3, window_seconds=3600)
        if ip_limited or email_limited:
            messages.success(request, "If an unverified account uses that address, a new link has been sent.")
            return redirect("resend_verification")
        user = User.objects.filter(email__iexact=email, is_active=False).first()
        if user:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            verification_url = settings.PUBLIC_BASE_URL + reverse("verify_email", kwargs={"uidb64": uid, "token": token}) if settings.PUBLIC_BASE_URL else request.build_absolute_uri(
                reverse("verify_email", kwargs={"uidb64": uid, "token": token})
            )
            try:
                send_mail(
                    "Verify your dear, future. account",
                    render_to_string("registration/email_verification_email.txt", {
                        "user": user, "verification_url": verification_url,
                    }),
                    settings.DEFAULT_FROM_EMAIL, [user.email], fail_silently=False,
                )
            except AnymailError:
                logger.exception("Resend verification email failed for user_id=%s", user.pk)
        messages.success(request, "If an unverified account uses that address, a new link has been sent.")
        return redirect("resend_verification")
    return render(request, "registration/resend_verification.html")

@login_required
def account_delete(request):
    if request.method == "GET":
        return render(request, "capsules/account_delete.html")
    if request.method != "POST":
        return HttpResponseNotAllowed(["GET", "POST"])
    password = request.POST.get("password", "")
    if not request.user.check_password(password):
        messages.error(request, "Password incorrect. Your account was not deleted.")
        return render(request, "capsules/account_delete.html", status=400)
    user_id = request.user.pk
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user_id)
        file_names = list(
            Memory.objects.filter(capsule__owner=user)
            .exclude(file="")
            .values_list("file", flat=True)
        )
        for file_name in file_names:
            schedule_media_deletion(file_name)
        user.delete()
    logout(request)
    return render(request, "registration/account_deleted.html")

def owned(request, pk):
    return get_object_or_404(Capsule, pk=pk, owner=request.user)

@login_required
def dashboard(request):
    capsules = Capsule.objects.filter(owner=request.user).prefetch_related("memories")
    context = {"capsules": capsules, "total_count": capsules.count(), "sealed_count": capsules.filter(status=Capsule.Status.SEALED).count(), "draft_count": capsules.filter(status=Capsule.Status.DRAFT).count(), "ready_count": sum(1 for c in capsules if c.is_open)}
    return render(request, "capsules/dashboard.html", context)

@login_required
def archive(request):
    capsules = Capsule.objects.filter(owner=request.user, status=Capsule.Status.SEALED).prefetch_related("memories")
    return render(request, "capsules/archive.html", {"capsules": capsules})

@login_required
def memory_universe(request):
    memories = (
        Memory.objects.filter(capsule__owner=request.user)
        .filter(
            Q(capsule__status=Capsule.Status.DRAFT)
            | Q(
                capsule__status=Capsule.Status.SEALED,
                capsule__opens_at__lte=timezone.now(),
            )
        )
        .select_related("capsule")
        .order_by("-created_at")
    )
    return render(request, "capsules/universe.html", {"memories": memories})

@login_required
def settings_view(request):
    form = ProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile has been updated.")
        return redirect("settings")
    return render(request, "capsules/settings.html", {"form": form})

@login_required
def capsule_create(request):
    form = CapsuleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.owner = request.user
        obj.save()
        messages.success(request, "Capsule created. Add the things you want your future self to find.")
        return redirect("capsule_detail", pk=obj.pk)
    return render(request, "capsules/capsule_form.html", {"form": form})

@login_required
def capsule_edit(request, pk):
    if request.method == "POST":
        with transaction.atomic():
            capsule = get_object_or_404(
                Capsule.objects.select_for_update(), pk=pk, owner=request.user
            )
            if capsule.status != Capsule.Status.DRAFT:
                messages.error(request, "Sealed capsules cannot be edited.")
                return redirect("capsule_detail", pk=pk)
            form = CapsuleForm(request.POST, instance=capsule)
            if form.is_valid():
                form.save()
                messages.success(request, "Your capsule details have been updated.")
                return redirect("capsule_detail", pk=pk)
    else:
        capsule = owned(request, pk)
        if capsule.status != Capsule.Status.DRAFT:
            messages.error(request, "Sealed capsules cannot be edited.")
            return redirect("capsule_detail", pk=pk)
        form = CapsuleForm(instance=capsule)
    return render(request, "capsules/capsule_form.html", {"form": form, "capsule": capsule})

@login_required
def capsule_detail(request, pk):
    c = owned(request, pk)
    unlocked = c.is_open
    memories = c.memories.all() if c.status == Capsule.Status.DRAFT or unlocked else []
    return render(request, "capsules/detail.html", {"capsule": c, "memories": memories, "unlocked": unlocked, "can_edit": c.status == Capsule.Status.DRAFT})

@login_required
def memory_create(request, pk):
    c = owned(request, pk)
    if c.status != Capsule.Status.DRAFT:
        messages.error(request, "This capsule is sealed and cannot be edited.")
        return redirect("capsule_detail", pk=pk)
    uploads_enabled = UploadPolicy.objects.filter(pk=1, uploads_enabled=True).exists()
    form = MemoryForm(request.POST or None, request.FILES or None)
    if not uploads_enabled:
        form.fields.pop("file", None)
        if request.method == "POST" and request.FILES.get("file"):
            form.add_error(None, "Photo, audio and video uploads are temporarily paused.")
    if request.method == "POST" and form.is_valid():
        memory = form.save(commit=False)
        memory.capsule = c
        upload = form.cleaned_data.get("file") if uploads_enabled else None
        try:
            with transaction.atomic():
                # Serialize memory creation against sealing for this capsule.
                c = Capsule.objects.select_for_update().get(pk=pk, owner=request.user)
                if c.status != Capsule.Status.DRAFT:
                    form.add_error(None, "This capsule was sealed and can no longer be edited.")
                    return render(
                        request,
                        "capsules/memory_form.html",
                        {"form": form, "capsule": c, "uploads_enabled": uploads_enabled},
                        status=409,
                    )
                if upload:
                    # The user row serializes quota checks across this user's capsules.
                    User.objects.select_for_update().get(pk=request.user.pk)
                    used_bytes = Memory.objects.filter(
                        capsule__owner=request.user
                    ).aggregate(total=Sum("file_size"))["total"] or 0
                    if used_bytes + upload.size > settings.MAX_STORAGE_BYTES:
                        form.add_error("file", "Dear Future has reached its 800 MB storage safety limit. Try again after storage is freed.")
                        return render(request, "capsules/memory_form.html", {"form": form, "capsule": c, "uploads_enabled": uploads_enabled})
                    memory.file_size = upload.size
                memory.capsule = c
                memory.save()
        except Exception:
            if memory.file.name:
                try:
                    memory.file.storage.delete(memory.file.name)
                except Exception:
                    logger.exception("Failed to clean up uploaded object after database save failure.")
            logger.exception("Memory save failed for capsule_id=%s", c.pk)
            form.add_error("file" if upload else None, "The memory could not be saved. Please try again.")
            return render(
                request,
                "capsules/memory_form.html",
                {"form": form, "capsule": c, "uploads_enabled": uploads_enabled},
                status=503,
            )
        messages.success(request, "Memory tucked safely inside.")
        return redirect("capsule_detail", pk=pk)
    return render(request, "capsules/memory_form.html", {"form": form, "capsule": c, "uploads_enabled": uploads_enabled})

@login_required
def memory_delete(request, pk, memory_pk):
    if request.method != "POST":
        return HttpResponseForbidden("POST required")
    with transaction.atomic():
        capsule = get_object_or_404(
            Capsule.objects.select_for_update(), pk=pk, owner=request.user
        )
        memory = get_object_or_404(Memory, pk=memory_pk, capsule=capsule)
        if capsule.status != Capsule.Status.DRAFT:
            messages.error(request, "Memories cannot be removed from a sealed capsule.")
        else:
            if memory.file:
                schedule_media_deletion(memory.file.name)
            memory.delete()
            messages.success(request, "Memory removed.")
    return redirect("capsule_detail", pk=pk)


@login_required
def capsule_delete(request, pk):
    if request.method != "POST":
        return HttpResponseForbidden("POST required")
    with transaction.atomic():
        capsule = get_object_or_404(
            Capsule.objects.select_for_update(), pk=pk, owner=request.user
        )
        if capsule.status != Capsule.Status.DRAFT:
            messages.error(request, "Sealed capsules are permanent. They cannot be deleted.")
        else:
            for memory in capsule.memories.exclude(file="").only("file"):
                schedule_media_deletion(memory.file.name)
            capsule.delete()
            messages.success(request, "Draft capsule deleted.")
            return redirect("dashboard")
    return redirect("capsule_detail", pk=pk)

@login_required
def capsule_seal(request, pk):
    if request.method != "POST":
        return redirect("capsule_detail", pk=pk)
    with transaction.atomic():
        capsule = get_object_or_404(
            Capsule.objects.select_for_update(),
            pk=pk,
            owner=request.user,
        )
        if capsule.status != Capsule.Status.DRAFT:
            messages.info(request, "Already sealed.")
        elif not capsule.memories.exists():
            messages.error(request, "Add at least one memory before sealing.")
        elif capsule.opens_at <= timezone.now():
            messages.error(request, "Choose a future opening date.")
        else:
            capsule.status = Capsule.Status.SEALED
            capsule.sealed_at = timezone.now()
            capsule.save(update_fields=["status", "sealed_at"])
            messages.success(request, "Sealed. The contents stay closed until your chosen date.")
    return redirect("capsule_detail", pk=pk)

@login_required
def memory_file(request, pk):
    memory = get_object_or_404(Memory.objects.select_related("capsule"), pk=pk, capsule__owner=request.user)
    if memory.capsule.status != Capsule.Status.DRAFT and not memory.capsule.is_open:
        raise Http404("Still sealed.")
    if not memory.file:
        raise Http404()
    filename = Path(memory.file.name).name
    if not settings.USE_REMOTE_STORAGE:
        path = Path(memory.file.path).resolve()
        root = Path(settings.PRIVATE_UPLOAD_ROOT).resolve()
        if root not in path.parents or not path.is_file():
            raise Http404()
    try:
        file_handle = memory.file.open("rb")
    except FileNotFoundError:
        raise Http404()
    except OSError:
        logger.exception("Storage read failed for memory_id=%s", memory.pk)
        return HttpResponse("Media storage is temporarily unavailable.", status=503)
    except Exception:
        logger.exception("Unexpected storage read failure for memory_id=%s", memory.pk)
        return HttpResponse("Media storage is temporarily unavailable.", status=503)
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    inline_types = {
        "image/jpeg", "image/png", "image/webp",
        "audio/mpeg", "audio/mp4", "audio/wav", "audio/ogg",
        "video/mp4", "video/quicktime", "video/webm",
    }
    response = FileResponse(
        file_handle,
        content_type=content_type,
        as_attachment=content_type not in inline_types,
        filename=filename,
    )
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response

def health_check(request):
    try:
        connection.ensure_connection()
    except DatabaseError:
        return HttpResponse("unavailable", status=503)
    return HttpResponse("ok")


def custom_404(request, exception):
    return render(request, "errors/404.html", status=404)


def custom_500(request):
    return render(request, "errors/500.html", status=500)
