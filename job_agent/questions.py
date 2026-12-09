"""Normalize and classify application-form questions.

The class of a question is decided here, in plain code, never by a model:

- ``RESTRICTED`` questions (work authorization, sponsorship, demographic and
  EEO, disability, veteran status, salary, notice period) are answered from a
  stored answer or by asking the user. They are never generated.
- ``FIXED`` questions ask for a profile fact (name, email, phone, links,
  location, resume) and are filled from the database.
- Everything else is ``FREE_TEXT``.

RESTRICTED is checked first, so a model or a looser FIXED rule can never
downgrade a restricted question.
"""
import re
import unicodedata
from enum import StrEnum


class QuestionCategory(StrEnum):
    RESTRICTED = "restricted"
    FIXED = "fixed"
    FREE_TEXT = "free_text"


# Rules run on normalized text (lowercase, ascii, punctuation removed).
_RESTRICTED_PATTERNS = (
    # Work authorization and sponsorship.
    r"\bauthori[sz]ed to work\b", r"\bwork authori[sz]ation\b", r"\bright to work\b",
    r"\beligible to work\b", r"\bwork permit\b", r"\bsponsorship\b", r"\bvisa\b",
    # Demographic and EEO.
    r"\bgender\b", r"\bpronouns?\b", r"\bracial\b", r"\byour race\b",
    r"\brace (?:and |or )?ethnic", r"\bethnicity\b", r"\bethnic\b",
    r"\bhispanic\b", r"\blatino\b", r"\bsexual orientation\b", r"\btransgender\b",
    r"\bdate of birth\b", r"\bmarital status\b", r"\breligion\b",
    r"\bequal employment\b", r"\beeo\b", r"\bdemographic\b",
    # Disability and veteran status.
    r"\bdisabilit(?:y|ies)\b", r"\bdisabled\b", r"\bveteran\b", r"\bmilitary\b",
    # Salary.
    r"\bsalary\b", r"\bcompensation\b", r"\bctc\b", r"\bremuneration\b",
    r"\bpay expectations?\b", r"\bexpected pay\b",
    # Notice period and start date.
    r"\bnotice period\b", r"\bearliest start\b", r"\bstart date\b",
    r"\bwhen (?:can|could) you (?:start|join)\b", r"\bhow soon can you (?:start|join)\b",
)

# Each profile field maps to patterns for the questions it answers.
_FIXED_PATTERNS = {
    "first_name": (r"\bfirst name\b", r"\bgiven name\b"),
    "last_name": (r"\blast name\b", r"\bsurname\b", r"\bfamily name\b"),
    "full_name": (r"\bfull name\b", r"\blegal name\b", r"^name$"),
    "email": (r"\be ?mail\b",),
    "phone": (r"\bphone\b", r"\bmobile\b", r"\bcontact number\b", r"\btelephone\b"),
    "location": (r"\bcurrent location\b", r"\bcity\b", r"^location$", r"\bwhere are you (?:based|located)\b"),
    "linkedin_url": (r"\blinkedin\b",),
    "github_url": (r"\bgithub\b",),
    "portfolio_url": (r"\bportfolio\b", r"\bwebsite\b", r"\bpersonal site\b"),
    "resume": (r"\bresume\b", r"\bcv\b", r"\bcurriculum vitae\b"),
}


def normalize_question(text: str) -> str:
    """Reduce a question to a stable key: lowercase ascii words only.

    "Are you legally authorized to work in India? *" and the same question
    without the asterisk give the same key.
    """
    if not isinstance(text, str):
        raise TypeError(f"question must be a string, got {type(text).__name__}")
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", " ", ascii_text.casefold()).split()
    if not words:
        raise ValueError(f"question has no words after normalization: {text!r}")
    return " ".join(words)


def classify_question(text: str) -> QuestionCategory:
    key = normalize_question(text)
    if any(re.search(pattern, key) for pattern in _RESTRICTED_PATTERNS):
        return QuestionCategory.RESTRICTED
    if profile_field_for(text) is not None:
        return QuestionCategory.FIXED
    return QuestionCategory.FREE_TEXT


def profile_field_for(text: str):
    """The profile field (or "resume") that answers this question, or None."""
    key = normalize_question(text)
    for field, patterns in _FIXED_PATTERNS.items():
        if any(re.search(pattern, key) for pattern in patterns):
            return field
    return None
