from django.core.management.base import BaseCommand
from django.utils import timezone

from capsules.models import RateLimitBucket


class Command(BaseCommand):
    help = "Remove expired authentication rate-limit buckets."

    def handle(self, *args, **options):
        deleted, _ = RateLimitBucket.objects.filter(expires_at__lte=timezone.now()).delete()
        self.stdout.write(f"Expired rate-limit buckets removed: {deleted}")
