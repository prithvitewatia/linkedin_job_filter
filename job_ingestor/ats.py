"""Adapters for public ATS job-board endpoints.

Provider filters are deliberately explicit: use native API filters where the
provider documents them, and filter returned public-board records locally
where it does not.
"""
from dataclasses import dataclass
from html.parser import HTMLParser
import json
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class NormalizedJob:
    external_id: str
    title: str
    company: str
    location: str
    url: str
    description: str
    extra_info: Optional[dict] = None


class _HTMLTextParser(HTMLParser):
    BLOCK_TAGS = {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag.lower() in self.BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        lines = []
        for line in "".join(self.parts).splitlines():
            line = " ".join(line.split())
            if line:
                lines.append(line)
        return "\n".join(lines)


def html_to_text(value):
    if not value:
        return ""
    parser = _HTMLTextParser()
    parser.feed(value)
    parser.close()
    return parser.text()


def _fetch_json(url):
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "RoleRadar/0.1 (+https://github.com/prithvitewatia/linkedin_job_filter)",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            payload = response.read(15 * 1024 * 1024 + 1)
    except (HTTPError, URLError, TimeoutError) as exc:
        raise RuntimeError(f"ATS request failed for {url}: {exc}") from exc
    if len(payload) > 15 * 1024 * 1024:
        raise RuntimeError(f"ATS response exceeded 15 MB: {url}")
    try:
        return json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"ATS returned invalid JSON for {url}") from exc


def _as_values(value):
    if value is None or value == "":
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [str(value).strip()]


def _normalized(value):
    return " ".join(str(value or "").casefold().split())


def _matches_any(actual_values, configured_values):
    expected = {_normalized(value) for value in _as_values(configured_values)}
    if not expected:
        return True
    actual = {_normalized(value) for value in actual_values if value not in (None, "")}
    return bool(actual & expected)


def _greenhouse(source):
    url = (
        f"https://boards-api.greenhouse.io/v1/boards/{source.board_slug}/jobs"
        f"?{urlencode({'content': 'true'})}"
    )
    payload = _fetch_json(url)
    filters = source.extra_filter_fields or {}
    department_ids = {str(value) for value in _as_values(filters.get("department_ids"))}
    office_ids = {str(value) for value in _as_values(filters.get("office_ids"))}
    jobs = []
    for item in payload.get("jobs", []):
        departments = item.get("departments") or []
        offices = item.get("offices") or []
        if department_ids and not department_ids.intersection(
            str(value.get("id")) for value in departments
        ):
            continue
        if office_ids and not office_ids.intersection(
            str(value.get("id")) for value in offices
        ):
            continue
        if not _matches_any(
            [value.get("name") for value in departments],
            filters.get("department_names"),
        ):
            continue
        if not _matches_any(
            [value.get("name") for value in offices],
            filters.get("office_names"),
        ):
            continue

        description = html_to_text(item.get("content") or "")
        if not description:
            continue
        jobs.append(NormalizedJob(
            external_id=str(item.get("id", "")),
            title=(item.get("title") or "").strip(),
            company=source.name,
            location=((item.get("location") or {}).get("name") or "").strip(),
            url=(item.get("absolute_url") or "").strip(),
            description=description,
            extra_info={
                "departments": departments,
                "offices": offices,
            },
        ))
    return jobs


def _lever(source):
    host = "api.eu.lever.co" if source.provider == "lever_eu" else "api.lever.co"
    filters = source.extra_filter_fields or {}
    # These are documented public postings API filters. urlencode(doseq=True)
    # preserves repeated values (e.g. team=Engineering&team=Platform).
    params = {"mode": "json"}
    for key in ("team", "department", "location", "commitment", "level"):
        values = _as_values(filters.get(key))
        if values:
            params[key] = values
    url = f"https://{host}/v0/postings/{source.board_slug}?{urlencode(params, doseq=True)}"
    payload = _fetch_json(url)
    jobs = []
    for item in payload if isinstance(payload, list) else []:
        description = (item.get("descriptionPlain") or "").strip()
        if not description:
            description = html_to_text(item.get("description") or "")
        if not description:
            continue
        categories = item.get("categories") or {}
        jobs.append(NormalizedJob(
            external_id=str(item.get("id", "")),
            title=(item.get("text") or "").strip(),
            company=source.name,
            location=(categories.get("location") or categories.get("allLocations") or "").strip(),
            url=(item.get("hostedUrl") or item.get("applyUrl") or "").strip(),
            description=description,
            extra_info={"categories": categories},
        ))
    return jobs


def _ashby(source):
    # The public job-board endpoint accepts the board slug and documented
    # includeCompensation option; it does not accept departmentId/team filters.
    # Filter its published job records locally using the exposed names.
    filters = source.extra_filter_fields or {}
    url = f"https://api.ashbyhq.com/posting-api/job-board/{source.board_slug}"
    payload = _fetch_json(url)
    jobs = []
    for item in payload.get("jobs", []):
        if item.get("isListed") is False:
            continue
        if not _matches_any([item.get("department")], filters.get("department")):
            continue
        if not _matches_any([item.get("team")], filters.get("team")):
            continue
        if not _matches_any(
            [item.get("location")], filters.get("location")
        ):
            continue
        description = (item.get("descriptionPlain") or "").strip()
        if not description:
            description = html_to_text(item.get("descriptionHtml") or "")
        if not description:
            continue
        jobs.append(NormalizedJob(
            external_id=str(item.get("id", "")),
            title=(item.get("title") or "").strip(),
            company=source.name,
            location=(item.get("location") or "").strip(),
            url=(item.get("jobUrl") or "").strip(),
            description=description,
            extra_info={
                "department": item.get("department"),
                "team": item.get("team"),
                "isRemote": item.get("isRemote") is True,
                "workplaceType": item.get("workplaceType"),
                "employmentType": item.get("employmentType"),
            },
        ))
    return jobs


def fetch_jobs(source):
    """Fetch, filter, and normalize published jobs for one configured source."""
    from .models import IngestionSource

    adapters = {
        IngestionSource.Provider.GREENHOUSE: _greenhouse,
        IngestionSource.Provider.LEVER: _lever,
        IngestionSource.Provider.LEVER_EU: _lever,
        IngestionSource.Provider.ASHBY: _ashby,
    }
    try:
        adapter = adapters[source.provider]
    except KeyError as exc:
        raise ValueError(f"Unsupported ATS provider: {source.provider}") from exc

    jobs = adapter(source)
    return [
        job for job in jobs
        if job.title and job.url.startswith("https://") and job.description
    ]
