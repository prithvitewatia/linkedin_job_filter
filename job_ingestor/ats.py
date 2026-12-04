"""Adapters for public ATS job-board endpoints.

These adapters only read published job-board data; they never submit applications.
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
    extra_info: Optional[dict]


class _HTMLTextParser(HTMLParser):
    BLOCK_TAGS = {"br", "p", "div", "li", "tr", "h1", "h2", "h3"}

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
        return " ".join(" ".join("".join(self.parts).split()).split())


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


def _greenhouse(source):
    url = f"https://boards-api.greenhouse.io/v1/boards/{source.board_slug}/jobs?{urlencode({'content': 'true'})}"
    payload = _fetch_json(url)
    jobs = []
    for item in payload.get("jobs", []):
        description = html_to_text((item.get("content") or ""))
        if not description:
            continue
        jobs.append(NormalizedJob(
            external_id=str(item.get("id", "")),
            title=(item.get("title") or "").strip(),
            company=source.name,
            location=((item.get("location") or {}).get("name") or "").strip(),
            url=(item.get("absolute_url") or "").strip(),
            description=description,
        ))
    return jobs


def _lever(source):
    host = "api.eu.lever.co" if source.provider == "lever_eu" else "api.lever.co"
    url = f"https://{host}/v0/postings/{source.board_slug}?mode=json"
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
        ))
    return jobs


def _ashby(source):
    url = f"https://api.ashbyhq.com/posting-api/job-board/{source.board_slug}"
    filter_options = source.extra_filter_fields
    if filter_options:
        url = f"{url}?{urlencode(filter_options)}"
    payload = _fetch_json(url)
    jobs = []
    for item in payload.get("jobs", []):
        if item.get("isListed") is False:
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
                "isRemote": item.get("isRemote") == "true",
            }
        ))
    return jobs


def fetch_jobs(source):
    """Fetch and normalize all published jobs for one configured source."""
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
