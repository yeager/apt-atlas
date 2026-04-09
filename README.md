# APT Atlas

APT Atlas is a local-first web app for exploring Debian and Ubuntu package relationships.

It imports real `Packages` indexes, builds a dependency graph, lets you compare datasets, and makes it easy to drill from package lists into package details.

![APT Atlas screenshot](docs/screenshot.png)

## What it does

- imports Debian and Ubuntu `Packages` indexes
- supports one-click bulk import from discovered local repo indexes
- compares Debian and Ubuntu datasets side by side
- shows package details, dependencies, and reverse dependencies
- supports search, section filtering, graph-size control, zoom, and pan
- ranks graph seeds by connectivity instead of naive alphabetical order
- keeps state locally in `data/graph-state.json`

## Current verified dataset scale

Latest verified local run:

- Debian: `4800` graph packages, `29434` edges, `63595` parsed packages
- Ubuntu: `3021` graph packages, `16130` edges, `6099` parsed packages

The graph is intentionally truncated to a configurable limit so the UI stays usable on large package indexes.

## Stack

- FastAPI
- vanilla HTML/CSS/JS
- local JSON state
- Uvicorn

## Run locally

```bash
cd /Users/bosse/.openclaw/workspace-main/projects/apt-atlas
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8765
```

Open:

- <http://127.0.0.1:8765>

## Quick start

```bash
cd /Users/bosse/.openclaw/workspace-main/projects/apt-atlas
./run-local.sh
```

## Production-ish local run

APT Atlas is built as a local internal app, not a hosted multi-user service.

Included:

- `run-local.sh` for simple startup
- `launchd.se.danielnylander.apt-atlas.plist` as a launchd template

## Useful endpoints

- `/api/health`
- `/api/summary?source=debian`
- `/api/summary?source=ubuntu`
- `/api/compare`
- `/api/package/{name}`

## Data sources

APT Atlas can import:

- uploaded `Packages` files
- discovered local repo indexes under configured repo roots
- public Debian/Ubuntu indexes after downloading them locally

Current configured repo roots in code:

- `debian-repo`
- `ubuntu-repo`

## Repository layout

```text
app/                  FastAPI backend
static/               frontend JS and CSS
templates/            HTML template
data/                 sample data and local runtime state
run-local.sh          simple local start script
launchd...plist       launchd template
```

## Status

APT Atlas is production-ready as a local internal tool.

That means:

- stable local startup path
- real data import
- usable graph navigation for large datasets
- compare and package drill-down
- health endpoint

It does **not** mean hosted SaaS readiness, auth, multi-user tenancy, or cloud observability.

## Roadmap

Short-term improvements that still make sense:

- smarter graph layout for very large graphs
- richer compare drill-down views
- saved graph presets / dataset profiles
- export of focused package subgraphs
