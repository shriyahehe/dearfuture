import os
import warnings
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from django import forms
import logging

from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, UserCreationForm
from django.contrib.auth.models import User
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)
from .models import Capsule, Memory

PHOTO_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
AUDIO_MAX_UPLOAD_BYTES = 5 * 1024 * 1024
VIDEO_MAX_UPLOAD_BYTES = 25 * 1024 * 1024


class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2")

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("An account with this username already exists.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class EmailVerificationAuthenticationForm(AuthenticationForm):
    def clean(self):
        username = self.data.get(self.add_prefix("username"), "").strip()
        if username:
            user = User.objects.filter(username__iexact=username).order_by("pk").first()
            if user:
                data = self.data.copy()
                data[self.add_prefix("username")] = user.get_username()
                self.data = data

        failure = None
        try:
            cleaned_data = super().clean()
        except forms.ValidationError as error:
            failure = error
            cleaned_data = self.cleaned_data
        if failure or self.errors:
            username = self.cleaned_data.get("username")
            password = self.cleaned_data.get("password")
            user = User.objects.filter(username__iexact=username).first() if username else None
            if user and not user.is_active and password and user.check_password(password):
                raise forms.ValidationError(
                    "This account has not been verified yet. Request a new verification link below.",
                    code="inactive",
                )
            if failure:
                raise failure
        return cleaned_data


class SafePasswordResetForm(PasswordResetForm):
    def send_mail(
        self, subject_template_name, email_template_name, context, from_email,
        to_email, html_email_template_name=None,
    ):
        try:
            return super().send_mail(
                subject_template_name, email_template_name, context, from_email,
                to_email, html_email_template_name,
            )
        except Exception as exc:
            from anymail.exceptions import AnymailError
            if not isinstance(exc, AnymailError):
                raise
            user = context.get("user")
            logger.exception(
                "Password reset email delivery failed for user_id=%s",
                getattr(user, "pk", None),
            )


class ProfileForm(forms.ModelForm):
    email = forms.EmailField(disabled=True, help_text="Verified email address.")

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")
        widgets = {"first_name": forms.TextInput(attrs={"placeholder": "First name"}), "last_name": forms.TextInput(attrs={"placeholder": "Last name"}), "email": forms.EmailInput(attrs={"placeholder": "you@example.com"})}


class CapsuleForm(forms.ModelForm):
    timezone_name = forms.CharField(
        required=False,
        initial="Asia/Kolkata",
        widget=forms.HiddenInput(),
    )
    opens_at = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )

    class Meta:
        model = Capsule
        fields = ("title", "recipient", "message", "opens_at", "timezone_name")
        widgets = {"message": forms.Textarea(attrs={"rows": 4, "placeholder": "Why are you saving this moment?"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        local_now = timezone.localtime(timezone.now())
        self.fields["opens_at"].widget.attrs["min"] = local_now.strftime("%Y-%m-%dT%H:%M")
        self.fields["opens_at"].help_text = "Choose a time in your device's local timezone. The opening moment is stored consistently across timezones."

    def clean_opens_at(self):
        raw_value = self.data.get(self.add_prefix("opens_at"))
        timezone_name = self.data.get(self.add_prefix("timezone_name")) or "Asia/Kolkata"
        try:
            local_value = datetime.strptime(raw_value, "%Y-%m-%dT%H:%M")
            zone = ZoneInfo(timezone_name)
        except (TypeError, ValueError, ZoneInfoNotFoundError):
            raise forms.ValidationError("Choose a valid date, time and timezone.")
        value = timezone.make_aware(local_value, zone)
        if value <= timezone.now():
            raise forms.ValidationError("Choose a date and time in the future.")
        return value


class MemoryForm(forms.ModelForm):
    class Meta:
        model = Memory
        fields = ("kind", "title", "body", "url", "file")
        widgets = {"body": forms.Textarea(attrs={"rows": 6, "placeholder": "Write it down. The future you is listening..."}), "url": forms.URLInput(attrs={"placeholder": "https://"})}

    def clean(self):
        data = super().clean()
        uploaded = data.get("file")
        kind = data.get("kind")
        if uploaded:
            limits = {
                "photo": (PHOTO_MAX_UPLOAD_BYTES, "5 MB"),
                "audio": (AUDIO_MAX_UPLOAD_BYTES, "5 MB"),
                "video": (VIDEO_MAX_UPLOAD_BYTES, "25 MB"),
            }
            extensions = {
                "photo": {".jpg", ".jpeg", ".png", ".webp"},
                "audio": {".mp3", ".m4a", ".wav", ".ogg"},
                "video": {".mp4", ".mov", ".webm"},
            }
            if kind not in limits:
                self.add_error("kind", "Choose Photo, Audio or Video for an attachment.")
            else:
                max_bytes, limit_label = limits[kind]
                if uploaded.size > max_bytes:
                    self.add_error("file", f"{kind.title()} files must be {limit_label} or smaller.")
                ext = os.path.splitext(uploaded.name)[1].lower()
                if ext not in extensions[kind]:
                    self.add_error("file", f"Use a supported {kind} file format.")
                elif kind == "photo":
                    try:
                        with warnings.catch_warnings():
                            warnings.simplefilter("error", Image.DecompressionBombWarning)
                            uploaded.seek(0)
                            image = Image.open(uploaded)
                            if image.format not in {"JPEG", "PNG", "WEBP"}:
                                raise UnidentifiedImageError
                            image.verify()
                    except (
                        UnidentifiedImageError,
                        OSError,
                        ValueError,
                        Image.DecompressionBombError,
                        Image.DecompressionBombWarning,
                    ):
                        self.add_error("file", "The uploaded file is not a valid JPG, PNG or WEBP image.")
                    finally:
                        uploaded.seek(0)
                elif kind == "audio":
                    uploaded.seek(0)
                    header = uploaded.read(16)
                    uploaded.seek(0)
                    valid_audio = (
                        header.startswith(b"ID3")
                        or (len(header) >= 2 and header[0] == 0xFF and header[1] & 0xE0 == 0xE0)
                        or header.startswith(b"RIFF") and header[8:12] == b"WAVE"
                        or header.startswith(b"OggS")
                        or len(header) >= 8 and header[4:8] == b"ftyp"
                    )
                    if not valid_audio:
                        self.add_error("file", "The uploaded file does not contain a supported audio format.")
                elif kind == "video":
                    uploaded.seek(0)
                    header = uploaded.read(16)
                    uploaded.seek(0)
                    valid_video = (
                        len(header) >= 8 and header[4:8] == b"ftyp"
                    ) or header.startswith(bytes.fromhex("1A45DFA3"))
                    if not valid_video:
                        self.add_error("file", "The uploaded file does not contain a supported MP4, MOV or WebM video.")
        if kind == "link" and not data.get("url"):
            self.add_error("url", "Add a URL.")
        if kind == "letter" and not data.get("body"):
            self.add_error("body", "Write your letter before saving it.")
        return data
