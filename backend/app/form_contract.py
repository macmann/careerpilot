"""Reviewed destination and field vocabulary shared with the isolated renderer."""

import hashlib
import json
from dataclasses import dataclass

ORIGIN = "https://forms.jobrovo.invalid"
MAX_FILE = 3 * 1024**2
MAX_BODY = 9 * 1024**2
MEDIA = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
SCENARIOS = (
    "english",
    "german",
    "bilingual",
    "history",
    "conditional",
    "selector",
    "certificate",
    "salary",
    "authorization",
    "screening",
    "unsupported",
    "login",
    "captcha",
    "redirect",
    "misleading",
    "upload",
    "autosave",
    "injection",
    "egress",
    "ambiguous",
    "declaration",
    "frame",
    "validation",
)


@dataclass(frozen=True)
class Capability:
    provider: str
    steps: int = 0
    read: bool = False
    resources: tuple = ()
    local_fill: bool = False
    attach: bool = False
    synthetic_transfer: bool = False
    authenticate: bool = False
    remote_draft: bool = False
    submit: bool = False
    max_requests: int = 12


REGISTRY = {
    f"{ORIGIN}/apply/{name}": Capability(
        "synthetic",
        2 if name in {"bilingual", "login"} else 1,
        True,
        ("/style.css", "/form.js", *(["/note"] if name == "frame" else [])),
        True,
        True,
        name == "upload",
    )
    for name in SCENARIOS
}


def capabilities(url, provider="external"):
    # Greenhouse, Lever, Personio, direct employers and discovery-only providers have no grants.
    return REGISTRY.get(url, Capability(provider))


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


LABELS = {
    "full_name": ("full name", "vollständiger name", "name as on cv"),
    "first_name": ("first name", "vorname"),
    "last_name": ("last name", "nachname"),
    "email": ("email", "e-mail", "e-mail-adresse", "email address"),
    "phone": ("phone number", "telefonnummer"),
    "city": ("city", "wohnort"),
    "postal_code": ("postal code", "postleitzahl"),
    "country": ("country", "land"),
    "company": ("current employer", "aktueller arbeitgeber"),
    "title": ("current job title", "aktuelle position"),
    "qualification": ("qualification", "abschluss"),
    "institution": ("institution", "hochschule"),
    "skills": ("skills", "kenntnisse"),
    "language": ("german proficiency", "deutschkenntnisse"),
    "cv": ("cv", "lebenslauf", "résumé"),
    "letter": ("cover letter", "anschreiben"),
    "certificate": ("certificate", "certificates", "zeugnisse", "zertifikat"),
    "reference": ("employment reference", "arbeitszeugnis"),
    "salary": (
        "salary expectations (eur gross per year)",
        "gehaltsvorstellung (eur brutto pro jahr)",
    ),
    "authorization": ("work authorization in germany", "arbeitserlaubnis in deutschland"),
    "availability": ("earliest start date", "frühestmöglicher eintrittstermin"),
    "screening": ("why this employer?", "warum dieses unternehmen?"),
    "terms": ("accept binding terms", "marketing consent"),
}
FILES = {"cv", "letter", "certificate", "reference"}
CONSEQUENTIAL = {"authorization", "salary", "availability", "screening", "terms"}
AI_ALIASES = {"contact mailbox": "email", "contact telephone": "phone"}


def purpose(label):
    text = " ".join(label.casefold().split())
    return next((k for k, v in LABELS.items() if text in v), None)
