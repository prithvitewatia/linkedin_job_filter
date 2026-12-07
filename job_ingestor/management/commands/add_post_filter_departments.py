import csv
import json
from pathlib import Path
import logging
from django.core.management.base import BaseCommand

from job_ingestor.models import IngestionSource

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = """
    Reads a csv file containing company name and a list of their
    engineering departments. Adds them to the ingestion sources
    post-fetch-filters for the respective company
    """

    def handle(self, *args, **options):
        file_path = (
          Path(__file__).resolve().parents[2]
          / "static"
          / "job_ingestor"
          / "company_engg_dept.csv"
        )
        # This parameter is used to determine if a source has already a
        # list of engineering departments and do we wish to overwrite them
        # TODO: Make this user supplied option in the future
        overwrite_eng_departments = False

        if not file_path.exists():
            self.stderr.write(
                self.style.ERROR(f"CSV file not found: {file_path}")
            )
            return

        with open(file_path, mode="r", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            for row in reader:
                ingestion_source = IngestionSource.objects.filter(
                    name=row["name"]
                ).last()
                if not ingestion_source:
                    logger.warning(f"No source found for {row['name']}")
                    continue
                departments = json.loads(row["eng_dept"])
                # Normalizing list of
                departments = [dept.lower().strip() for dept in departments]
                post_fetch_filters = ingestion_source.extra_filter_fields.get("post-fetch-filters", {})
                if post_fetch_filters:
                    existing_departments = post_fetch_filters.get("department")
                    if overwrite_eng_departments or (not existing_departments):
                        # This should be loaded as a list. Used in
                        # job_ingestor.ats.GreenhouseATSJobSource.validate_job_item
                        post_fetch_filters["department"] = departments
                else:
                    post_fetch_filters["department"] = departments
                ingestion_source.extra_filter_fields["post-fetch-filters"] = post_fetch_filters
                ingestion_source.save()
                logger.info(f"Added department for {row['name']}")
        self.stdout.write(self.style.SUCCESS(
          "Successfully added engineering departments for mentioned companies"
        ))
