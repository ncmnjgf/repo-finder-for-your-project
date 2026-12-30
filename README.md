# Repo Finder

<p align="center">
  <img src="assets/repo-finder-hero.svg" alt="Repo Finder — project-aware GitHub tool recommendations" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/Dependencies-Standard%20library-16856A" alt="Standard library dependencies">
  <img src="https://img.shields.io/badge/Mode-Read%20first-466B91" alt="Read-first workflow">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#commands">Commands</a> ·
  <a href="#language-coverage">Language coverage</a> ·
  <a href="#development">Development</a>
</p>

**Find the right GitHub tools for the project you already have.**

Repo Finder is an agent skill and a Python CLI that reads your project, checks
relevant GitHub repositories, and explains a short list of recommendations.
You decide what to fetch. Nothing is cloned without your approval.

## Why Repo Finder?

| When you need… | Repo Finder helps by… |
| --- | --- |
| A tool that fits your stack | Detecting languages and checking existing tools first |
| A manageable shortlist | Picking one option per useful stage, with at most one alternative |
| Context for a decision | Showing fit, activity, license and health reasons |
| Control over downloads | Asking before cloning and recording the commit ID |

## Quick start

You need Python 3.10 or newer. Git is only required for fetching. Live plans
require access to GitHub's public API.

From the Repo Finder directory, run the included example.

```powershell
python scripts/repo_finder.py plan --project examples/python-app
```

Point it at your own project when you're ready.

```powershell
python scripts/repo_finder.py find --project "C:\path\to\your\project"
```

On macOS or Linux, use `python3` if needed. The CLI uses only the Python
standard library and does not install packages.

## How it works

```mermaid
flowchart LR
    A["Read project"] --> B["Detect stack and tools"]
    B --> C["Verify GitHub repositories"]
    C --> D["Explain shortlist"]
    D --> E{"Approve fetch?"}
    E -->|Yes| F["Clone and record commit"]
    E -->|No| G["Stop"]
```

The planner skips detected tools and looks for project evidence before
suggesting optional deployment or documentation tooling. GitHub metadata
helps assess activity and license availability. Stars indicate popularity only.
Unknown information stays unknown.

## Commands

| Command | Use it for |
| --- | --- |
| `find` | Recommendations across relevant stages |
| `plan` | A read-only recommendation plan |
| `stage testing` | One stage at a time |
| `audit` | Review GitHub URLs explicitly referenced in manifests |
| `compare owner/one owner/two` | Compare fit, activity and license |
| `fetch owner/repo --kind template` | Request approval to clone a template, tool or reference |

Add `--project "path"` to select a project. Use `--write` with `find`, `plan` or
`stage` to request permission to create `REPOS.md`. Existing reports are preserved.
Use your package manager for libraries.

## Language coverage

The bars show the number of catalog stages with a language entry. They describe
coverage, not tool quality or how many tools your project needs.

```text
Python      █████  5
Java        ████   4
JavaScript  ████   4
TypeScript  ████   4
PHP         ████   4
Ruby        ████   4
Go          ███    3
Rust        ██     2
```

## Use as an agent skill

Keep `SKILL.md` and the `scripts/` directory together in your agent's skills
directory. Ask your agent to use Repo Finder on your project. See
[SKILL.md](SKILL.md) for the full workflow and approval rules.

## Project layout

```text
repo-finder/
├── SKILL.md                  Agent instructions
├── scripts/repo_finder.py    CLI and recommendation logic
├── tests/                    Offline tests
├── examples/python-app/       Example project
├── assets/                   README artwork
├── docs/development.md       Development and release notes
└── .github/workflows/        CI checks
```

## Development

```powershell
python -m unittest discover -s tests -v
```

The unit tests use a fake GitHub API and run offline. For a live check, run the
example plan with internet access. API rate limits or outages can prevent
verification. See [development notes](docs/development.md) for release checks.

---

<p align="center">Built for developers who want clear, useful tool recommendations.</p>
