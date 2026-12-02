from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

POST_START = "---POST---"
POST_END = "---END-POST---"


@dataclass(frozen=True)
class ParsedPost:
    url: str
    text: str
    line_number: int


@dataclass(frozen=True)
class ParseIssue:
    line_number: int
    message: str


def parse_posts(file_text: str):
    lines = file_text.splitlines()
    posts, issues = [], []
    i = 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        url_line, url = i + 1, lines[i].strip()
        i += 1
        if i >= len(lines) or lines[i].strip() != POST_START:
            issues.append(ParseIssue(url_line, f"Expected {POST_START} after URL."))
            while i < len(lines) and not lines[i].strip().lower().startswith(("http://", "https://")):
                i += 1
            continue
        i += 1
        body = []
        while i < len(lines) and lines[i].strip() != POST_END:
            if lines[i].strip() == POST_START:
                issues.append(ParseIssue(i + 1, f"Nested {POST_START}; block is malformed."))
                break
            body.append(lines[i])
            i += 1
        if i >= len(lines):
            issues.append(ParseIssue(url_line, f"Missing {POST_END} for block starting on line {url_line}."))
            break
        if lines[i].strip() == POST_START:
            continue
        i += 1
        text = "\n".join(body).strip()
        if not text:
            issues.append(ParseIssue(url_line, "Post text is empty."))
            continue
        posts.append(ParsedPost(url, text, url_line))
    return posts, issues


def normalize_linkedin_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("URL must use http or https.")

    # LinkedIn now shares posts using lnkd.in short links (for example,
    # https://lnkd.in/p/...). Keep these links intact so the user can open
    # the post; only accept LinkedIn-owned hosts, not arbitrary URLs.
    if host == "lnkd.in":
        if not parsed.path or parsed.path == "/":
            raise ValueError("URL does not look like a LinkedIn short link.")
        return urlunsplit(("https", "lnkd.in", parsed.path.rstrip("/"), "", ""))

    if host not in {"linkedin.com", "www.linkedin.com"}:
        raise ValueError("URL must be a LinkedIn or lnkd.in URL.")
    if not (parsed.path.startswith("/posts/") or "/feed/update/" in parsed.path):
        raise ValueError("URL does not look like a LinkedIn post URL.")
    return urlunsplit(("https", "www.linkedin.com", parsed.path.rstrip("/"), "", ""))
