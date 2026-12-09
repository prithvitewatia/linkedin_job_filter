from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError

from job_agent.background import BackgroundDocumentError, load_background
from job_agent.models import ApplicantProfile, Resume


class Command(BaseCommand):
    help = "Check that the data the apply feature needs is in place."

    def handle(self, *args, **options):
        problems = []

        try:
            profile = ApplicantProfile.load()
            self.stdout.write(f"Profile: {profile.full_name} <{profile.email}>")
        except ApplicantProfile.DoesNotExist as exc:
            problems.append(str(exc))

        try:
            resume = Resume.default()
            resume.clean()
            self.stdout.write(f"Default resume: {resume.label} ({resume.path})")
        except (Resume.DoesNotExist, ValidationError) as exc:
            problems.append(f"Resume: {exc}")

        try:
            text = load_background()
            self.stdout.write(f"Background document: {len(text.split())} words")
        except BackgroundDocumentError as exc:
            problems.append(str(exc))

        if problems:
            raise CommandError("Apply setup is incomplete:\n- " + "\n- ".join(problems))
        self.stdout.write(self.style.SUCCESS("Apply setup is complete."))
