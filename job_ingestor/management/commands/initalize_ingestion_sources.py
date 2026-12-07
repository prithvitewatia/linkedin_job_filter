import csv
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction
from job_ingestor.models import IngestionSource


class Command(BaseCommand):
    help = "Initialize job ingestion sources from CSV"

    def handle(self, *args, **options):
        file_path = (
          Path(__file__).resolve().parents[2]
          / "static"
          / "job_ingestor"
          / "initial_ingestion_sources.csv"
        )

        if not file_path.exists():
            self.stderr.write(
                self.style.ERROR(f"CSV file not found: {file_path}")
            )
            return
        batch_size = 1000
        ingestion_sources = []

        with open(file_path, mode="r", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)

            with transaction.atomic():
                for row in reader:
                    ingestion_sources.append(
                        IngestionSource(
                          name=row["name"],
                          provider=row["provider"],
                          board_slug=row["board_slug"],
                        )
                    )

                    # Flush in batches to keep memory usage low on large files
                    if len(ingestion_sources) >= batch_size:
                        IngestionSource.objects.bulk_create(
                            ingestion_sources, ignore_conflicts=True
                        )
                        ingestion_sources.clear()

                # Insert any remaining rows
                if ingestion_sources:
                    IngestionSource.objects.bulk_create(
                        ingestion_sources, ignore_conflicts=True
                    )

        self.stdout.write(self.style.SUCCESS(
          "Successfully imported job ingestion sources"
        ))
