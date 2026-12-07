"""Versioned candidate search geography and deterministic conservative location checks."""

import json
from pathlib import Path

from app.candidate import snapshot
from app.integration_schemas import Geography

DOMAIN = "locations"
COUNTRIES = json.loads(Path(__file__).with_name("countries.json").read_text())
CITIES = {
    "DE": (
        "Berlin",
        "Hamburg",
        "München",
        "Köln",
        "Frankfurt am Main",
        "Stuttgart",
        "Düsseldorf",
        "Leipzig",
        "Potsdam",
    ),
    "GB": ("London", "Manchester", "Birmingham", "Leeds", "Edinburgh"),
    "SG": ("Singapore",),
    "MM": ("Yangon", "Mandalay", "Naypyidaw"),
    "FR": ("Paris", "Lyon", "Marseille"),
    "NL": ("Amsterdam", "Rotterdam", "Utrecht"),
    "US": ("New York", "San Francisco", "Chicago", "Austin", "Seattle"),
    "CA": ("Toronto", "Vancouver", "Montréal"),
}


def locations(db, owner):
    revision = snapshot(db, owner, DOMAIN)
    return Geography.model_validate(revision.value) if revision else Geography()


def search_plan(searches, geography, limit):
    fallback = [{"keywords": "", "country": None, "location": None, "max_age_hours": None}]
    output = []
    for query in searches or fallback:
        requested = (query.get("country") or "").upper() or None
        if not geography.targets or query.get("location"):
            output.append(
                {**query, "country": requested, "city": query.get("location"), "radius_km": 0}
            )
            continue
        for target in geography.targets:
            if requested and requested != target.country:
                continue
            if target.nationwide:
                output.append({**query, "country": target.country, "city": None, "radius_km": 0})
            else:
                output.extend(
                    {
                        **query,
                        "country": target.country,
                        "city": city.name,
                        "radius_km": city.radius_km,
                    }
                    for city in target.cities
                )
    return output[:limit]


def geographic_gate(details, settings):
    if not settings.targets and not settings.work_arrangements:
        return "pass"
    arrangement = str(details.get("work_arrangement") or "").casefold().replace("-", "")
    if settings.work_arrangements and not arrangement:
        return "review"
    if settings.work_arrangements and arrangement not in settings.work_arrangements:
        return "fail"
    if arrangement == "remote":
        scope = details.get("remote_scope")
        if settings.remote_scope == "any":
            return "pass"
        if scope == "worldwide":
            return "pass"
        if not scope or scope == "unknown":
            return "review"
        if settings.remote_scope == "worldwide":
            return "fail"
    if not settings.targets:
        return "pass"
    country = str(details.get("country") or "").upper()
    if not country:
        return "review"
    matched = [item for item in settings.targets if item.country == country]
    if not matched:
        return "review" if settings.willing_to_relocate else "fail"
    if any(item.nationwide for item in matched):
        return "pass"
    city = (
        str(details.get("city") or str(details.get("location") or "").split(",")[0])
        .strip()
        .casefold()
    )
    if not city:
        return "review"
    if any(city == town.name.casefold() for item in matched for town in item.cities):
        return "pass"
    return "review" if any(town.radius_km for item in matched for town in item.cities) else "fail"
