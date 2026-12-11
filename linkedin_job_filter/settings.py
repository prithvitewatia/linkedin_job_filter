"""
Django settings for linkedin_job_filter project.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR))

SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
DEBUG = os.getenv("DJANGO_DEBUG", False)
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "Missing DJANGO_SECRET_KEY environment variable."
    )
ALLOWED_HOSTS = ["localhost","127.0.0.1","[::1]","testserver"]
CSRF_TRUSTED_ORIGINS = ["http://localhost","http://127.0.0.1"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "job_ingestor",
    "job_classifier",
    "job_agent",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "linkedin_job_filter.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "linkedin_job_filter.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.getenv("DATABASE_PATH", str(DATA_DIR / "db.sqlite3")),
        "OPTIONS": {"timeout": 30},
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

# ATS jobs are kept only when located in, or remote from, one of these countries
# (ISO 3166-1 alpha-2 codes). See job_ingestor/locations.py.
ATS_ALLOWED_COUNTRY_CODES = ("IN",)

# Applicant data used by the apply feature. Both are placed by the user and are
# gitignored: PDF resumes in RESUMES_DIR, and the background document that
# generated answers are grounded in.
RESUMES_DIR = BASE_DIR / "resumes"
BACKGROUND_PATH = BASE_DIR / "profile" / "background.md"
QUESTION_ANSWER_HISTORY_PATH = BASE_DIR / "profile" / "question_answer_history.md"

# Shared secret the assisted apply observer (scripts/apply_observer.py) and the
# Claude Code sessions it starts send as "Authorization: Bearer <token>".
# The observer endpoints refuse every request while it is unset.
ASSISTED_APPLY_TOKEN = os.getenv("ASSISTED_APPLY_TOKEN")

MEDIA_URL = "/media/"
MEDIA_ROOT = os.getenv("MEDIA_ROOT", str(DATA_DIR / "media"))

REDIS_URL = os.getenv("REDIS_URL")
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 900
CELERY_TASK_SOFT_TIME_LIMIT = 840

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Email remains local-only until an external email provider is configured.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Poll configured public ATS job boards every six hours.
CELERY_BEAT_SCHEDULE = {
    "poll-ats-sources-every-six-hours": {
        "task": "job_ingestor.tasks.schedule_ats_polling",
        "schedule": 6 * 60 * 60,
    },
}
