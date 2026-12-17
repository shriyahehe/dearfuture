from django.contrib import admin
from .models import Capsule,Memory
class MemoryInline(admin.TabularInline):
    model=Memory; extra=0
@admin.register(Capsule)
class CapsuleAdmin(admin.ModelAdmin):
    list_display=("title","owner","status","opens_at")
    inlines=[MemoryInline]
