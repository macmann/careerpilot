"""Pure evidence, scoring and eligibility rules."""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from app.assessment_schemas import ProfessionalOutput
from app.candidate import hard_filter_gate, language_gate, language_interpretation, threshold_gate
from app.candidate_schemas import Jobs, LanguagePolicy, Weights
from app.job_adapters import normalized_text


class EvidenceError(ValueError):
    pass


def evidence_requirements(values, jd, prefix, *, human_correction=False):
    source = normalized_text(jd)
    found = []
    for index, item in enumerate(values, 1):
        if normalized_text(item.evidence) not in source:
            raise EvidenceError(
                "An extracted requirement did not quote the selected job description"
            )
        if prefix == "L" and not human_correction:
            language = language_key(item.language)
            quoted = normalized_text(item.evidence).casefold()
            aliases = {
                item.language.casefold(),
                *(word for word, code in LANGUAGE_ALIASES.items() if code == language),
            }
            if not any(alias in quoted for alias in aliases):
                raise EvidenceError("The quoted excerpt does not name this language")
            if (
                language in {"de", "en", "fr"}
                and item.code
                and language_key(item.language, item.code) != language
            ):
                raise EvidenceError("Language code and quoted language disagree")
            if item.level in CEFR[1:] and not re.search(
                r"\b" + item.level + r"\b", quoted, re.IGNORECASE
            ):
                raise EvidenceError("Use a CEFR level only when explicitly quoted")
            if item.necessity == "mandatory" and re.search(
                r"\b(optional|preferred|not required|von vorteil|wünschenswert)\b", quoted
            ):
                raise EvidenceError("Optional language evidence cannot establish a mandatory gate")
        if item.necessity == "alternative" and not item.group:
            raise EvidenceError("An alternative requirement lacked a group")
        found.append({"id": f"{prefix}{index}", **item.model_dump(mode="json")})
    return found


MATCH_POINTS = {"matched": 100, "partial": 50, "transferable": 75, "unmet": 0, "insufficient": 0}
FACT_FIELDS = {
    "employment": {
        "industry",
        "company",
        "title",
        "country",
        "start",
        "end",
        "current",
        "responsibilities",
        "achievements",
        "skills",
        "projects",
    },
    "education": {"qualification", "field", "status", "recognition"},
    "certifications": {"name", "issuer", "status", "expires"},
    "skills": {"name", "category", "proficiency", "years"},
    "projects": {
        "industry",
        "start",
        "end",
        "current",
        "name",
        "role",
        "description",
        "responsibilities",
        "outcomes",
        "metrics",
        "skills",
    },
    "achievements": {
        "name",
        "role",
        "description",
        "responsibilities",
        "outcomes",
        "metrics",
        "skills",
    },
}
CATEGORY_FACTS = {
    "experience": {"employment", "projects", "achievements", "skills"},
    "skills": {"employment", "projects", "achievements", "skills", "certifications", "education"},
    "responsibilities": {"employment", "projects", "achievements"},
    "education": {"education", "certifications"},
    "industry": {"employment", "projects", "achievements"},
}


def relevant_months(description, supported):
    """Lower bound for explicitly scoped work. Never add undated declarations to intervals."""
    periods = set()
    declared = 0
    today = date.today()
    now = today.year * 12 + today.month

    def terms(text):
        return set(re.findall(r"\w+", re.sub(r"\bmanagement\b", "manager", text.casefold()))) - {
            "of",
            "in",
            "experience",
            "years",
            "with",
            "and",
            "the",
            "for",
        }

    for fact in supported:
        value = fact["value"]
        if fact["section"] == "skills":
            if re.search(
                r"(?<!\w)" + re.escape(value["name"].casefold()) + r"(?!\w)", description.casefold()
            ):
                declared = max(declared, int((value.get("years") or 0) * 12))
            continue
        if fact["section"] not in {"employment", "projects"} or not value.get("start"):
            continue
        role = terms(value.get("title") or value.get("role") or "")
        work = value.get("responsibilities") or value.get("description") or ""
        focus = terms(description) - {word for word in terms(description) if word.isdigit()}
        # Require corroboration beyond the title. A one-off bullet is not a tenure.
        if (
            not focus
            or not focus <= terms(work)
            or not (
                focus <= role
                or any(
                    focus <= terms(sentence)
                    and re.search(
                        r"\b(throughout|durchgehend|gesamte[nr]?)\b", sentence, re.IGNORECASE
                    )
                    for sentence in re.split(r"[.\n;]", work)
                )
            )
        ):
            continue

        def month(raw, latest):
            parts = list(map(int, raw.split("-")))
            return 12 * parts[0] + (parts[1] if len(parts) > 1 else (12 if latest else 1))

        if not value.get("current") and not value.get("end"):
            continue
        start = month(value["start"], True) + int(
            len(value["start"]) > 7 and value["start"][-2:] != "01"
        )
        end = now if value.get("current") else month(value["end"], False)
        periods.update(range(start, min(end, now)))
    return max(declared, len(periods))


def importance(req):
    if req["necessity"] == "optional":
        return 0 if req.get("importance") == "context" else 1
    if req["necessity"] == "preferred":
        return 2
    return 6 if req.get("importance") == "important" and req["necessity"] == "unclear" else 8


def match_results(data: ProfessionalOutput, requirements, candidate_facts):
    required = {item["id"]: item for item in requirements}
    inventory = {item["id"]: item for item in candidate_facts}
    matches = {}
    for match in data.matches:
        requirement = required.get(match.requirement_id)
        if not requirement or match.requirement_id in matches:
            raise EvidenceError(
                "Professional assessment references an unknown or duplicate requirement"
            )
        supported = [inventory.get(str(identifier)) for identifier in match.candidate_ids]
        if any(
            not fact or fact["section"] not in CATEGORY_FACTS[requirement["category"]]
            for fact in supported
        ):
            raise EvidenceError(
                "Professional assessment references unverified or unrelated candidate evidence"
            )
        if MATCH_POINTS[match.status] and not supported:
            raise EvidenceError(
                "Professional credit requires references to verified candidate facts"
            )
        status = match.status
        years = requirement.get("minimum_years")
        months = relevant_months(requirement["description"], supported) if years else None
        if years and status in {"matched", "transferable"} and months < years * 12:
            status = "partial" if months else "insufficient"
        if not importance(requirement):
            status = "not_applicable"
        matches[match.requirement_id] = {
            **match.model_dump(mode="json"),
            "status": status,
            "verified_months": months,
            "requirement": requirement,
        }
    if matches.keys() != required.keys():
        raise EvidenceError("Professional assessment omitted one or more extracted requirements")
    categories = {}
    applicable = {item["category"] for item in requirements}
    for item in data.categories:
        if item.category in categories or item.category not in applicable:
            raise EvidenceError("Professional assessment returned an invalid category assessment")
        grouped = {}
        for match in matches.values():
            req = match["requirement"]
            weight = importance(req)
            if req["category"] != item.category or not weight:
                continue
            key = (
                ("alternative", req["group"])
                if req["group"] and req["necessity"] == "alternative"
                else (
                    "competency",
                    normalized_text(req.get("competency") or req["description"]).casefold(),
                )
            )
            points = MATCH_POINTS[match["status"]]
            if key in grouped:
                previous, prior_weight = grouped[key]
                points = (max if key[0] == "alternative" else min)(points, previous)
                weight = max(weight, prior_weight)
            grouped[key] = (points, weight)
        core = sum(w for _, w in grouped.values() if w >= 6)
        extras = sum(w for _, w in grouped.values() if w < 6)
        scale = min(1, core / (4 * extras)) if extras and core else 1
        total = sum(p * w * (1 if w >= 6 else scale) for p, w in grouped.values())
        score = round(total / (core + extras * scale)) if grouped else None
        categories[item.category] = {
            "score": min(item.score, score)
            if score is not None and len(grouped) == 1 and core and not extras
            else score,
            "core": bool(core),
            "competencies": len(grouped),
            "explanation": item.explanation,
        }
    if categories.keys() != applicable:
        raise EvidenceError("Professional assessment omitted an applicable category")
    return {
        "categories": {k: v for k, v in categories.items() if v["score"] is not None},
        "matches": list(matches.values()),
    }


def weighted_score(categories, weights: Weights):
    values = weights.model_dump()
    core = sum(values[k] for k, v in categories.items() if v.get("core", True))
    extras = sum(values[k] for k, v in categories.items() if not v.get("core", True))
    if core and extras * 4 > core:
        for k, v in categories.items():
            values[k] *= 4 * extras if v.get("core", True) else core
    denominator = sum(values[name] for name in categories)
    if not denominator:
        return None, {}
    effective = {name: round(values[name] * 100 / denominator, 2) for name in categories}
    numerator = sum(values[name] * result["score"] for name, result in categories.items())
    score = int((Decimal(numerator) / Decimal(denominator)).quantize(Decimal(1), ROUND_HALF_UP))
    return score, effective


LANGUAGE_ALIASES = {
    "german": "de",
    "deutsch": "de",
    "deu": "de",
    "ger": "de",
    "english": "en",
    "englisch": "en",
    "eng": "en",
    "french": "fr",
    "französisch": "fr",
    "fra": "fr",
    "fre": "fr",
}
CEFR = ("none", "A1", "A2", "B1", "B2", "C1", "C2")


def language_key(name, code=None):
    value = (code or name).casefold().split("-", 1)[0].strip()
    return LANGUAGE_ALIASES.get(value, value)


def ambiguity(policy):
    return "fail" if policy.ambiguous == "fail" else "review"


def mandatory_groups(rows):
    groups = {}
    for item in rows:
        if item["necessity"] not in {"preferred", "optional"}:
            groups.setdefault(item["group"] or item["id"], []).append(item["result"])
    return groups


def group_decision(groups):
    choices = [
        "pass" if "pass" in results else "review" if "review" in results else "fail"
        for results in groups.values()
    ]
    return "fail" if "fail" in choices else "review" if "review" in choices else "pass"


def language_item(requirement, verified, policy):
    if requirement["necessity"] in {"optional", "preferred"}:
        return "optional"
    if requirement["condition"] or requirement["necessity"] == "unclear":
        return ambiguity(policy)
    key = language_key(requirement["language"], requirement["code"])
    wording = requirement["evidence"].casefold()
    if key == "de" and any(
        phrase in wording
        for phrase in (
            "keine deutschkenntnisse erforderlich",
            "deutschkenntnisse von vorteil",
        )
    ):
        return "pass"
    exact = re.findall(r"\b[ABC][12]\b", requirement["evidence"], flags=re.IGNORECASE)
    level = requirement["level"]
    lower, upper = requirement["lower"], requirement["upper"]
    if len({value.upper() for value in exact}) == 1:
        level = exact[0].upper()
    elif len({value.upper() for value in exact}) > 1:
        return ambiguity(policy)
    mapped = language_interpretation(requirement["evidence"], policy)
    if not exact and not mapped["uncertain"] and mapped["level"] != "unknown":
        level = mapped["level"]
    elif not exact and key == "de" and not requirement.get("human_reviewed"):
        for phrase, limits in (
            ("sehr gute deutsch", ("B2", "C1")),
            ("gute deutsch", ("B1", "B2")),
            ("grundkenntnisse", ("A1", "A2")),
            ("verhandlungssicher", ("C1", "C2")),
            ("fließend", ("B2", "C1")),
        ):
            if phrase in wording:
                lower, upper = limits
                level = None
                break
    if requirement["interpretation"] in {"ambiguous", "unknown"} and not (level or lower):
        return ambiguity(policy)
    matches = [
        item["level"] for item in verified if key == language_key(item["name"], item.get("code"))
    ]
    if not matches:
        return "fail"

    def compare(proficiency):
        if proficiency == "unknown":
            return "fail" if policy.missing_evidence == "fail" else "review"
        if lower and upper and not level and proficiency in CEFR:
            if CEFR.index(proficiency) < CEFR.index(lower):
                return "fail"
            return "pass" if CEFR.index(proficiency) >= CEFR.index(upper) else ambiguity(policy)
        if not level:
            return ambiguity(policy)
        return language_gate(proficiency, level, True, policy).replace("unknown", "review")

    return group_decision({key: [compare(value) for value in matches]})


def language_result(requirements, verified, policy: LanguagePolicy):
    rows = [{**item, "result": language_item(item, verified, policy)} for item in requirements]
    return {"status": group_decision(mandatory_groups(rows)), "requirements": rows}


def normalized(value):
    return normalized_text(str(value or "")).casefold()


def additional_item(item, details, candidate_facts):
    category = item["category"]
    if item["condition"] or item["necessity"] == "unclear" or item["interpretation"] != "explicit":
        return "review"
    if category == "authorization":
        country = normalized(item["value"] or details.get("country"))
        entries = [
            fact["value"]
            for fact in candidate_facts
            if fact["section"] == "work-authorization"
            and normalized(fact["value"].get("country")) == country
            and country
        ]
        if not entries:
            return "review"
        outcomes = []
        for entry in entries:
            expiry = entry.get("expires")
            date_key = date.today().isoformat()
            if expiry and expiry < date_key[: len(expiry)]:
                outcomes.append("fail")
            elif expiry and expiry == date_key[: len(expiry)]:
                outcomes.append("review")
            elif entry["status"] == "authorized" and not entry.get("sponsorship_required"):
                outcomes.append("pass")
            elif entry["status"] == "sponsorship" or entry.get("sponsorship_required"):
                outcomes.append("fail" if item["sponsorship_available"] is False else "review")
            else:
                outcomes.append("review")
        return outcomes[0] if len(set(outcomes)) == 1 else "review"
    if category in {"education", "certification", "license"} and item["value"]:
        section = "education" if category == "education" else "certifications"
        field = "qualification" if category == "education" else "name"
        candidates = [
            fact["value"]
            for fact in candidate_facts
            if fact["section"] == section
            and normalized(fact["value"].get(field)) == normalized(item["value"])
        ]
        for fact in candidates:
            expiry = fact.get("expires")
            current = date.today().isoformat()
            if normalized(fact.get("status")) in {"completed", "active", "awarded"} and (
                not expiry or expiry > current[: len(expiry)]
            ):
                return "pass"
        return (
            "fail"
            if candidates and all(fact.get("status") == "expired" for fact in candidates)
            else "review"
        )
    if category == "salary":
        # Salary metadata is evaluated only against an explicitly mandatory candidate rule.
        return "pass"
    if category in {"location", "employment_type"} and item["value"]:
        places = (
            (details.get("city"), details.get("country"), details.get("location"))
            if category == "location"
            else (details.get("employment_type"),)
        )
        if normalized(item["value"]) in {normalized(value) for value in places if value}:
            return "pass"
    return "review"


def additional_result(requirements, details, candidate_facts, preferences: Jobs):
    rows = []
    for item in requirements:
        outcome = (
            "optional"
            if item["necessity"] in {"preferred", "optional"}
            else additional_item(
                item,
                details,
                candidate_facts,
            )
        )
        rows.append({**item, "result": outcome})
    attrs = {
        field: {str(value)}
        for field, value in details.items()
        if isinstance(value, (str, int, float)) and value
    }
    rules = [item for item in preferences.rules if item.field not in {"salary", "minimum_salary"}]
    outcome = hard_filter_gate(attrs, preferences.model_copy(update={"rules": rules}))
    if (
        outcome == "pass"
        and preferences.unknown_filter == "pass"
        and any(
            item.field not in attrs and item.policy in {"mandatory", "excluded"} for item in rules
        )
    ):
        outcome = "review"
    rows.append(
        {
            "id": "candidate-filters",
            "group": None,
            "necessity": "mandatory",
            "description": "Candidate hard filters",
            "result": outcome,
        }
    )
    if any(
        rule.field in {"salary", "minimum_salary"} and rule.policy == "mandatory"
        for rule in preferences.rules
    ):
        low, high = details.get("salary_min"), details.get("salary_max")
        period = {"annual": "year", "monthly": "month", "hourly": "hour"}.get(
            details.get("salary_period"), details.get("salary_period")
        )
        if (
            preferences.minimum_salary is None
            or not preferences.currency
            or preferences.currency != details.get("currency")
            or period != preferences.salary_period
            or preferences.salary_basis != "gross"
            or (low is None and high is None)
        ):
            salary = "fail" if preferences.unknown_salary == "fail" else "review"
        elif high is not None and high < preferences.minimum_salary:
            salary = "fail"
        elif low is not None and low >= preferences.minimum_salary:
            salary = "pass"
        else:
            salary = "review"
        rows.append(
            {
                "id": "candidate-salary",
                "group": None,
                "necessity": "mandatory",
                "description": "Candidate mandatory minimum salary",
                "result": salary,
            }
        )
    return {"status": group_decision(mandatory_groups(rows)), "requirements": rows}


def decide(score, threshold, language, additional, uncertainty=False):
    professional = threshold_gate(score, threshold)
    reasons = []
    if professional == "fail":
        reasons.append("skipped_low_match")
    if language["status"] == "fail":
        reasons.append("skipped_language")
    if additional["status"] == "fail":
        reasons.append("skipped_mandatory_requirement")
    if (
        professional == "review"
        or language["status"] == "review"
        or additional["status"] == "review"
        or uncertainty
    ):
        reasons.append("requires_review")
    return {
        "outcome": reasons[0] if reasons else "qualified",
        "reasons": reasons,
        "score": score,
        "threshold": threshold,
        "professional_gate": professional,
        "language": language,
        "additional": additional,
    }
