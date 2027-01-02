# QualiQuery

[简体中文](README.md) · **English**

Check public filings and licences for a company in mainland China by legal name, domain or Unified Social Credit Code (USCC). Each report shows **who owns a record, what supports its status and which checks failed**.

[Try the live demo](https://qualiquery.github.io/QualiQuery/?lang=en) · [Windows x64 · 0.1.7](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery_0.1.7_x64-setup.exe) · [19-second video](docs/screenshots/demo-en.mp4) · [Try the offline report](#try-the-offline-report) · [Connect an AI client](#connect-an-ai-client) · [Coverage](docs/CAPABILITY.md)

<!-- mcp-name: io.github.QualiQuery/qualiquery -->

[![CI](https://github.com/QualiQuery/QualiQuery/actions/workflows/ci.yml/badge.svg)](https://github.com/QualiQuery/QualiQuery/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/qualiquery)](https://pypi.org/project/qualiquery/)
[![MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Give your AI assistant access to public filings over MCP.** Paste this into a local coding assistant, or [choose another client](docs/MCP.md#clients).

> Follow https://github.com/QualiQuery/QualiQuery/blob/v0.1.7/docs/MCP.md to install QualiQuery 0.1.7 for Codex. Run the offline diagnostic and preview the changes first. In a new session, call quali_demo and explain why only one record counts as valid. Use quali_plan to preview algorithm and generative AI filings for example.com. Stop before looking up any real company.

[![Add to Cursor](https://img.shields.io/badge/Cursor-Add%20MCP-blue?style=flat-square)](https://cursor.com/en/install-mcp?name=qualiquery&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJxdWFsaXF1ZXJ5W21jcF09PTAuMS43IiwicXVhbGlxdWVyeSIsIm1jcCJdfQ%3D%3D)
[![Install in VS Code](https://img.shields.io/badge/VS%20Code-Install%20MCP-007ACC?style=flat-square)](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522qualiquery%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522--from%2522%252C%2522qualiquery%255Bmcp%255D%253D%253D0.1.7%2522%252C%2522qualiquery%2522%252C%2522mcp%2522%255D%257D)

These buttons require `uv` and start the server locally without installing the Skill. See [setup for nine clients, skills, verification and removal](docs/MCP.md) or the [official MCP Registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.QualiQuery%2Fqualiquery).

With [uv](https://docs.astral.sh/uv/), run this check without changing your client settings. The first run downloads dependencies. The diagnostic uses fictional data.

```bash
uvx --from "qualiquery[mcp]==0.1.7" qualiquery mcp-doctor --json
```

![Fictional company report. The algorithm filing has evidence of validity. The AI product matches by name but belongs to another company.](docs/screenshots/report-en.png)

## Try the offline report

Select the review filter and expand the generative AI filing. The product includes “Qinglan” in its name, but the filing lists a different company. The report excludes it from the verified count.

[Download the standalone demo](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery-demo.html) and open the file in a browser. Alternatively, build it from the repository root using Node.js 22 and pnpm 9.

```bash
pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web demo:build
```

Open `apps/web/dist-demo/index.html` and select English. Expand the evidence, download Markdown or print to PDF. All data is fictional. The demo works offline. The main application and most source records are in Chinese.

## Windows desktop

[Download installer](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery_0.1.7_x64-setup.exe) · [Release notes and verification](docs/RELEASE-NOTES-0.1.7.md) · [All releases](https://github.com/QualiQuery/QualiQuery/releases)

The **0.1.7 release** includes its Python runtime. Enter a company's full Chinese name to see results grouped by agency. Use the quick lookup for a single website filing or the console for batch jobs.

The installer lacks an Authenticode signature, so Windows may show an unknown publisher. [Verify the download with GitHub CLI or SHA256](docs/CODE-SIGNING.md#verify-a-download). The `.exe.sig` file is for [in-app updates](docs/UPDATE.md).

If the native window fails to start, run `.\qualiquery-server.exe --browser auto` from the installation directory. Enter `q` to stop the local server.

**Windows portable preview (0.1.7).** [Download the ZIP](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery-0.1.7-portable-windows-x64.zip), verify its [checksum](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/SHA256SUMS-portable.txt), extract the entire archive and launch `QualiQuery.exe`. It opens a browser on localhost. Type `q` and press Enter in the console to stop it. The preview has no Authenticode signature. It includes XLSX support for the broadcasting directory and has no automatic updater. Keep the adjacent `portable-data` directory private.

## Connect an AI client

**For a manual setup**, use a Python 3.11+ virtual environment. Run the diagnostic and preview the changes. Only the last command writes the configuration and skill.

```bash
python -m pip install "qualiquery[mcp]==0.1.7"
qualiquery mcp-doctor --json
qualiquery mcp-install --client codex --dry-run
qualiquery mcp-install --client codex
```

Open a new session and ask “Call `quali_institutions` to list the algorithm and generative AI filing category IDs without looking up a company.” Check the tool log for `algorithm` and `genai`. The client starts the stdio process automatically. You can leave the web server off. DeepSeek Harness defaults to `http://127.0.0.1:16182/mcp` and needs the local service running.

**For a real check**, replace the bracketed text with a registered Chinese company name. The relevant public sources may receive the search term.

> Use QualiQuery to check only algorithm and generative AI filings for [full Chinese company name]. List the registered owner, source and observation time. Separate product-name matches with uncertain ownership, incomplete results and failed checks.

**Try the tools offline.** Ask the assistant to call `quali_demo()` and explain why only one fictional record counts as valid. Then [preview the scope](docs/MCP.md#development) with `quali_plan`.

## Run locally

**Install from PyPI** in a Python 3.11+ virtual environment. The following command includes the Web UI, MCP and XLSX support.

```bash
python -m pip install "qualiquery[mcp,xlsx]==0.1.7"
qualiquery serve
```

**From source.** In the repository root, use a Python 3.11+ virtual environment, Node.js 22 and pnpm 9.

```bash
python -m pip install -e ".[mcp,xlsx]"
pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web build
qualiquery serve
```

Open [company lookup](http://127.0.0.1:8000/entity) or the [English demo](http://127.0.0.1:8000/demo?lang=en). For Docker, run `docker compose up -d --build`. Compose binds port 8000 to loopback and stores data in the `qualiquery-data` volume. Keep unauthenticated services private.

| Local API | Result |
| --- | --- |
| `GET /api/entity/plan?value=Example&categories=algorithm&categories=genai` | Preview the input type, planned tasks and skipped checks without contacting any source |
| `POST /api/entity` | Send `{"value":"企业全称","categories":["algorithm","genai"],"format":"md"}` with a real legal name to get JSON and Markdown in one response |
| `GET /api/entity/history/{history_id}` | Replay a saved report without another upstream query |
| `GET /api/entity/history/{history_id}/comparisons` | List up to 24 other snapshots matching the query, resolved company and scope |
| `GET /api/entity/history/{history_id}/evidence/{channel_id}/{index}` | Retrieve saved fields by zero-based row index within a channel. Returns 404 for missing or damaged evidence |

Select algorithm and generative AI filings under **查询范围** to limit a search to those categories. Expand **查看机构与来源** to preview the agencies before submitting. Omit `categories` in the API to check all applicable categories. A domain lookup first checks the ICP operator.

Examples and legacy shared links prefill the form. Submitting it sends the search term to applicable sources.

- **Share a report.** Choose **导出离线网页** to save one printable HTML file. It includes company names, licence numbers, evidence summaries and gaps. Raw responses stay local. Check the contents before sharing.
- **Compare records.** With history enabled, choose a baseline in **主体档案**. Changes to individual licence numbers remain visible even if totals match. Incomplete checks, uncertain ownership and stale indexes are flagged separately.
- **Verify the evidence.** Open **证据** to inspect saved fields after a local integrity check. The roster date, collection time and report date can differ. Deleting a history entry removes its report. Extracted evidence and cached results have separate [retention settings](config.example.yml).

## Reading a report

- **Check ownership.** Domain searches use ICP filings to identify the operator. If the filing is incomplete or ambiguous, use the full legal name. Check the USCC when names alone leave room for doubt.
- **Check the evidence.** A source status, an inference from an expiry date and a simple search hit support different conclusions. Uncertain owners and conflicting statuses for the same licence are excluded from the verified count.
- **Check coverage.** The [capability matrix](docs/CAPABILITY.md) lists nine agencies and 20 implemented checks out of 21. Input type, geography, local dependencies and upstream availability determine which checks can run. An incomplete page, empty index, timeout or search with no hits cannot establish the absence of a licence.

Food production coverage is limited to Gansu, food retail to Chongqing and the broadcasting directory to central organisations in Beijing. For snapshot sources, use `qualiquery index --source SOURCE_ID` when prompted. Live telecom licensing requires human input. Some medical device, customs refresh and patent checks require a browser. For a source installation, run `python -m pip install -e ".[browser]"` and `python -m playwright install chromium`. The desktop and Docker builds omit the browser engine.

## Contribute

Run `python examples/adapter_demo.py` to turn an offline fixture into structured records. Redacted examples that improve regional coverage or reproduce mistaken identity matches are particularly useful.

[Contributing](CONTRIBUTING.md) · [Working example](examples/adapter_demo.py) · [Adapter guide](docs/adapter-guide.md) · [Architecture](docs/DESIGN.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)

Code is licensed under [MIT](LICENSE). Thanks to [HG-ha/ICP_Query](https://github.com/HG-ha/ICP_Query) for the ICP reference implementation. Source platforms retain rights to their data. Use this project for research and learning, respect source access rules and verify material findings with the issuing authority. Reports describe observations and do not constitute legal advice.
