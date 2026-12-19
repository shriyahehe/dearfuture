from django.contrib import admin
from .models import Capsule, Memory, UploadPolicy

class MemoryInline(admin.TabularInline):
    model = Memory
    extra = 0

@admin.register(Capsule)
class CapsuleAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "status", "opens_at")
    inlines = [MemoryInline]

@admin.register(UploadPolicy)
class UploadPolicyAdmin(admin.ModelAdmin):
    list_display = ("uploads_enabled", "updated_at")
    list_display_links = None
    list_editable = ("uploads_enabled",)
    readonly_fields = ("updated_at",)

    def has_add_permission(self, request):
        return not UploadPolicy.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
