from django.contrib import admin
from django.urls import path, include
from capsules import views
urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("health/", views.health_check, name="health_check"),
    path("accounts/login/", views.login_view, name="login"),
    path("accounts/password_reset/", views.password_reset_view, name="password_reset"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("accounts/signup/", views.signup, name="signup"),
    path("accounts/verify/<uidb64>/<token>/", views.verify_email, name="verify_email"),
    path("accounts/resend-verification/", views.resend_verification, name="resend_verification"),
    path("", include("capsules.urls")),
]

handler404 = "capsules.views.custom_404"
handler500 = "capsules.views.custom_500"
