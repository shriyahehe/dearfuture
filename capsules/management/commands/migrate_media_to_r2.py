from django.core.management.base import BaseCommand, CommandError
from django.core.files.storage import default_storage
from capsules.models import Memory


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

        total = 0
        copied = 0
        already_present = 0
        removed = 0
        failures = []

        memories = Memory.objects.exclude(file="").only("id", "file", "file_size").iterator()
        for memory in memories:
            total += 1
            name = memory.file.name
            try:
                if not storage.primary.exists(name):
                    if not storage.fallback.exists(name):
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

                source_size = (
                    storage.fallback.size(name)
                    if storage.fallback.exists(name)
                    else storage.primary.size(name)
                )
                target_size = storage.primary.size(name)
                if source_size != target_size:
                    failures.append(
                        f"memory={memory.pk}: size mismatch source={source_size} target={target_size}"
                    )
                    continue
                if memory.file_size and target_size != memory.file_size:
                    failures.append(
                        f"memory={memory.pk}: database size={memory.file_size} target={target_size}"
                    )
                    continue

                if options["delete_source"] and storage.fallback.exists(name):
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
            self.stdout.write("Dry-run mode: Supabase source objects were retained.")
