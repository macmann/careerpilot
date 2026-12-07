"""Documented employer-feed adapters and offline import parsers."""

import http.client
import ipaddress
import json
import re
import socket
import unicodedata
from datetime import UTC, datetime
from email import policy
from email.parser import Parser
from html.parser import HTMLParser
from time import monotonic
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.ai_provider import ProviderError, public_addresses
from app.job_schemas import Board, Posting

CAPABILITIES = {
    "linkedin": {
        "name": "LinkedIn",
        "methods": ["URL", "alert", "pasted JD"],
        "status": "manual import",
        "credential": "Authorized access for automation",
    },
    "indeed": {
        "name": "Indeed",
        "methods": ["URL", "alert", "pasted JD"],
        "status": "manual import",
        "credential": "Authorized access for automation",
    },
    "stepstone": {
        "name": "Stepstone",
        "methods": ["URL", "alert", "pasted JD"],
        "status": "manual import",
        "credential": "Authorized access for automation",
    },
    "greenhouse": {
        "name": "Greenhouse",
        "methods": ["Public Job Board API", "pasted JD"],
        "status": "not configured",
        "credential": "Public board token",
    },
    "lever": {
        "name": "Lever",
        "methods": ["Public Postings API", "pasted JD"],
        "status": "not configured",
        "credential": "Public site identifier",
    },
    "manual": {
        "name": "Manual import",
        "methods": ["URL", "pasted JD"],
        "status": "operational",
        "credential": "None",
    },
}
TRACKING = {"trk", "trackingid", "refid", "gclid", "fbclid", "mc_cid", "mc_eid"}


def normalize_url(value):
    try:
        if any(ord(char) <= 32 for char in value) or "\\" in value:
            raise ValueError
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode()
        if (
            parts.scheme not in {"https", "http"}
            or "." not in host
            or not re.fullmatch(r"[a-z0-9.-]+", host)
            or parts.username is not None
            or parts.password is not None
            or parts.port is not None
            or host.endswith((".localhost", ".local", ".internal"))
        ):
            raise ValueError
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError
        if not re.fullmatch(r"[a-z][a-z0-9-]+", host.rsplit(".", 1)[-1]):
            raise ValueError
        pairs = sorted(
            (key, val)
            for key, val in parse_qsl(parts.query, keep_blank_values=True, max_num_fields=100)
            if not key.lower().startswith("utm_") and key.lower() not in TRACKING
        )
        return urlunsplit((parts.scheme, host, parts.path or "/", urlencode(pairs), parts.fragment))
    except (ValueError, UnicodeError):
        raise ValueError(
            "Use a public HTTP or HTTPS job URL without embedded credentials"
        ) from None


def source_identity(url):
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        match = re.search(r"/jobs/view/(?:[^/]*-)?(\d+)(?:/|$)", parts.path)
        return "linkedin", match[1] if match else None
    if re.fullmatch(r"(?:[a-z0-9-]+\.)*indeed\.(?:com|de|co\.uk|fr|nl|ca)", host):
        return "indeed", dict(parse_qsl(parts.query)).get("jk")
    if host == "stepstone.de" or host.endswith(".stepstone.de"):
        match = re.search(r"--(\d+)-inline\.html", parts.path)
        return "stepstone", match[1] if match else None
    if host in {"jobs.lever.co", "jobs.eu.lever.co"}:
        segments = parts.path.strip("/").split("/")
        return "lever", segments[1] if len(segments) >= 2 else None
    if host in {"job-boards.greenhouse.io", "boards.greenhouse.io", "job-boards.eu.greenhouse.io"}:
        match = re.search(r"/jobs/(\d+)(?:/|$)", parts.path)
        return "greenhouse", match[1] if match else None
    return "manual", None


def source_key(posting):
    if posting.external_id:
        # ATS listing IDs are scoped to a board, including its regional endpoint.
        return f"id:{posting.board or ''}:{posting.external_id}"
    return f"url:{posting.source_url}" if posting.source_url else None


class PlainHTML(HTMLParser):
    blocked = frozenset(
        {"script", "style", "iframe", "template", "noscript", "svg", "nav", "footer", "head"}
    )
    blocks = frozenset(
        {"p", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "section", "div", "tr"}
    )

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = []
        self.parts = []
        self.links = []
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        if tag in self.blocked:
            self.hidden.append(tag)
        if self.hidden:
            return
        if tag in self.blocks:
            self.parts.append("\n")
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.anchor = (href, [])

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if tag in self.blocks:
            self.parts.append("\n")
        if tag == "a" and self.anchor:
            href, text = self.anchor
            self.links.append((href, "".join(text).strip()[:250]))
            self.anchor = None

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)
            if self.anchor:
                self.anchor[1].append(data)

    def text(self):
        return "\n".join(line.strip() for line in "".join(self.parts).splitlines() if line.strip())


def html_text(value):
    parser = PlainHTML()
    parser.feed(value)
    parser.close()
    return parser.text()


class JobPostingHTML(PlainHTML):
    def __init__(self):
        super().__init__()
        self.structured = []
        self.json_fragment = None

    def handle_starttag(self, tag, attrs):
        if tag == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
            self.json_fragment = []
        super().handle_starttag(tag, attrs)

    def handle_data(self, data):
        if self.json_fragment is not None:
            self.json_fragment.append(data)
        super().handle_data(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.json_fragment is not None:
            try:
                self.structured.append(json.loads("".join(self.json_fragment)))
            except (ValueError, RecursionError):
                pass
            self.json_fragment = None
        super().handle_endtag(tag)


def extract_posting_html(content):
    parser = JobPostingHTML()
    parser.feed(content)
    parser.close()
    candidates = list(reversed(parser.structured))
    for _item in range(500):
        if not candidates:
            break
        item = candidates.pop()
        if isinstance(item, list):
            candidates.extend(reversed(item[:100]))
            continue
        if not isinstance(item, dict):
            continue
        if item.get("@type") not in ("JobPosting", ["JobPosting"]):
            if isinstance(item.get("@graph"), list):
                candidates.extend(reversed(item["@graph"][:100]))
            continue
        organization = item.get("hiringOrganization")
        place = item.get("jobLocation")
        if isinstance(place, list):
            place = place[0] if place else None
        address = place.get("address") if isinstance(place, dict) else None
        if not isinstance(address, dict):
            address = {}
        confirmed = {
            "title": item.get("title"),
            "employer": organization.get("name") if isinstance(organization, dict) else None,
            "city": address.get("addressLocality"),
            "country": address.get("addressCountry"),
            "description_language": item.get("inLanguage"),
            "employment_type": item.get("employmentType"),
        }
        confirmed = {
            key: value.strip()[:250]
            for key, value in confirmed.items()
            if isinstance(value, str) and value.strip()
        }
        for field, key in (("posted", "datePosted"), ("expires", "validThrough")):
            value = item.get(key)
            if isinstance(value, str):
                try:
                    confirmed[field] = datetime.fromisoformat(value).date().isoformat()
                except ValueError:
                    pass
        description = item.get("description")
        return confirmed, html_text(description) if isinstance(description, str) else parser.text()
    return {}, parser.text()


def normalized_text(value):
    return " ".join(unicodedata.normalize("NFC", value).split())


def alert_items(content, container, selected):
    received = identifier = None
    if container == "eml":
        message = Parser(policy=policy.default).parsestr(content)
        received = str(message.get("Date", ""))[:100] or None
        identifier = str(message.get("Message-ID", ""))[:250] or None
        body = message.get_body(preferencelist=("html", "plain"))
        if body is None:
            return [], received, identifier
        container = "html" if body.get_content_type() == "text/html" else "text"
        content = str(body.get_content())[:55000]
    parser = PlainHTML()
    if container == "html":
        parser.feed(content)
        parser.close()
        plain = parser.text()
        links = parser.links
    else:
        plain, links = content, []
    links += [(match.rstrip(".,;:)]"), "") for match in re.findall(r"https?://[^\s<>\"]+", plain)]
    found = {}
    for value, label in links:
        try:
            url = normalize_url(value)
        except ValueError:
            continue
        platform, external_id = source_identity(url)
        # Native alerts can contain account management and analytics links alongside jobs.
        path = urlsplit(url).path
        if platform in {"linkedin", "indeed", "stepstone"} and not external_id:
            continue
        if platform == "manual" or (selected and selected != platform):
            continue
        if platform in {"greenhouse", "lever"} and (len(path.split("/")) < 3 or path == "/"):
            continue
        if url not in found:
            found[url] = Posting(
                source=platform, source_url=url, external_id=external_id, title=label or None
            )
        if len(found) >= 50:
            break
    return list(found.values()), received, identifier


class FeedError(Exception):
    pass


def feed_json(host, path, timeout, size):
    deadline = monotonic() + timeout
    connection = http.client.HTTPSConnection(host, timeout=timeout)

    def remaining():
        available = deadline - monotonic()
        if available <= 0:
            raise TimeoutError
        return available

    try:
        addresses = public_addresses(host)

        def connect(_address, timeout, source_address):
            for address in addresses:
                try:
                    return socket.create_connection(
                        (address, 443),
                        min(timeout, remaining()),
                        source_address,
                    )
                except OSError:
                    continue
            raise OSError("No provider address was reachable")

        connection._create_connection = connect
        connection.request("GET", path, headers={"Accept": "application/json"})
        transport = connection.sock
        if transport:
            transport.settimeout(remaining())
        response = connection.getresponse()
        if response.status != 200:
            raise FeedError(f"Feed returned HTTP {response.status}")
        body = bytearray()
        while len(body) <= size:
            limit = remaining()
            if transport:
                transport.settimeout(limit)
            block = response.read1(min(65536, size + 1 - len(body)))
            if not block:
                break
            body.extend(block)
        if len(body) > size:
            raise FeedError("Feed response exceeded the configured size limit")
        return json.loads(body)
    except (
        TimeoutError,
        OSError,
        ValueError,
        UnicodeError,
        RecursionError,
        http.client.HTTPException,
        ProviderError,
    ):
        raise FeedError("Feed connection or response could not be validated") from None
    finally:
        connection.close()


def greenhouse(row, board):
    location = row.get("location") or {}
    return {
        "title": row["title"],
        "source_url": row["absolute_url"],
        "application_url": row["absolute_url"],
        "location": location.get("name"),
        "requisition": str(row["requisition_id"]) if row.get("requisition_id") else None,
        "description": html_text(row.get("content") or "")[:45000] or None,
    }


def lever(row, board):
    metadata = row.get("categories") or {}
    blocks = [row.get("descriptionPlain") or html_text(row.get("description") or "")]
    for section in row.get("lists") or []:
        blocks.extend((section.get("text") or "", html_text(section.get("content") or "")))
    blocks.append(row.get("additionalPlain") or html_text(row.get("additional") or ""))
    milliseconds = row.get("createdAt")
    posted = datetime.fromtimestamp(milliseconds / 1000, UTC).date() if milliseconds else None
    salary = row.get("salaryRange") or {}
    return {
        "title": row["text"],
        "source_url": row["hostedUrl"],
        "application_url": row.get("applyUrl"),
        "location": metadata.get("location"),
        "employment_type": metadata.get("commitment"),
        "work_arrangement": row.get("workplaceType"),
        "posted": posted,
        "salary_min": salary.get("min"),
        "salary_max": salary.get("max"),
        "currency": salary.get("currency"),
        "salary_period": salary.get("interval"),
        "description": "\n\n".join(block for block in blocks if block)[:45000] or None,
    }


def feed_destination(board: Board):
    if board.adapter == "greenhouse":
        return "boards-api.greenhouse.io", f"/v1/boards/{board.account}/jobs?content=true"
    host = "api.eu.lever.co" if board.region == "eu" else "api.lever.co"
    return host, f"/v0/postings/{board.account}?mode=json"


def discover(board, timeout, size, maximum):
    host, path = feed_destination(board)
    raw = feed_json(host, path, timeout, size)
    if board.adapter == "greenhouse":
        raw = raw.get("jobs") if isinstance(raw, dict) else None
    if not isinstance(raw, list):
        raise FeedError("Feed response did not contain a listing array")
    convert = {"greenhouse": greenhouse, "lever": lever}[board.adapter]
    malformed = 0
    results = []
    for row in raw[:maximum]:
        try:
            details = convert(row, board)
            for field in ("source_url", "application_url"):
                if details.get(field):
                    details[field] = normalize_url(details[field])
            results.append(
                Posting(
                    source=board.adapter,
                    ats=board.adapter,
                    country=board.country,
                    employer=board.employer,
                    board=f"{board.region}:{board.account.casefold()}",
                    external_id=str(row["id"]),
                    availability="active",
                    application_method="employer",
                    **details,
                )
            )
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
            malformed += 1
    return results, malformed, len(raw)
