# Plan: more job sources for Indian companies

Status: proposal, not started. Nothing here is implemented. Written on 2026-12-11. Findings were checked that day with read-only requests to public job-board APIs (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee) for about 150 Indian company slugs, each match confirmed by company name and sample job locations. Job counts are from that day and will change.

## 1. Findings

### Indian companies already on supported providers (confirmed)

| Provider | Slug (open jobs on 2026-12-11) |
|---|---|
| Lever | `meesho` (62), `zeta` (33), `hevodata` (40), `pocketfm` (14), `mindtickle` (17), `fampay` (9) |
| Greenhouse | `inmobi` (68), `glance` (24), `druva` (18), `sigmoid` (47), `observeai` (9), `truefoundry` (13), `hackerrank` (30) |
| Ashby | `atlan` (9), `sarvam` (48), `spotdraft` (11), `composio` (33), `lyzr` (24) |

### SmartRecruiters (not supported yet)

Swiggy `swiggy` (134), Freshworks `freshworks` (110), ixigo `ixigo` (9), Mindtickle `mindtickle` (11), HackerRank `hackerrank` (29). Workable and Recruitee had no Indian matches.

### False positives

These slugs exist but belong to unrelated, non-Indian companies: `fi` (Lever), `navi` (Ashby), `eternal` (Lever, not Zomato), `slice` (Greenhouse), `clear` (Greenhouse, not ClearTax), `porter` (Greenhouse and Lever), `scaler` (Ashby). Any discovery tool must make the owner confirm each match by company name and location.

### Other findings

- **PhonePe** has a Greenhouse job-board page, but the slug `phonepe` returns "Job not found" from the API. The real board name still needs to be found.
- **Flipkart** uses TurboHire. Its early-careers site is on HirePro.
- **Zepto, Zerodha, Zoho, Nykaa and Meesho's own careers site** render jobs in the browser, so their hiring system could not be seen from the HTML. Each needs a manual check in a browser.
- **Keka Hire** documents only an embed script and an OAuth API that needs credentials. The JSON endpoints its tenants' careers pages appear to use are undocumented.
- **Darwinbox** has no documented public careers API.

## 2. Providers in priority order

### Tier 0: seed rows only, no code

- Add the confirmed sources above to `job_ingestor/static/job_ingestor/initial_ingestion_sources.csv`.
- Run `add_post_filter_departments` so each one gets an engineering department filter.

### Tier 1: SmartRecruiters adapter (documented public API)

- List jobs from `GET https://api.smartrecruiters.com/v1/companies/{id}/postings`. It pages with `offset` and `limit` and accepts `country=in` to filter at the source.
- The list has no description, so each job needs a second request for its details. Fetch details only for jobs that are new or changed, using the list's `releasedDate` or `updatedOn`.
- The location includes a country code, which goes into `JobLocation.country_code`.

### Tier 2: Workday (undocumented but stable endpoint)

- `POST https://{tenant}.wd{N}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs`, then one request per job for details.
- Worth it mainly for Indian conglomerates and large employers. Each company has to be found by hand.
- Workday application forms need an account per company. Assisted apply pauses at that login wall until the owner logs in (decision 4 in section 5).

### Tier 3: Indian HR systems (spike each one before deciding)

Candidates: Darwinbox, Keka Hire, Zoho Recruit, TurboHire (Flipkart). HirePro is campus hiring only, so skip it.

For each:

1. Open a real tenant's careers page in the Playwright browser and record its network requests.
2. Read its `robots.txt` and terms of use.
3. Check that the response is stable across 2 to 3 tenants.
4. Decide to build it, or record it as rejected in `docs/project-status.md`.

Undocumented endpoints change without notice. Validate their responses strictly and raise an error when they differ (see `AGENTS.md`, "Fail fast and loud").

### Tier 4: generic careers-page adapter (custom sites such as Zerodha)

- Many careers pages include schema.org `JobPosting` data (`application/ld+json`). One generic adapter could read it, with config listing the page or sitemap URLs.
- Its location comes as `jobLocation.address.addressCountry`, which suits `locations.py`.
- Sites that render jobs in the browser and have no such data are out of scope.

### Not recommended for automatic ingestion

Naukri, Instahyre, Wellfound, Cutshort, Hirist, iimjobs, Foundit: none has a public API, and their terms forbid scraping.

- Use the existing manual upload at `/ingest/` instead. It is LinkedIn-only today; decided: widen it to accept posts from other job sites (decision 5 in section 5).
- Optional extra: Hacker News "Who is hiring" through the public Algolia API, filtered for India or remote.

## 3. Changes to the code

1. **Provider and config model**
   - Add one `IngestionSource.Provider` choice and one entry in `ATS_ADAPTERS` (`job_ingestor/ats.py`) per provider.
   - Workday needs a tenant, a `wdN` host and a site; Darwinbox and Keka need a subdomain. Decided: a new `provider_config` JSON field, validated per provider in the model's `clean()` and again in the adapter (needs a migration).
2. **Shared code**
   - The three existing adapters repeat `add_prefetch_filters`, `fetch_jobs` and `filter_api_results`.
   - Before adding a fourth, move that into `AbstractATSJobSource`, with a hook for providers that page through results or need a details request per job.
3. **Request limits and timing**
   - Adapters that make a request per job need a request delay per provider and a maximum number of detail requests per poll.
   - Check that a poll finishes inside the 900 s Redis lock in `poll_ats_source` (`job_ingestor/tasks.py`). A large board such as Swiggy could exceed it.
4. **Change detection**
   - Store each job's "updated" timestamp from the source in `extra_info`, so unchanged jobs skip the details request.
   - The existing rule (a changed description clears the classification) stays.
5. **Location**
   - Use the source's own India filter where one exists (SmartRecruiters `country=in`, Workday's country filter).
   - Test `locations.py` against real Indian location strings: "Gurgaon", "Bengaluru/Bangalore", "Delhi NCR", "Pan India", "Remote - IN", "Hyderabad, Telangana". "ncr" is a noise word there, so "NCR" on its own stays unresolved.
6. **URLs**
   - Check that `_canonical_job_url` keeps the query parameters that identify a job on the new sites (Workday and SmartRecruiters URLs).
7. **Department filter**
   - Extend `add_post_filter_departments` and `build_department_csv` for each new provider (SmartRecruiters `department.label`, Workday's job-family filter).
8. **Discovery command (new)**
   - A `discover_sources` management command that takes a list of company names and tries each known provider.
   - It prints the board name and 3 sample jobs with locations for the owner to confirm. It never saves anything, because of the false positives in section 1.
9. **Source health**
   - Show in the admin when a source returns 0 jobs over several polls, or when a slug that used to work starts returning errors.
10. **Apply flow (`job_agent`)**
    - Each new provider needs its own instruction file (project-status roadmap item 4).
    - Add a flag per provider for whether its application form needs a login (Workday, some Darwinbox tenants), so the Assist button can say so in advance.
    - On a login wall the agent stops and says "Login Requested", then waits for the owner's "Login completed" (decision 4 in section 5). It never enters credentials itself.
11. **Docs**
    - Update the provider table in `README.md` and the "Done" and "To do" sections of `docs/project-status.md` with each change.

## 4. Rollout (one PR per step, verified by running each)

| # | Change | Verification |
|---|---|---|
| 1 | Seed Tier 0 sources and department filters | Run the seed command, poll each new source from the admin, count India jobs kept vs dropped, read the unresolved-location warnings |
| 2 | Move shared adapter code into the base class | Poll one source per existing provider before and after; job counts must match |
| 3 | `provider_config` field and migration | `makemigrations --check --dry-run`; show the database before and after |
| 4 | SmartRecruiters adapter, plus Swiggy, Freshworks, ixigo | Poll from `manage.py shell`; time the run against the lock TTL |
| 5 | `discover_sources` command | Run it on 50 Indian company names; owner reviews the output |
| 6 | Spikes for Darwinbox, Keka, Zoho Recruit and TurboHire | Write-up only; owner decides which to build |
| 7 | Workday adapter, then the generic `JobPosting` adapter | Same as step 4 |
| 8 | Apply instruction files for the new providers | One assisted run per provider, owner reviews the form |

## 5. Decisions (owner, 2026-12-11)

1. **Undocumented endpoints** (Workday, Darwinbox, Keka, TurboHire): allowed when `robots.txt` allows them.
2. **Foreign companies with India offices** that hire for India roles (for example Observe.AI, TrueFoundry, Atlan): included.
3. **Provider config**: stored in a new `provider_config` JSON field, not encoded in `board_slug`.
4. **Jobs whose application needs a login** (for example Workday): ingested. The owner reviews every application form and handles logins himself. On a login wall the agent stops and says "Login Requested". The owner logs in and replies "Login completed", and the agent continues.
5. **Upload page**: widened from LinkedIn-only to pasted posts from other job sites.

## Sources

- [PhonePe Greenhouse job board](https://job-boards.greenhouse.io/phonepe/jobs/6506103003)
- [Flipkart early careers (HirePro)](https://flipkartearlycareers.hirepro.in/)
- [Keka: embed code for your career site](https://help.keka.com/hc/en-us/articles/39946782104721-How-to-Use-the-Embed-Code-for-Your-Career-Site-in-Keka-Hire)
- [Keka: integrating Keka Hire with a career portal](https://help.keka.com/hc/en-us/articles/39946571327505-How-to-integrate-Keka-Hire-with-organization-s-career-portal)
- [Keka careers exporter (third party, describes the unofficial endpoints)](https://apify.com/nexgenwatch/keka-jobs)
- [Greenhouse job board API](https://developers.greenhouse.io/job-board.html)
- [Workday jobs scraper (shows the cxs endpoint pattern)](https://apify.com/vamsi-krishna/workday-jobs-scraper.md)
