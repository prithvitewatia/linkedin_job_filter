import csv
from pathlib import Path
import logging
from django.core.management.base import BaseCommand
from job_ingestor.utils import get_all_departments_for_company

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = """
    Queries ATS sources and uses their department api to build
    a csv for company and all departments.
    This csv is then manually given to an AI model such as chatgpt or
    claude to obtain a list of engineering or technology related departments.
    That csv is then processed and use to do post fetch filtering using
    command `add_post_filter_departments.py`
    """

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
        output_list = []
        field_names = ["name", "all_depts"]


        with open(file_path, mode="r", encoding="utf-8-sig") as file:
            reader = csv.DictReader(file)
            for row in reader:
                all_depts=get_all_departments_for_company(row)
                if all_depts:
                    logger.info(f"Got all departments for {row['name']}")
                    output_list.append(
                      {"name": row["name"], "all_depts": all_depts}
                    )
                else:
                    logger.info(f"Error getting departments for {row['name']}")

        with open("company_all_dept.csv", mode="w", newline="",
                  encoding="utf-8") as file:
          writer = csv.DictWriter(file, fieldnames=field_names)
          writer.writeheader()  # Writes the column names
          writer.writerows(output_list)  # Writes the dictionary data

        self.stdout.write(self.style.SUCCESS(
          "Successfully obtained companies departments"
        ))
