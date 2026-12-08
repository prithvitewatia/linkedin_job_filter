"""Adapters for public ATS job-board endpoints.

These adapters only read published job-board data; they never submit applications.
"""
import abc
import functools
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlencode
import logging
from django.conf import settings
from .locations import (
    JobLocation, LocationMatch, LocationPolicy, country_code_from_structured,
)
from .models import IngestionSource
from .utils import _fetch_json, html_to_text

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NormalizedJob:
    external_id: str
    title: str
    company: str
    location: str
    url: str
    description: str
    apply_url: str
    extra_info: Optional[dict] = field(default_factory=dict)

    def __str__(self):
        return f"{self.external_id} {self.title} {self.company}"

    def __repr__(self):
        return f"NormalizedJob(external_id={self.external_id}, title={self.title!r}, company={self.company!r})"

class AbstractATSJobSource(abc.ABC):

    @abc.abstractmethod
    def add_prefetch_filters(self):
        pass

    @abc.abstractmethod
    def validate_job_item(self, job_item):
        pass

    @abc.abstractmethod
    def filter_api_results(self, api_results):
        pass

    @abc.abstractmethod
    def fetch_jobs(self):
        pass

    @abc.abstractmethod
    def extract_locations(self, job_item):
        """Return the job's locations as a list of JobLocation."""

    @functools.cached_property
    def location_policy(self):
        return LocationPolicy(settings.ATS_ALLOWED_COUNTRY_CODES)

    @functools.cached_property
    def _logged_unresolved(self):
        return set()

    def is_location_allowed(self, job_item):
        """
        Post-fetch filter shared by every provider: keep only jobs located in,
        or remote from, the allowed countries. A job whose location cannot be
        resolved is dropped and logged. Only the locations that could not be
        determined are logged; a determined location outside the allowed
        countries is dropped silently.
        """
        locations = self.extract_locations(job_item)
        outcome = self.location_policy.classify(locations)
        if outcome is LocationMatch.UNRESOLVED:
            unresolved = tuple(self.location_policy.unresolved(locations))
            if unresolved not in self._logged_unresolved:
                self._logged_unresolved.add(unresolved)
                logger.warning(
                    "%s: skipping job %s, could not determine location %r "
                    "(not logged again for other jobs with the same location "
                    "in this poll)",
                    self.source_name, job_item.get("id"), list(unresolved),
                )
        return outcome is LocationMatch.MATCH


class GreenhouseATSJobSource(AbstractATSJobSource):
    JOBS_API_URL_FORMAT = "https://boards-api.greenhouse.io/v1/boards/%s/jobs"

    def __init__(self, source):
        self.api_url = self.JOBS_API_URL_FORMAT % source.board_slug
        self.source_name = source.name
        self.prefetch_filters = {
            "content": "true",
            **source.extra_filter_fields.get("pre-fetch-filters", {})
        }
        self.post_fetch_filters = source.extra_filter_fields.get(
            "post-fetch-filters", {}
         )

    def add_prefetch_filters(self):
        if self.prefetch_filters:
            self.api_url = f"{self.api_url}?{urlencode(self.prefetch_filters)}"

    def fetch_jobs(self):
        self.add_prefetch_filters()
        logger.info("Fetching jobs url %s", self.api_url)
        api_results = _fetch_json(self.api_url)
        return self.filter_api_results(api_results)

    def filter_api_results(self, api_results):
        jobs = []
        for item in api_results.get("jobs", []):
            valid, validated_data = self.validate_job_item(item)
            if not valid:
                continue
            jobs.append(NormalizedJob(**validated_data))
        return jobs

    def validate_job_item(self, job_item):
        """
        A method to validate if the job item is valid.
        """
        description = html_to_text((job_item.get("content") or ""))
        if not description:
            return False, {}
        for key, value in self.post_fetch_filters.items():
            # Special rules for allowing department filtering as its not
            # a key value pair but a list, which is obtained and stored
            # in the db. Later, if we face error, we can build a management
            # command, that will fetch all departments using api for
            # that company, and filter software engineering departments.
            if key.lower() == "department":
                all_departments =set(
                    dept["name"].lower()
                    for dept in job_item["departments"]
                )
                any_dept_match = any(
                    dept.lower() in all_departments for dept in value
                )
                if not any_dept_match:
                    return False, {}
            elif job_item.get(key).lower() != value.lower():
                return False, {}
        if not self.is_location_allowed(job_item):
            return False, {}
        valid = True
        validated_data = {
            "external_id": str(job_item["id"]),
            "title": job_item["title"].strip(),
            "company": self.source_name,
            "location": job_item["location"]["name"].strip(),
            "url": job_item["absolute_url"],
            # The application form is reached from the posting page itself.
            "apply_url": job_item["absolute_url"],
            "description": description,
        }
        return valid, validated_data

    def extract_locations(self, job_item):
        # Greenhouse only gives free text: the job's location name and, because
        # we request content=true, the free-text location of each office.
        raw_locations = [job_item["location"]["name"]]
        for office in job_item.get("offices") or []:
            raw_locations.append(office.get("location") or office["name"])
        return [
            JobLocation(raw=raw)
            for raw in dict.fromkeys(raw.strip() for raw in raw_locations)
            if raw
        ]


class LeverATSJobSource(AbstractATSJobSource):
    JOBS_API_URL_FORMAT = "https://%s/v0/postings/%s"

    def __init__(self, source):
        self.host = (
            "api.eu.lever.co"
            if source.provider == "lever_eu"
            else "api.lever.co"
        )
        self.api_url = self.JOBS_API_URL_FORMAT % (self.host, source.board_slug)
        self.source_name = source.name
        # mode=json must be provided for this api
        self.prefetch_filters = {
            "mode": "json",
            **source.extra_filter_fields.get("pre-fetch-filters", {}),
        }
        self.post_fetch_filters = source.extra_filter_fields.get(
            "post-fetch-filters", {}
        )

    def add_prefetch_filters(self):
        if self.prefetch_filters:
            self.api_url = f"{self.api_url}?{urlencode(self.prefetch_filters)}"

    def fetch_jobs(self):
        self.add_prefetch_filters()
        logger.info("Fetching jobs url %s", self.api_url)
        api_results = _fetch_json(self.api_url)
        return self.filter_api_results(api_results)

    def filter_api_results(self, api_results):
        jobs = []
        for item in api_results:
            valid, validated_data = self.validate_job_item(item)
            if not valid:
                continue
            jobs.append(NormalizedJob(**validated_data))
        return jobs

    def validate_job_item(self, job_item):
        """
        A method to validate if the job item is valid.
        """
        # First do our custom filtering, if it doesn't meet the requirements,
        # no further need of processing
        for key, value in self.post_fetch_filters.items():
            # special filtering for departments
            # This can also be done in pre-fetching as we can pass
            # the filter for departments. However, since they are case-sensitive,
            # and url length can be limited, its better to do
            # post fetch filtering
            if key.lower() == "department":
                current_department = job_item["categories"]["department"].lower()
                if current_department not in value:
                    return False, {}
            elif job_item.get(key).lower() != value.lower():
                return False, {}
        if not self.is_location_allowed(job_item):
            return False, {}
        description = (job_item.get("descriptionPlain") or "").strip()
        if not description:
            description = html_to_text(
                job_item.get("descriptionHtml") or "")
        if not description:
            return False, {}

        valid = True
        # We will use brackets instead of get because we dont want to fail
        # silently
        validated_data = {
            "description": description,
            "external_id": job_item["id"].strip(),
            "title": job_item["text"].strip(),
            "company": self.source_name.strip(),
            "location": job_item["categories"]["location"].strip(),
            "url": job_item["hostedUrl"].strip(),
            "apply_url": job_item["applyUrl"].strip(),
            "extra_info": {
                "is_remote": job_item.get("workplaceType").lower() == "remote",
            }
        }
        return valid, validated_data

    def extract_locations(self, job_item):
        # Lever's top-level `country` (ISO alpha-2, may be null) describes the
        # primary location only. Other locations are free text.
        categories = job_item["categories"]
        primary = categories["location"].strip()
        locations = [JobLocation(
            raw=primary,
            country_code=country_code_from_structured(job_item.get("country")),
        )]
        for extra in categories.get("allLocations") or []:
            if extra.strip() and extra.strip() != primary:
                locations.append(JobLocation(raw=extra.strip()))
        return locations


class AshbyATSJobSource(AbstractATSJobSource):
    JOBS_API_URL_FORMAT = "https://api.ashbyhq.com/posting-api/job-board/%s"

    def __init__(self, source):
        self.api_url = self.JOBS_API_URL_FORMAT % source.board_slug
        self.source_name = source.name
        self.prefetch_filters = source.extra_filter_fields.get(
            "pre-fetch-filters", {}
        )
        self.post_fetch_filters = source.extra_filter_fields.get(
            "post-fetch-filters", {}
        )

    def add_prefetch_filters(self):
        # Currently ashby api supports only include compensation option
        # which we don't require at the moment, hence we will not add those
        if self.prefetch_filters:
            self.api_url = f"{self.api_url}?{urlencode(self.prefetch_filters)}"

    def fetch_jobs(self):
        self.add_prefetch_filters()
        logger.info("Fetching jobs url %s", self.api_url)
        api_results = _fetch_json(self.api_url)
        return self.filter_api_results(api_results)

    def filter_api_results(self, api_results):
        jobs = []
        for item in api_results.get("jobs", []):
            valid, validated_data = self.validate_job_item(item)
            if not valid:
                continue
            jobs.append(NormalizedJob(**validated_data))
        return jobs

    def extract_locations(self, job_item):
        # Ashby documents `address.postalAddress.addressCountry` for the primary
        # location and an `address` object per secondary location. A missing
        # country is omitted by Ashby. The docs do not say whether the country is
        # a name or a code, so country_code_from_structured accepts either.
        postal = (job_item.get("address") or {}).get("postalAddress") or {}
        locations = [JobLocation(
            raw=job_item["location"].strip(),
            country_code=country_code_from_structured(postal.get("addressCountry")),
        )]
        for secondary in job_item.get("secondaryLocations") or []:
            address = secondary.get("address") or {}
            address = address.get("postalAddress") or address
            locations.append(JobLocation(
                raw=secondary["location"].strip(),
                country_code=country_code_from_structured(address.get("addressCountry")),
            ))
        return locations

    def validate_job_item(self, job_item):
        """
        A method to validate if the job item is valid.
        """
        for key , value in self.post_fetch_filters.items():
            if key.lower() == "department":
                current_department = job_item["department"].lower()
                if current_department not in value:
                    return False, {}
            elif job_item.get(key).lower() != value.lower():
                return False, {}
        if job_item.get("isListed") is False:
            return False, {}
        if not self.is_location_allowed(job_item):
            return False, {}
        description = (job_item.get("descriptionPlain") or "").strip()
        if not description:
            description = html_to_text(
                job_item.get("descriptionHtml") or "")
        if not description:
            return False, {}
        valid = True
        # We will use brackets instead of get because we dont want to fail
        # silently
        validated_data = {
            "description": description,
            "external_id": job_item["id"].strip(),
            "title": job_item["title"].strip(),
            "company": self.source_name.strip(),
            "location": job_item["location"].strip(),
            "url": job_item["jobUrl"].strip(),
            "apply_url": job_item["applyUrl"].strip(),
            "extra_info": self._extract_extra_info(job_item),
        }
        return valid, validated_data

    @staticmethod
    def _extract_extra_info(job_item):
        """
        Build extra_info from optional Ashby fields. Ashby omits a field when
        the data is missing in Ashby, so an absent key means "unknown" and is
        left out. A present value of the wrong type is a malformed response.
        """
        extra_info = {}
        is_remote = job_item.get("isRemote")  # nullable in Ashby's API
        if isinstance(is_remote, bool):
            extra_info["is_remote"] = is_remote
        elif is_remote is not None:
            logger.warning(
                "Ashby job %s: ignoring non-boolean isRemote %r",
                job_item.get("id"), is_remote)
        return extra_info

ATS_ADAPTERS = {
    IngestionSource.Provider.GREENHOUSE: GreenhouseATSJobSource,
    IngestionSource.Provider.LEVER: LeverATSJobSource,
    IngestionSource.Provider.LEVER_EU: LeverATSJobSource,
    IngestionSource.Provider.ASHBY: AshbyATSJobSource,
}

def fetch_jobs(source):
    """Fetch and normalize all published jobs for one configured source."""

    try:
        adapter = ATS_ADAPTERS[source.provider]
    except KeyError as exc:
        raise ValueError(f"Unsupported ATS provider: {source.provider}") from exc

    return adapter(source).fetch_jobs()

