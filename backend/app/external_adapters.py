"""Authorized vacancy adapters with declarative field mapping."""

import json
from datetime import UTC, date, datetime
from urllib.parse import quote, urlencode
from xml.etree import ElementTree

from app.integration_http import IntegrationError, json_body
from app.integration_schemas import IntegrationSettings
from app.integration_store import ADZUNA_COUNTRIES
from app.job_adapters import greenhouse, html_text, lever, normalize_url
from app.job_schemas import Posting


def mapped(payload, path):
    value = payload
    for part in path.split("."):
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def short(value):
    return str(value).strip()[:250] if isinstance(value, (str, int)) and value else None


def web_url(value):
    return normalize_url(value) if isinstance(value, str) and value else None


def posted(value):
    if isinstance(value, date):
        return value.date() if isinstance(value, datetime) else value
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, UTC).date()
        if isinstance(value, str):
            return datetime.fromisoformat(value).date()
    except (ValueError, OverflowError, OSError):
        pass
    return None


def form_json(meter, url, method="GET", headers=None, value=None, operation="search"):
    body = json.dumps(value).encode() if value is not None else None
    content = {"Accept": "application/json", **(headers or {})}
    if body:
        content["Content-Type"] = "application/json"
    return json_body(meter.call(operation, url, method, content, body)[0])


def search_args(settings, query, page):
    return {
        settings.query_parameter: query["keywords"],
        settings.country_parameter: (query["country"] or settings.country or "").lower(),
        settings.location_parameter: query["city"] or "",
        settings.page_parameter: page,
    }


def adzuna(meter, settings, secret, query, page):
    country = query["country"] or settings.country
    if country not in ADZUNA_COUNTRIES or (settings.country and settings.country != country):
        return [], False
    parameters = {
        "app_id": secret["application_id"],
        "app_key": secret["secret"],
        "what": query["keywords"],
        "results_per_page": settings.page_size,
    }
    if query["city"]:
        parameters["where"] = query["city"]
        if query["radius_km"]:
            parameters["distance"] = query["radius_km"]
    if query.get("max_age_hours"):
        parameters["max_days_old"] = max(1, (query["max_age_hours"] + 23) // 24)
    payload = form_json(
        meter,
        f"https://api.adzuna.com/v1/api/jobs/{country.lower()}/search/{page}?"
        + urlencode(parameters),
    )
    rows = result_rows(payload, "results")
    return [
        {
            "external_id": row.get("id"),
            "title": row.get("title"),
            "employer": mapped(row, "company.display_name"),
            "location": mapped(row, "location.display_name"),
            "country": country,
            "source_url": row.get("redirect_url"),
            "description": row.get("description"),
            "posted": row.get("created"),
            "salary_min": row.get("salary_min"),
            "salary_max": row.get("salary_max"),
            "employment_type": row.get("contract_time"),
            "publisher": "Adzuna",
        }
        for row in rows
        if isinstance(row, dict)
    ], len(rows) >= settings.page_size


def jooble(meter, settings, secret, query, page):
    if query["country"] and query["country"] != settings.country:
        return [], False
    parameters = {
        "keywords": query["keywords"],
        "location": query["city"] or "",
        "page": str(page),
        "ResultOnPage": str(settings.page_size),
    }
    if query["radius_km"]:
        parameters["radius"] = str(query["radius_km"])
    payload = form_json(
        meter,
        "https://jooble.org/api/" + quote(secret["secret"], safe=""),
        "POST",
        value=parameters,
    )
    rows = result_rows(payload, "jobs")
    return [
        {
            "external_id": row.get("id"),
            "title": row.get("title"),
            "employer": row.get("company"),
            "location": row.get("location"),
            "source_url": row.get("link"),
            "description": row.get("snippet"),
            "employment_type": row.get("type"),
            "publisher": row.get("source") or "Jooble",
        }
        for row in rows
        if isinstance(row, dict)
    ], len(rows) >= settings.page_size


def arbeitnow(meter, settings, secret, query, page):
    payload = form_json(meter, f"https://www.arbeitnow.com/api/job-board-api?page={page}")
    rows = result_rows(payload, "data")
    return [
        {
            "external_id": row.get("slug"),
            "title": row.get("title"),
            "employer": row.get("company_name"),
            "location": row.get("location"),
            "source_url": row.get("url"),
            "description": row.get("description"),
            "posted": row.get("created_at"),
            "work_arrangement": "remote" if row.get("remote") is True else None,
            "employment_type": next(iter(row.get("job_types") or []), None),
            "publisher": "Arbeitnow",
        }
        for row in rows
        if isinstance(row, dict)
    ], bool(mapped(payload, "links.next"))


def employer_board(meter, settings, secret, query, page):
    account = settings.board_account
    provider = meter.row.provider
    if provider == "greenhouse":
        output = form_json(
            meter, f"https://boards-api.greenhouse.io/v1/boards/{account}/jobs?content=true"
        )
        rows, converter, more = result_rows(output, "jobs"), greenhouse, False
    else:
        host = "api.eu.lever.co" if settings.board_region == "eu" else "api.lever.co"
        output = form_json(
            meter,
            f"https://{host}/v0/postings/{account}?"
            + urlencode(
                {
                    "mode": "json",
                    "limit": settings.page_size,
                    "skip": (page - 1) * settings.page_size,
                }
            ),
        )
        rows, converter = result_rows(output, "jobs"), lever
        more = len(rows) >= settings.page_size
    converted = []
    for row in rows:
        try:
            attributes = converter(row, settings)
            converted.append(
                {
                    **attributes,
                    "external_id": row["id"],
                    "employer": settings.company,
                    "country": settings.country,
                    "publisher": names_for_board(provider),
                }
            )
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            continue
    return converted, more


def names_for_board(provider):
    return "Greenhouse" if provider == "greenhouse" else "Lever"


def personio(meter, settings, secret, query, page):
    if page != 1:
        return [], False
    data = meter.call("search", settings.endpoint, headers={"Accept": "application/xml"})[0]
    if b"\x00" in data or b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise IntegrationError("temporarily_unavailable", "Unsafe employer feed XML")
    try:
        root = ElementTree.fromstring(data)
    except ElementTree.ParseError:
        raise IntegrationError("temporarily_unavailable", "Invalid employer feed XML") from None
    if root.tag != "workzag-jobs":
        raise IntegrationError("temporarily_unavailable", "Unexpected employer feed format")
    items = []
    for item in root.findall("position")[:250]:
        identifier = item.findtext("id")
        description = "\n".join(
            html_text(part.findtext("value") or "")
            for part in item.findall("jobDescriptions/jobDescription")
        )
        items.append(
            {
                "external_id": identifier,
                "title": item.findtext("name"),
                "employer": settings.company,
                "location": item.findtext("office"),
                "country": settings.country,
                "description": description,
                "employment_type": item.findtext("employmentType"),
                "posted": item.findtext("createdAt"),
                "publisher": "Personio",
                "source_url": settings.endpoint.split("/xml", 1)[0]
                + "/job/"
                + quote(identifier, safe="")
                if identifier
                else None,
            }
        )
    return items, False


def result_rows(payload, item_path):
    result = payload if isinstance(payload, list) else mapped(payload, item_path)
    if not isinstance(result, list):
        raise IntegrationError("temporarily_unavailable", "Job response has no mapped result list")
    return result[:500]


def map_rows(payload, settings):
    rows = result_rows(payload, settings.mapping.items)
    mapping = settings.mapping
    return [
        {
            "external_id": mapped(row, mapping.id),
            "title": mapped(row, mapping.title),
            "employer": mapped(row, mapping.employer),
            "location": mapped(row, mapping.location),
            "country": mapped(row, mapping.country),
            "source_url": mapped(row, mapping.url),
            "description": mapped(row, mapping.description),
            "requisition": mapped(row, mapping.requisition),
            "application_url": mapped(row, mapping.application_url),
        }
        for row in rows
        if isinstance(row, dict)
    ]


def rest(meter, settings, secret, query, page):
    headers = {"Authorization": f"Bearer {secret['secret']}"} if settings.auth == "bearer" else {}
    output = form_json(
        meter,
        settings.endpoint + "?" + urlencode(search_args(settings, query, page)),
        headers=headers,
    )
    rows = map_rows(output, settings)
    return rows, len(rows) >= settings.page_size


class MCP:
    """Streamable HTTP JSON-RPC. Only configured search/detail tools can be called."""

    def __init__(self, meter, settings, secret):
        self.meter = meter
        self.settings = settings
        self.headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if settings.auth == "bearer":
            self.headers["Authorization"] = f"Bearer {secret['secret']}"
        self.sequence = 0

    def send(self, operation, method, parameters, notification=False):
        self.sequence += 1
        identifier = self.sequence
        envelope = {"jsonrpc": "2.0", "method": method, "params": parameters}
        if not notification:
            envelope["id"] = identifier
        raw, response_headers = self.meter.call(
            operation,
            self.settings.endpoint,
            "POST",
            self.headers,
            json.dumps(envelope).encode(),
            event_id=identifier,
        )
        if notification:
            return {}
        response = json_body(raw)
        if (
            not isinstance(response, dict)
            or response.get("id") != identifier
            or response.get("error")
        ):
            raise IntegrationError(
                "temporarily_unavailable", "MCP server did not return a valid correlated result"
            )
        if not isinstance(response.get("result"), dict):
            raise IntegrationError("temporarily_unavailable", "MCP result is invalid")
        session = next(
            (value for key, value in response_headers.items() if key.lower() == "mcp-session-id"),
            None,
        )
        if session:
            if len(session) > 1024 or any(ord(char) < 33 or ord(char) > 126 for char in session):
                raise IntegrationError(
                    "temporarily_unavailable", "MCP session identifier is invalid"
                )
            self.headers["Mcp-Session-Id"] = session
        return response["result"]

    def connect(self):
        result = self.send(
            "mcp_initialize",
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "CareerPilot", "version": "0.4.1"},
            },
        )
        protocol = result.get("protocolVersion")
        if protocol not in {"2025-03-26", "2025-06-18", "2025-11-25"}:
            raise IntegrationError("unsupported", "Remote MCP protocol version is unsupported")
        self.headers["MCP-Protocol-Version"] = protocol
        self.send("mcp_initialized", "notifications/initialized", {}, notification=True)

    def tools(self):
        output = self.send("mcp_list", "tools/list", {})
        tools = output.get("tools")
        if not isinstance(tools, list):
            raise IntegrationError("temporarily_unavailable", "Invalid MCP tool list")
        return [
            tool
            for tool in tools[:50]
            if isinstance(tool, dict)
            and isinstance(tool.get("name"), str)
            and isinstance(tool.get("inputSchema"), dict)
        ]

    def call(self, name, arguments, tools=None):
        if not name or name not in {self.settings.search_tool, self.settings.detail_tool}:
            raise IntegrationError(
                "authorization_restricted", "Select an authorized discovery tool"
            )
        tools = tools if tools is not None else self.tools()
        schema = next((tool["inputSchema"] for tool in tools if tool["name"] == name), None)
        if not schema or schema.get("type") != "object":
            raise IntegrationError(
                "authorization_restricted", "The saved discovery tool is unavailable"
            )
        properties = schema.get("properties") or {}
        parameters = {key: value for key, value in arguments.items() if key in properties}
        if any(
            key not in parameters or parameters[key] == "" for key in schema.get("required", [])
        ):
            raise IntegrationError(
                "configuration_error", "Saved tool mappings do not satisfy required inputs"
            )
        compatible = {"string": str, "integer": int, "number": (int, float)}
        for key, value in parameters.items():
            kind = properties[key].get("type")
            if kind not in compatible or not isinstance(value, compatible[kind]):
                raise IntegrationError(
                    "configuration_error", "Saved tool mapping has an incompatible input type"
                )
        result = self.send("mcp_tool", "tools/call", {"name": name, "arguments": parameters})
        if result.get("isError"):
            raise IntegrationError("temporarily_unavailable", "Discovery tool returned an error")
        if isinstance(result.get("structuredContent"), dict):
            return result["structuredContent"]
        content = result.get("content")
        if (
            isinstance(content, list)
            and len(content) == 1
            and isinstance(content[0], dict)
            and content[0].get("type") == "text"
        ):
            return json_body(content[0].get("text"))
        raise IntegrationError(
            "temporarily_unavailable", "Discovery tool did not return structured vacancy data"
        )


ADAPTERS = {
    "adzuna": adzuna,
    "jooble": jooble,
    "arbeitnow": arbeitnow,
    "personio": personio,
    "greenhouse": employer_board,
    "lever": employer_board,
    "rest": rest,
}


def normalize_posting(provider, identifier, data, complete=False):
    description = data.get("description")
    plain = html_text(description)[:45000] if isinstance(description, str) and description else None
    substantial = bool(plain and len(plain) >= 300 and len(plain.split()) >= 40)
    return Posting(
        source=provider,
        external_id=short(data.get("external_id")),
        board=str(identifier),
        title=short(data.get("title")),
        employer=short(data.get("employer")),
        location=short(data.get("location")),
        country=short(data.get("country")),
        source_url=web_url(data.get("source_url")),
        application_url=web_url(data.get("application_url")),
        description=plain,
        description_status="complete" if complete and substantial else "partial",
        requisition=short(data.get("requisition")),
        publisher=short(data.get("publisher")) or provider,
        integration_id=identifier,
        posted=posted(data.get("posted")),
        salary_min=data.get("salary_min"),
        salary_max=data.get("salary_max"),
        employment_type=short(data.get("employment_type")),
        work_arrangement=data.get("work_arrangement"),
    )


def pages(meter, row, secret, query):
    settings = IntegrationSettings.model_validate(row.settings)
    if row.provider == "mcp":
        if meter.mcp is None:
            meter.mcp = MCP(meter, settings, secret)
            meter.mcp.connect()
            meter.mcp_tools = meter.mcp.tools()
        mcp, tools = meter.mcp, meter.mcp_tools
    for page in range(1, settings.max_pages + 1):
        if row.provider == "mcp":
            output = mcp.call(settings.search_tool, search_args(settings, query, page), tools)
            raw = map_rows(output, settings)
            more = len(raw) >= settings.page_size
        else:
            raw, more = ADAPTERS[row.provider](meter, settings, secret, query, page)
        page_results = []
        malformed = 0
        for data in raw[:250]:
            try:
                page_results.append(
                    normalize_posting(
                        row.provider,
                        row.id,
                        data,
                        complete=row.provider in {"arbeitnow", "personio", "greenhouse", "lever"},
                    )
                )
            except (ValueError, TypeError):
                malformed += 1
        yield page_results, malformed
        if not more:
            return


def enrich_mcp(meter, posting, settings):
    if not meter.mcp or not settings.detail_tool or not posting.external_id:
        return None
    response = meter.mcp.call(
        settings.detail_tool,
        {settings.detail_id_parameter: posting.external_id},
        meter.mcp_tools,
    )
    items = mapped(response, settings.mapping.items)
    rows = map_rows(response if isinstance(items, list) else [response], settings)
    if len(rows) != 1:
        return None
    data = rows[0]
    if short(data.get("external_id")) != posting.external_id:
        return None
    plain = html_text(data["description"]) if isinstance(data.get("description"), str) else ""
    if len(plain) < 300 or len(plain.split()) < 40:
        return None
    return posting.model_copy(
        update={
            "description": plain[:45000],
            "description_status": "complete",
        }
    )
