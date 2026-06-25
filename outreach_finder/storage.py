from __future__ import annotations

import csv
import io
import sqlite3
from pathlib import Path
from typing import Any

from .email_intel import LeadAnalysis
from .parsing import ParsedLead


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_name TEXT NOT NULL DEFAULT '',
    first_name TEXT NOT NULL DEFAULT '',
    last_name TEXT NOT NULL DEFAULT '',
    company_name TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    website TEXT NOT NULL DEFAULT '',
    domain TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    raw_input TEXT NOT NULL DEFAULT '',
    provided_email TEXT NOT NULL DEFAULT '',
    primary_email TEXT NOT NULL DEFAULT '',
    confidence INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'unknown',
    risk TEXT NOT NULL DEFAULT 'medium',
    dns_status TEXT NOT NULL DEFAULT '',
    mx_hosts TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS email_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    pattern TEXT NOT NULL,
    score INTEGER NOT NULL,
    status TEXT NOT NULL,
    risk TEXT NOT NULL,
    reasons TEXT NOT NULL,
    syntax_valid INTEGER NOT NULL,
    role_address INTEGER NOT NULL,
    smtp_status TEXT NOT NULL,
    catch_all TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class Store:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init()

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    def save_analysis(self, lead: ParsedLead, analysis: LeadAnalysis) -> dict[str, Any]:
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO leads (
                    person_name, first_name, last_name, company_name, title, website,
                    domain, source_url, raw_input, provided_email, primary_email,
                    confidence, status, risk, dns_status, mx_hosts
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lead.person_name,
                    lead.first_name,
                    lead.last_name,
                    lead.company_name,
                    lead.title,
                    lead.website,
                    analysis.domain_signals.domain,
                    lead.source_url,
                    lead.raw_input,
                    lead.provided_email,
                    analysis.primary_email,
                    analysis.confidence,
                    analysis.status,
                    analysis.risk,
                    analysis.domain_signals.dns_status,
                    ", ".join(analysis.domain_signals.mx_hosts),
                ),
            )
            lead_id = int(cursor.lastrowid)
            for candidate in analysis.candidates:
                conn.execute(
                    """
                    INSERT INTO email_candidates (
                        lead_id, email, pattern, score, status, risk, reasons,
                        syntax_valid, role_address, smtp_status, catch_all
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lead_id,
                        candidate.email,
                        candidate.pattern,
                        candidate.score,
                        candidate.status,
                        candidate.risk,
                        "; ".join(candidate.reasons),
                        int(candidate.syntax_valid),
                        int(candidate.role_address),
                        candidate.smtp_status,
                        candidate.catch_all,
                    ),
                )
            conn.commit()
        return self.get_lead(lead_id)

    def list_leads(self, status: str = "", query: str = "") -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if query:
            clauses.append("(person_name LIKE ? OR company_name LIKE ? OR domain LIKE ? OR primary_email LIKE ?)")
            like = f"%{query}%"
            params.extend([like, like, like, like])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM leads
                {where}
                ORDER BY created_at DESC, id DESC
                LIMIT 500
                """,
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def get_lead(self, lead_id: int) -> dict[str, Any]:
        with self.connect() as conn:
            lead = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
            if not lead:
                return {}
            candidates = conn.execute(
                "SELECT * FROM email_candidates WHERE lead_id = ? ORDER BY score DESC, id ASC",
                (lead_id,),
            ).fetchall()
        data = dict(lead)
        data["candidates"] = [dict(row) for row in candidates]
        return data

    def summary(self) -> dict[str, Any]:
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
            likely = conn.execute("SELECT COUNT(*) FROM leads WHERE status IN ('verified', 'likely')").fetchone()[0]
            risky = conn.execute("SELECT COUNT(*) FROM leads WHERE status = 'risky'").fetchone()[0]
            invalid = conn.execute("SELECT COUNT(*) FROM leads WHERE status = 'invalid'").fetchone()[0]
            avg_conf = conn.execute("SELECT COALESCE(ROUND(AVG(confidence)), 0) FROM leads").fetchone()[0]
            latest = conn.execute(
                "SELECT created_at FROM leads ORDER BY created_at DESC, id DESC LIMIT 1"
            ).fetchone()
        return {
            "total": total,
            "likely": likely,
            "risky": risky,
            "invalid": invalid,
            "average_confidence": int(avg_conf or 0),
            "latest_import": latest[0] if latest else "",
        }

    def export_csv(self) -> str:
        rows = self.list_leads()
        output = io.StringIO()
        fieldnames = [
            "person_name",
            "company_name",
            "title",
            "domain",
            "primary_email",
            "confidence",
            "status",
            "risk",
            "source_url",
            "dns_status",
            "mx_hosts",
            "created_at",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})
        return output.getvalue()

    def clear(self) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM leads")
            conn.commit()

