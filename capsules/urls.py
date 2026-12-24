from django.urls import path
from . import views
urlpatterns = [
    path("ops/email-smoke/", views.email_smoke_view, name="email_smoke"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("archive/", views.archive, name="archive"),
    path("universe/", views.memory_universe, name="universe"),
    path("settings/", views.settings_view, name="settings"),
    path("account/delete/", views.account_delete, name="account_delete"),
    path("capsules/new/", views.capsule_create, name="capsule_create"),
    path("capsules/<int:pk>/edit/", views.capsule_edit, name="capsule_edit"),
    path("capsules/<int:pk>/", views.capsule_detail, name="capsule_detail"),
    path("capsules/<int:pk>/memory/new/", views.memory_create, name="memory_create"),
    path("capsules/<int:pk>/memory/<int:memory_pk>/delete/", views.memory_delete, name="memory_delete"),
    path("capsules/<int:pk>/delete/", views.capsule_delete, name="capsule_delete"),
    path("capsules/<int:pk>/seal/", views.capsule_seal, name="capsule_seal"),
    path("memories/<int:pk>/file/", views.memory_file, name="memory_file"),
]
