import hashlib

from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError

from capsules.models import Memory


def object_digest(storage, name):
    digest = hashlib.sha256()
    with storage.open(name, "rb") as stored_file:
        while True:
            chunk = stored_file.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


class Command(BaseCommand):
    help = "Copy legacy Supabase media objects to R2 and optionally remove verified source copies."

    def add_arguments(self, parser):
        parser.add_argument(
            "--delete-source",
            action="store_true",
            help="Delete each Supabase source object only after its R2 copy is verified.",
        )

    def handle(self, *args, **options):
        storage = default_storage
        if not hasattr(storage, "primary") or not hasattr(storage, "fallback"):
            raise CommandError("R2-first storage with Supabase fallback is not configured.")
        if storage.fallback is None:
            raise CommandError("Supabase credentials are required to migrate legacy media.")

        total = copied = already_present = removed = 0
        failures = []

        memories = Memory.objects.exclude(file="").only("id", "file", "file_size").iterator()
        for memory in memories:
            total += 1
            name = memory.file.name
            try:
                source_exists = storage.fallback.exists(name)
                target_exists = storage.primary.exists(name)
                if not target_exists:
                    if not source_exists:
                        failures.append(f"memory={memory.pk}: missing from both providers")
                        continue
                    with storage.fallback.open(name, "rb") as source:
                        saved_name = storage.primary.save(name, source)
                    if saved_name != name:
                        failures.append(f"memory={memory.pk}: R2 returned unexpected key {saved_name}")
                        continue
                    copied += 1
                else:
                    already_present += 1

                target_size = storage.primary.size(name)
                if memory.file_size and target_size != memory.file_size:
                    failures.append(
                        f"memory={memory.pk}: database size={memory.file_size} target={target_size}"
                    )
                    continue
                if source_exists:
                    source_size = storage.fallback.size(name)
                    if source_size != target_size:
                        failures.append(
                            f"memory={memory.pk}: size mismatch source={source_size} target={target_size}"
                        )
                        continue
                    source_digest = object_digest(storage.fallback, name)
                    target_digest = object_digest(storage.primary, name)
                    if source_digest != target_digest:
                        failures.append(f"memory={memory.pk}: SHA-256 mismatch")
                        continue

                if options["delete_source"] and source_exists:
                    storage.fallback.delete(name)
                    removed += 1
            except Exception as exc:
                failures.append(f"memory={memory.pk}: {type(exc).__name__}: {exc}")

        self.stdout.write(f"Objects checked: {total}")
        self.stdout.write(f"Copied to R2: {copied}")
        self.stdout.write(f"Already in R2: {already_present}")
        self.stdout.write(f"Supabase objects deleted: {removed}")
        self.stdout.write(f"Failures: {len(failures)}")
        for failure in failures:
            self.stderr.write(failure)
        if failures:
            raise CommandError("Media migration incomplete. Keep Supabase credentials and source objects.")
        if not options["delete_source"]:
            self.stdout.write("Copy complete; Supabase source objects were retained.")
