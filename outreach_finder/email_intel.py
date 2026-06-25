from __future__ import annotations

import os
import random
import re
import smtplib
import string
import subprocess
import time
from dataclasses import asdict, dataclass

from .parsing import ParsedLead, normalize_domain


EMAIL_RE = re.compile(r"^[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}$", re.I)
ROLE_MAILBOXES = {
    "admin",
    "billing",
    "careers",
    "contact",
    "hello",
    "help",
    "hr",
    "info",
    "jobs",
    "legal",
    "marketing",
    "press",
    "privacy",
    "recruiting",
    "sales",
    "security",
    "support",
    "team",
}
DISPOSABLE_DOMAINS = {
    "10minutemail.com",
    "guerrillamail.com",
    "mailinator.com",
    "tempmail.com",
    "yopmail.com",
}


@dataclass
class DomainSignals:
    domain: str
    has_mx: bool
    mx_hosts: list[str]
    has_a_record: bool
    dns_status: str
    disposable: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CandidateResult:
    email: str
    pattern: str
    score: int
    status: str
    risk: str
    reasons: list[str]
    syntax_valid: bool
    role_address: bool
    smtp_status: str = "not_checked"
    catch_all: str = "not_checked"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["reasons"] = "; ".join(self.reasons)
        return data


@dataclass
class LeadAnalysis:
    primary_email: str
    confidence: int
    status: str
    risk: str
    domain_signals: DomainSignals
    candidates: list[CandidateResult]

    def to_dict(self) -> dict:
        return {
            "primary_email": self.primary_email,
            "confidence": self.confidence,
            "status": self.status,
            "risk": self.risk,
            "domain_signals": self.domain_signals.to_dict(),
            "candidates": [candidate.to_dict() for candidate in self.candidates],
        }


def analyze_lead(lead: ParsedLead, smtp_check: bool = False) -> LeadAnalysis:
    domain = normalize_domain(lead.domain or lead.website or lead.provided_email)
    domain_signals = inspect_domain(domain)
    candidates = generate_candidates(lead, domain)

    allow_smtp = smtp_check and os.getenv("OUTREACH_ENABLE_SMTP") == "1"
    smtp_probe_cache: dict[str, str] = {}
    catch_all = "not_checked"
    if allow_smtp and domain_signals.mx_hosts:
        catch_all = detect_catch_all(domain, domain_signals.mx_hosts, smtp_probe_cache)

    results = [
        score_candidate(candidate, domain_signals, catch_all, smtp_probe_cache, allow_smtp)
        for candidate in candidates
    ]
    results.sort(key=lambda item: item.score, reverse=True)
    primary = results[0] if results else _empty_result()
    return LeadAnalysis(
        primary_email=primary.email,
        confidence=primary.score,
        status=primary.status,
        risk=primary.risk,
        domain_signals=domain_signals,
        candidates=results,
    )


def generate_candidates(lead: ParsedLead, domain: str) -> list[tuple[str, str, int]]:
    first = _slug_name(lead.first_name)
    last = _slug_name(lead.last_name)
    domain = normalize_domain(domain)
    candidates: list[tuple[str, str, int]] = []

    if lead.provided_email:
        provided_domain = normalize_domain(lead.provided_email)
        candidates.append((lead.provided_email.lower(), "provided", 88 if provided_domain == domain else 62))

    if not first or not domain:
        return _dedupe(candidates)

    patterns: list[tuple[str, str, int]] = []
    if last:
        patterns.extend(
            [
                (f"{first}.{last}@{domain}", "first.last", 82),
                (f"{first[0]}{last}@{domain}", "flast", 74),
                (f"{first}{last[0]}@{domain}", "firstl", 66),
                (f"{first}{last}@{domain}", "firstlast", 63),
                (f"{first}_{last}@{domain}", "first_last", 52),
                (f"{first}-{last}@{domain}", "first-last", 48),
                (f"{last}.{first}@{domain}", "last.first", 42),
            ]
        )
    patterns.extend(
        [
            (f"{first}@{domain}", "first", 72),
            (f"{first[0]}@{domain}", "initial", 28),
        ]
    )
    candidates.extend(patterns)
    return _dedupe(candidates)


def inspect_domain(domain: str) -> DomainSignals:
    domain = normalize_domain(domain)
    if not domain:
        return DomainSignals(domain="", has_mx=False, mx_hosts=[], has_a_record=False, dns_status="missing_domain")
    mx_rows = _dig_short("MX", domain)
    mx_hosts = _parse_mx_hosts(mx_rows)
    null_mx = _has_null_mx(mx_rows)
    has_a_record = bool(_dig_short("A", domain) or _dig_short("AAAA", domain))
    disposable = domain in DISPOSABLE_DOMAINS
    if null_mx:
        dns_status = "null_mx"
    elif mx_hosts:
        dns_status = "mx_found"
    elif has_a_record:
        dns_status = "no_mx_a_record_only"
    else:
        dns_status = "no_dns_records"
    return DomainSignals(
        domain=domain,
        has_mx=bool(mx_hosts),
        mx_hosts=mx_hosts,
        has_a_record=has_a_record,
        dns_status=dns_status,
        disposable=disposable,
    )


def score_candidate(
    candidate: tuple[str, str, int],
    domain: DomainSignals,
    catch_all: str,
    smtp_probe_cache: dict[str, str],
    allow_smtp: bool,
) -> CandidateResult:
    email, pattern, base_score = candidate
    email = email.lower().strip()
    syntax_valid = bool(EMAIL_RE.match(email))
    mailbox = email.split("@", 1)[0] if "@" in email else ""
    role = mailbox in ROLE_MAILBOXES
    reasons: list[str] = []
    score = base_score

    if not syntax_valid:
        return CandidateResult(email, pattern, 0, "invalid", "high", ["Invalid email syntax"], False, role)

    reasons.append(f"{pattern} pattern")
    if domain.has_mx:
        score += 8
        reasons.append("Domain has MX records")
    elif domain.dns_status == "null_mx":
        score = min(score, 6)
        reasons.append("Domain publishes Null MX and does not accept email")
    elif domain.has_a_record:
        score -= 16
        reasons.append("No MX record; domain only has web DNS")
    else:
        score -= 42
        reasons.append("No DNS records found")

    if domain.disposable:
        score -= 55
        reasons.append("Disposable domain")
    if role:
        score -= 28
        reasons.append("Role mailbox, not a person address")

    smtp_status = "not_checked"
    if allow_smtp and domain.mx_hosts:
        smtp_status = smtp_probe_cache.get(email) or smtp_verify(email, domain.mx_hosts)
        smtp_probe_cache[email] = smtp_status
        if smtp_status == "accepted":
            score = max(score, 94)
            reasons.append("SMTP recipient accepted")
        elif smtp_status == "rejected":
            score = min(score, 8)
            reasons.append("SMTP recipient rejected")
        elif smtp_status in {"temporary_failure", "blocked", "timeout"}:
            score = min(score, 68)
            reasons.append(f"SMTP inconclusive: {smtp_status.replace('_', ' ')}")

    if catch_all == "accepted":
        score = min(score, 64)
        reasons.append("Catch-all domain risk")

    score = max(0, min(99, score))
    status = _status_from_score(score, smtp_status)
    risk = _risk_from_score(score, role, domain.disposable)
    return CandidateResult(
        email=email,
        pattern=pattern,
        score=score,
        status=status,
        risk=risk,
        reasons=reasons,
        syntax_valid=syntax_valid,
        role_address=role,
        smtp_status=smtp_status,
        catch_all=catch_all,
    )


def detect_catch_all(domain: str, mx_hosts: list[str], cache: dict[str, str]) -> str:
    random_local = "probe-" + "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(16))
    probe = f"{random_local}@{domain}"
    status = smtp_verify(probe, mx_hosts)
    cache[probe] = status
    if status == "accepted":
        return "accepted"
    if status == "rejected":
        return "rejected"
    return "inconclusive"


def smtp_verify(email: str, mx_hosts: list[str], timeout: int = 8) -> str:
    sender = os.getenv("OUTREACH_SMTP_FROM", "verify@example.com")
    for host in mx_hosts[:2]:
        try:
            with smtplib.SMTP(host, 25, timeout=timeout) as smtp:
                smtp.helo("outreach-copilot.local")
                smtp.mail(sender)
                code, _message = smtp.rcpt(email)
                if 200 <= code < 300:
                    return "accepted"
                if 500 <= code < 600:
                    return "rejected"
                return "temporary_failure"
        except TimeoutError:
            return "timeout"
        except OSError:
            time.sleep(0.2)
            continue
        except smtplib.SMTPException:
            return "blocked"
    return "unreachable"


def _dig_mx(domain: str) -> list[str]:
    return _parse_mx_hosts(_dig_short("MX", domain))


def _parse_mx_hosts(rows: list[str]) -> list[str]:
    hosts: list[tuple[int, str]] = []
    for row in rows:
        parts = row.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1] != ".":
            hosts.append((int(parts[0]), parts[1].rstrip(".")))
    hosts.sort()
    return [host for _priority, host in hosts]


def _has_null_mx(rows: list[str]) -> bool:
    for row in rows:
        parts = row.split()
        if len(parts) >= 2 and parts[0] == "0" and parts[1] == ".":
            return True
    return False


def _dig_short(record_type: str, domain: str) -> list[str]:
    if not domain:
        return []
    try:
        result = subprocess.run(
            ["/usr/bin/dig", "+short", record_type, domain],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _slug_name(value: str) -> str:
    value = (value or "").lower()
    value = re.sub(r"[^a-z0-9]+", "", value)
    return value


def _dedupe(candidates: list[tuple[str, str, int]]) -> list[tuple[str, str, int]]:
    seen = set()
    deduped = []
    for email, pattern, score in candidates:
        key = email.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append((key, pattern, score))
    return deduped


def _status_from_score(score: int, smtp_status: str) -> str:
    if smtp_status == "accepted":
        return "verified"
    if smtp_status == "rejected" or score < 20:
        return "invalid"
    if score >= 82:
        return "likely"
    if score >= 55:
        return "risky"
    return "unknown"


def _risk_from_score(score: int, role: bool, disposable: bool) -> str:
    if disposable or score < 35:
        return "high"
    if role or score < 70:
        return "medium"
    return "low"


def _empty_result() -> CandidateResult:
    return CandidateResult(
        email="",
        pattern="none",
        score=0,
        status="needs_data",
        risk="high",
        reasons=["Missing name or domain"],
        syntax_valid=False,
        role_address=False,
    )
