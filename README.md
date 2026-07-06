# SignalReach

A local full-stack email finder and verification workbench for early-stage outbound research.

The first version focuses on:

- Parsing messy lead input into structured person/company/domain records.
- Generating likely person email patterns for the company domain.
- Checking syntax, role/disposable risk, domain DNS, and MX records.
- Ranking candidate emails with an explainable confidence score.
- Saving leads locally in SQLite and exporting CSV for later outreach.

It does not send email yet. Future phases can add context gathering, message drafting, campaign sending, suppression handling, and mailbox analytics.

## Privacy and local data

SignalReach stores analyzed leads in a local SQLite database under `data/` when the app runs. That database is ignored by git and should not be committed. Generated browser screenshots, Playwright logs, Python caches, and local runtime artifacts are also ignored.

## Run

```bash
python3 server.py --port 8030
```

Open:

```text
http://127.0.0.1:8030
```

## SMTP probing

The app does DNS/MX checks by default. Direct SMTP mailbox probing is disabled unless both are true:

```bash
OUTREACH_ENABLE_SMTP=1 python3 server.py --port 8030
```

and the request asks for SMTP checks.

Many mail servers block or tarp it SMTP probing, so SMTP results should be treated as an additional signal rather than a guarantee.

## Test

```bash
python3 -m unittest discover -s tests
```
