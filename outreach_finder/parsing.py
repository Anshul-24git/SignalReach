from __future__ import annotations

import csv
import io
import re
from dataclasses import asdict, dataclass
from typing import Iterable
from urllib.parse import urlparse


EMAIL_RE = re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.I)
URL_RE = re.compile(
    r"\b(?:https?://)?(?:www\.)?([a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?)+)(?:/[^\s,;]*)?",
    re.I,
)
NAME_LABEL_RE = re.compile(r"\b(?:name|person|contact)\s*[:=\-]\s*([A-Z][A-Za-z'`\-]+(?:\s+[A-Z][A-Za-z'`\-]+){0,3})", re.I)
COMPANY_LABEL_RE = re.compile(r"\b(?:company|org|organization|employer)\s*[:=\-]\s*([^,;\n|]+)", re.I)
TITLE_LABEL_RE = re.compile(r"\b(?:title|role)\s*[:=\-]\s*([^,;\n|]+)", re.I)
AT_COMPANY_RE = re.compile(r"\b(?:at|@|with|from|works at|working at)\s+([A-Z0-9][A-Za-z0-9&.'’+\-\s]{1,80})", re.I)
TITLE_WORDS = (
    "founder",
    "co-founder",
    "ceo",
    "cto",
    "cfo",
    "coo",
    "vp",
    "head",
    "director",
    "manager",
    "lead",
    "engineer",
    "recruiter",
    "talent",
    "growth",
    "sales",
    "marketing",
    "product",
)


@dataclass
class ParsedLead:
    person_name: str = ""
    first_name: str = ""
    last_name: str = ""
    company_name: str = ""
    title: str = ""
    website: str = ""
    domain: str = ""
    source_url: str = ""
    raw_input: str = ""
    provided_email: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def parse_leads(raw_text: str, source_url: str = "") -> list[ParsedLead]:
    text = raw_text.strip()
    if not text:
        return []

    csv_rows = _try_parse_csv(text)
    if csv_rows:
        return [_lead_from_mapping(row, source_url) for row in csv_rows]

    chunks = _split_text_records(text)
    return [_lead_from_text(chunk, source_url) for chunk in chunks if chunk.strip()]


def normalize_domain(value: str) -> str:
    value = (value or "").strip().lower()
    if not value:
        return ""
    if "@" in value and not value.startswith("http"):
        value = value.rsplit("@", 1)[-1]
    if not value.startswith(("http://", "https://")):
        value = "https://" + value
    parsed = urlparse(value)
    host = parsed.netloc or parsed.path.split("/", 1)[0]
    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def domain_to_company(domain: str) -> str:
    if not domain:
        return ""
    label = domain.split(".")[0]
    stop = {"app", "get", "try", "use", "join", "hello", "www"}
    if label in stop and len(domain.split(".")) > 2:
        label = domain.split(".")[1]
    return re.sub(r"[\-_]+", " ", label).title()


def _try_parse_csv(text: str) -> list[dict[str, str]]:
    if "\n" not in text and "," not in text:
        return []
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample)
    except csv.Error:
        return []

    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    if not reader.fieldnames:
        return []

    normalized_headers = [_normalize_header(header) for header in reader.fieldnames]
    known = {"name", "person", "first_name", "last_name", "company", "domain", "website", "url", "title", "email"}
    if len(set(normalized_headers) & known) < 2:
        return []

    rows: list[dict[str, str]] = []
    for row in reader:
        normalized = {_normalize_header(k): (v or "").strip() for k, v in row.items() if k}
        if any(normalized.values()):
            rows.append(normalized)
    return rows


def _lead_from_mapping(row: dict[str, str], source_url: str) -> ParsedLead:
    first = row.get("first_name", "")
    last = row.get("last_name", "")
    name = row.get("name") or row.get("person") or " ".join(part for part in [first, last] if part)
    first_name, last_name = _split_name(name, first, last)
    website = row.get("website") or row.get("url") or ""
    provided_email = row.get("email", "")
    domain = normalize_domain(row.get("domain") or website or provided_email)
    company = row.get("company") or row.get("organization") or row.get("org") or domain_to_company(domain)
    return ParsedLead(
        person_name=name.strip(),
        first_name=first_name,
        last_name=last_name,
        company_name=_clean_company(company),
        title=row.get("title", "") or row.get("role", ""),
        website=website,
        domain=domain,
        source_url=source_url or row.get("source", ""),
        raw_input=", ".join(v for v in row.values() if v),
        provided_email=provided_email,
    )


def _lead_from_text(chunk: str, source_url: str) -> ParsedLead:
    provided_email = _first_match(EMAIL_RE, chunk)
    domains = [normalize_domain(match.group(0)) for match in URL_RE.finditer(chunk)]
    domain = domains[0] if domains else normalize_domain(provided_email)
    website = domains[0] if domains else ""

    name = _extract_labeled(NAME_LABEL_RE, chunk) or _extract_name(chunk)
    first, last = _split_name(name)

    company = _extract_labeled(COMPANY_LABEL_RE, chunk) or _extract_at_company(chunk)
    if not company:
        company = domain_to_company(domain)

    title = _extract_labeled(TITLE_LABEL_RE, chunk) or _extract_title(chunk)
    return ParsedLead(
        person_name=name,
        first_name=first,
        last_name=last,
        company_name=_clean_company(company),
        title=title.strip(),
        website=website,
        domain=domain,
        source_url=source_url,
        raw_input=chunk.strip(),
        provided_email=provided_email,
    )


def _split_text_records(text: str) -> list[str]:
    lines = [line.strip(" -\t") for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        return lines
    if ";" in text:
        return [part.strip() for part in text.split(";") if part.strip()]
    return [text]


def _normalize_header(value: str) -> str:
    value = (value or "").strip().lower()
    value = re.sub(r"[^a-z0-9]+", "_", value).strip("_")
    aliases = {
        "person_name": "name",
        "full_name": "name",
        "company_name": "company",
        "company_website": "website",
        "site": "website",
        "linkedin": "source",
    }
    return aliases.get(value, value)


def _extract_labeled(pattern: re.Pattern[str], text: str) -> str:
    match = pattern.search(text)
    return match.group(1).strip() if match else ""


def _extract_name(text: str) -> str:
    text_without_urls = URL_RE.sub(" ", text)
    text_without_email = EMAIL_RE.sub(" ", text_without_urls)
    left = re.split(r"\b(?:at|@|with|from|works at|working at)\b|[,|;\-–]", text_without_email, maxsplit=1, flags=re.I)[0]
    candidates = re.findall(r"\b[A-Z][A-Za-z'`\-]+(?:\s+[A-Z][A-Za-z'`\-]+){0,3}\b", left)
    if candidates:
        return _clean_name(candidates[0])
    words = [word for word in re.split(r"\s+", left.strip()) if word]
    return _clean_name(" ".join(words[:3]))


def _extract_at_company(text: str) -> str:
    match = AT_COMPANY_RE.search(text)
    if not match:
        return ""
    company = match.group(1)
    company = re.split(r"\b(?:as|for|who|that|website|site|http|www)\b|[,;|]", company, maxsplit=1, flags=re.I)[0]
    return company.strip()


def _extract_title(text: str) -> str:
    lower = text.lower()
    found = [word for word in TITLE_WORDS if re.search(rf"\b{re.escape(word)}\b", lower)]
    if not found:
        return ""
    normalized = []
    for word in found[:3]:
        normalized.append(" ".join(part.capitalize() for part in word.split()))
    return ", ".join(normalized)


def _split_name(name: str, first: str = "", last: str = "") -> tuple[str, str]:
    clean = _clean_name(name)
    parts = [part for part in clean.split() if part]
    first = first.strip() or (parts[0] if parts else "")
    last = last.strip() or (parts[-1] if len(parts) > 1 else "")
    return first, last


def _clean_name(name: str) -> str:
    name = re.sub(r"[^A-Za-z'`\-\s]", " ", name or "")
    name = re.sub(r"\s+", " ", name).strip()
    return " ".join(part[:1].upper() + part[1:] for part in name.split())


def _clean_company(company: str) -> str:
    company = re.sub(r"\s+", " ", company or "").strip(" ,.;|")
    company = re.sub(r"\b(?:inc|llc|ltd|corp)\.?$", lambda m: m.group(0).upper(), company, flags=re.I)
    return company


def _first_match(pattern: re.Pattern[str], text: str) -> str:
    match = pattern.search(text)
    return match.group(0) if match else ""

