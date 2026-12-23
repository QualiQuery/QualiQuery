<p align="center">
  <h1 align="center">QualiQuery</h1>
  <p align="center"><b>One input, every Chinese corporate licence — from 9 government portals.</b></p>
  <p align="center">Type a company name (or a domain) and get a timestamped licence matrix with evidence.</p>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11-blue?style=flat-square" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-0.1x-009688?style=flat-square" alt="FastAPI">
  <img src="https://img.shields.io/badge/Vue-3-42b883?style=flat-square" alt="Vue">
  <img src="https://img.shields.io/badge/MCP-ready-6b4eff?style=flat-square" alt="MCP">
  <img src="https://img.shields.io/badge/version-0.1.1-orange?style=flat-square" alt="Version">
  <img src="https://img.shields.io/badge/installer-26.1%20MiB-orange?style=flat-square" alt="Installer">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey?style=flat-square" alt="License">
</p>

![One-shot lookup: input → wait → results](docs/screenshots/demo.gif)

## What it is

A Chinese company's licences are scattered across **nine government portals**, each with its own
domain, form and CAPTCHA, often split province by province. QualiQuery collapses them into
**one input box → one licence matrix → one evidence chain**.

Covered (as of 2026-12): MIIT ICP filing (site / app / mini-program / quick-app / blacklist),
MIIT telecom licences, CAC algorithm / deep-synthesis / generative-AI / blockchain filings,
MPS cyber-filing, SAMR food production & business licences,
NMPA medical-device operations, customs credit & declaration, MCT online-culture licence,
NRTA radio/TV production licence, CNIPA patent announcements.

## Use it from AI (MCP)

```json
{
  "mcpServers": {
    "qualiquery": { "command": "qualiquery", "args": ["mcp"] }
  }
}
```

Then ask: *"What licences does 北京百度网讯科技有限公司 hold?"* — the model calls `quali_entity`
and gets a structured file (numbers, status, validity) instead of scraped HTML.
Tools: `quali_entity`, `quali_query`, `quali_batch`, `quali_institutions`, `quali_sources`.
See [docs/MCP.md](docs/MCP.md).

## Install

| You are | Pick | What you need |
| --- | --- | --- |
| A user | **Windows installer** — `QualiQuery_0.1.1_x64-setup.exe` (26.11 MiB) | nothing |
| Self-hosting | **Docker** — `docker compose up -d` → `http://127.0.0.1:8000` | Docker |
| A developer | **Source** — `pip install -e . && qualiquery serve` | Python 3.11 / Node 18+ |

The desktop build listens on loopback only and lives in the tray. The Docker image contains the
prebuilt UI and persists data in a named volume; Playwright is **not** included, so the two
three browser-driven channels (NMPA, customs, patents) degrade to "not fetched" with an explicit
reason. The Windows installer also ships no browser; source installs get them with
`pip install -e ".[browser]"`. The desktop app (v0.1.1+) can check for updates under
Settings → Update, falling back to GitHub acceleration mirrors if direct GitHub is unreachable;
see [docs/UPDATE.md](docs/UPDATE.md).

## Honest boundaries

- **Public entry points only.** No login bypass, no signature reversing, no paid CAPTCHA services.
  CAPTCHAs that cannot be solved programmatically are labelled `MANUAL_ONCE` — including the
  7-character telecom code that real humans also fail.
- **`ok: false` ≠ "no licence".** A blocked or timed-out source is reported as such; only
  `records_count: 0` means "queried, found nothing".
- **Coverage is uneven and documented** ([docs/CAPABILITY.md](docs/CAPABILITY.md)):
  the telecom issuance list only contains ministry-level licences, the NRTA roster only covers
  centrally-administered units, food-business search only works for Chongqing entities.
- **Not a legal opinion.** Data comes from public government pages, as of the timestamp shown.

## How it works

12 adapters behind a three-layer model — *agency → query mode → data source* — so one query mode
can be served by several sources (e.g. telecom licence via the MIIT live endpoint **or** the
Chongqing credit portal). Every adapter declares its channel (`lookup` / `index`), CAPTCHA kind
and caveats, and the capability matrix is **generated from those declarations** so the docs
cannot drift from the code.

Anti-bot work in this repo is limited to public, non-authenticated challenges: gap sliders and
AJ-Captcha jigsaw puzzles are solved programmatically (~20 ms), SIL slide is handled by a
page-context session, and the CAC filing API turned out to support `keyword` filtering natively
(no CAPTCHA at all). Where a source needs an account or a behaviour test, we say so.

## Docs

- [docs/CAPABILITY.md](docs/CAPABILITY.md) — capability matrix (agency / mode / source × auto × realtime × CAPTCHA)
- [docs/DESIGN.md](docs/DESIGN.md) — design decisions, including why some CAPTCHAs are not attacked
- [docs/PACKAGING.md](docs/PACKAGING.md) — packaging notes and size ledger (44.6 MiB → 25.6 MiB for v0.1.0; v0.1.1 installer 26.11 MiB)
- [docs/MCP.md](docs/MCP.md) — MCP setup for Claude Desktop / Cursor / Cline
- [docs/FIELD-COVERAGE.md](docs/FIELD-COVERAGE.md) — per-channel field resolution, generated

## Licence

MIT for the code. Data belongs to the original government portals; cite source and fetch time.

> For personal study and technical exchange. No bulk resale, no bypassing authentication.
