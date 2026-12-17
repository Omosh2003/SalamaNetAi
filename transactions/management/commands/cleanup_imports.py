from django.core.management.base import BaseCommand

from transactions.services import importer


class Command(BaseCommand):
    help = "Delete temporary uploaded transaction files that were never confirmed (default: older than 24 hours). Run it daily from cron or Task Scheduler."

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=24)

    def handle(self, *args, **opts):
        n = importer.cleanup_stale(opts["hours"])
        self.stdout.write(f"Cancelled and deleted {n} stale import(s).")
