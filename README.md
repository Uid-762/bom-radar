<div align="center">
  <img src="docs/logo.svg" width="88" alt="BOM Risk Radar logo">
  <h1>BOM Risk Radar</h1>
  <p><strong>Find the part that will stop your build — before you order the PCB.</strong></p>
  <p>Offline, explainable supply-chain risk analysis for hardware BOMs.<br>
  No API keys. No sign-up. No runtime dependencies.</p>
  <p>
    <a href="https://github.com/Uid-762/bom-radar/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Uid-762/bom-radar/actions/workflows/ci.yml/badge.svg"></a>
    <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-58e6d9">
    <img alt="Zero dependencies" src="https://img.shields.io/badge/dependencies-0-b7ff4a">
    <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-ffc857"></a>
  </p>
  <p><a href="README.zh-CN.md">中文说明</a> · <a href="https://Uid-762.github.io/bom-radar/">Live demo</a> · <a href="#quick-start">Quick start</a> · <a href="#github-actions">CI gate</a></p>
</div>

![BOM Risk Radar dashboard](docs/screenshot.png)

## Why this exists

Most BOM checks happen in a spreadsheet, on a Friday afternoon, after the design
is already frozen. They catch the obvious end-of-life part but miss the quiet
risks: 0.3× stock coverage, a 22-week lead time, a safety-critical single source,
or a blank lifecycle field that nobody owns.

**BOM Risk Radar** turns a normal CSV export into a release-readiness scan. Every
score is explainable, every risky line has a reason, and the output can gate CI.

It is deliberately boring and offline-first:

- CSV / TSV / semicolon-separated BOMs
- UTF-8, UTF-8 BOM, GB18030, and CP1252
- JLCPCB / LCSC, KiCad, and generic spreadsheet headers
- HTML dashboard, Markdown summary, JSON, and enriched CSV
- Exit code for GitHub Actions / GitLab CI
- `bom-radar diff` for design revisions

## Quick start

```bash
pipx install git+https://github.com/Uid-762/bom-radar.git

# See the dashboard with synthetic demo data
bom-radar demo

# Scan your own BOM for a 100-unit build
bom-radar analyze hardware/bom.csv --build-qty 100

# Fail CI if the worst line is high or critical
bom-radar analyze hardware/bom.csv --build-qty 100 --fail-on high
```

From a clone:

```bash
python -m pip install -e .
bom-radar demo --out demo
```

No install? Use the source tree directly:

```bash
PYTHONPATH=src python -m bom_radar demo
```

## What you get

| Output | Use it for |
|---|---|
| `bom-risk.html` | Self-contained review dashboard; works offline and prints cleanly |
| `bom-risk.md` | PR comments, release notes, issue updates |
| `bom-risk.json` | Automation, dashboards, custom rules |
| `bom-risk.csv` | Re-import into a spreadsheet with scores and drivers |

The report is self-contained: no CDN, no web font, no telemetry, no network call.
Open it from a USB stick if you want.

## Input format

Any CSV/TSV with a quantity column plus one of MPN, LCSC, or description will work.
Headers are auto-detected, including common Chinese headers such as `位号`, `数量`,
`型号`, `库存`, `状态`, and `交期`.

```csv
Designator,Quantity,MPN,Manufacturer,Description,LCSC Part #,Unit Price,Stock,Lifecycle,Lead Time,Alternates,Criticality,Notes
"U1",1,"ESP32-S3-WROOM-1-N8R8","Espressif","Wi-Fi module","C000001",4.85,640,NRND,18 weeks,"ESP32-S3-WROOM-1-N8R2",high,"Primary MCU"
"C1 C2 C3",3,"CC0402KRX7R9BB104","Yageo","100nF 0402","C000014",0.002,150000,Active,3 weeks,,,
```

Required:

- `Quantity` (or `Qty`) and one identity column: `MPN`, `LCSC Part #`, or `Description`.

Optional but strongly recommended:

- `Designator`, `Manufacturer`, `Unit Price`, `Stock`, `Lifecycle`, `Lead Time`,
  `Alternates`, `Criticality`, `Notes`.

Run `bom-radar init` for a template. Rows with zero quantity are ignored.

## How scoring works

Scores are additive points, capped at 100 per line. The project grade is the
**worst line grade**, because one unavailable part can stop the whole build.

| Signal | Examples | Max points |
|---|---|---:|
| Lifecycle | EOL / obsolete / LTB, NRND, preview | 45 |
| Availability | stock coverage below 1× / 2× / 5× the build | 32 |
| Lead time | 8+ / 16+ / 26+ weeks | 24 |
| Sourcing | no alternate on a critical or lifecycle-risk part | 12 |
| Data quality | missing MPN / stock / lifecycle / price | 12 |
| Criticality | part marked high / medium criticality | 8 |

Grades:

| Score | Grade |
|---:|---|
| 80–100 | Critical |
| 60–79 | High |
| 35–59 | Medium |
| 1–34 | Low |
| 0 | Clear |

The model is intentionally transparent. Edit `src/bom_radar/rules.py` if your
team has different thresholds; the report will explain the result.

## BOM diff

Review what changed between two revisions before you send the next build:

```bash
bom-radar diff rev-a.csv rev-b.csv --build-qty 100 --out reports/diff
```

It reports added/removed parts, quantity and price changes, lifecycle changes,
lead-time changes, designator moves, and the estimated BOM cost delta.

## GitHub Actions

```yaml
name: BOM check
on: [pull_request]

jobs:
  supply-chain:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: Uid-762/bom-radar@v0.1.0
        with:
          bom: hardware/bom.csv
          build-qty: 100
          fail-on: high
```

The action uploads the report as an artifact even when the gate fails. For GitLab
CI or a local hook, use the CLI exit code:

```bash
bom-radar analyze bom.csv --fail-on high || exit 1
```

## Works with

- JLCPCB / LCSC BOM exports
- KiCad BOM CSV exports
- Generic Excel / Google Sheets exports saved as CSV
- Hand-maintained BOMs with lifecycle and stock columns

## Deliberate limits

- No live distributor API calls, scraping, or price guarantees.
- No automatic part substitution. A second source still needs engineering review.
- No claim that a low score makes a part safe. Distributor data goes stale.
- Not a PLM or ERP replacement.

Use it as a fast, local first pass before a human review.

## Development

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
```

The project has no runtime dependencies and targets Python 3.10+.

## Roadmap

- KiCad netlist panel-aware checks
- Octopart / Digi-Key CSV import presets
- Configurable rule profiles
- GitHub PR annotations
- Optional static web demo

Open an issue with a BOM shape that failed to parse. Redacted CSVs are welcome.

## License

MIT. See [LICENSE](LICENSE).

