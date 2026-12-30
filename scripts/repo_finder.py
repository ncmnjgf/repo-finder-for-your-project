"""Project-aware GitHub repository discovery. Python standard library only."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

UTC = dt.timezone.utc
SKIP = {".git", ".venv", "venv", "node_modules", "target", "dist", "build",
        "vendor", "__pycache__", "external-repos", ".idea", ".next", "coverage"}
MANIFESTS = {"package.json": ("JavaScript",), "tsconfig.json": ("TypeScript",),
             "pyproject.toml": ("Python",), "requirements.txt": ("Python",),
             "setup.py": ("Python",), "pom.xml": ("Java",),
             "build.gradle": ("Java",), "build.gradle.kts": ("Java",),
             "go.mod": ("Go",), "Cargo.toml": ("Rust",),
             "composer.json": ("PHP",), "Gemfile": ("Ruby",)}
EXT = {".py": "Python", ".js": "JavaScript", ".jsx": "JavaScript",
       ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
       ".go": "Go", ".rs": "Rust", ".php": "PHP", ".rb": "Ruby"}
# Search terms describe general development capabilities.
STAGES = {
    "llm-usage": {"Python": "tiktoken", "Java": "jtokkit"},
    "testing": {"Python": "pytest", "JavaScript": "vitest", "TypeScript": "vitest",
                "Java": "junit", "Go": "testify", "Rust": "proptest",
                "PHP": "phpunit", "Ruby": "rspec"},
    "formatting": {"Python": "ruff", "JavaScript": "prettier", "TypeScript": "prettier",
                   "Java": "spotless", "Go": "gofumpt",
                   "PHP": "php-cs-fixer", "Ruby": "rubocop"},
    "deployment": {"Python": "docker", "JavaScript": "docker", "TypeScript": "docker",
                   "Java": "docker", "Go": "docker", "Rust": "docker",
                   "PHP": "docker", "Ruby": "docker"},
    "documentation": {"Python": "sphinx", "JavaScript": "vitepress",
                      "TypeScript": "typedoc", "PHP": "phpdocumentor", "Ruby": "yard"},
}
MARKERS = {"llm-usage": {"tiktoken", "jtokkit", "tokenizers"},
           "testing": {"pytest", "vitest", "jest", "junit", "testify", "proptest", "phpunit", "rspec"},
           "formatting": {"ruff", "prettier", "spotless", "gofumpt", "rustfmt", "php-cs-fixer", "rubocop", "black"},
           "deployment": {"docker", "dockerfile", "compose.yaml", "docker-compose.yml"},
           "documentation": {"sphinx", "vitepress", "typedoc", "javadoc", "godoc", "rustdoc", "phpdocumentor", "yard"}}
CANON = {"pytest": "pytest-dev/pytest", "ruff": "astral-sh/ruff",
         "vitest": "vitest-dev/vitest", "prettier": "prettier/prettier",
         "junit": "junit-team/junit-framework", "testify": "stretchr/testify",
         "rspec": "rspec/rspec", "sphinx": "sphinx-doc/sphinx",
         "typedoc": "TypeStrong/typedoc", "docker": "docker/cli",
         "tiktoken": "openai/tiktoken", "jtokkit": "knuddelsgmbh/jtokkit"}
CANON.update({"proptest": "proptest-rs/proptest", "phpunit": "sebastianbergmann/phpunit",
              "spotless": "diffplug/spotless", "gofumpt": "mvdan/gofumpt",
              "rustfmt": "rust-lang/rustfmt", "php-cs-fixer": "PHP-CS-Fixer/PHP-CS-Fixer",
              "rubocop": "rubocop/rubocop", "yard": "lsegal/yard",
              "phpdocumentor": "phpDocumentor/phpDocumentor", "vitepress": "vuejs/vitepress"})
PURPOSE = {
    "pytest": "Run Python tests with readable assertions and reusable fixtures",
    "vitest": "Run JavaScript or TypeScript tests",
    "junit": "Run Java tests", "testify": "Add assertions and test helpers for Go",
    "proptest": "Generate cases to test Rust properties",
    "phpunit": "Run PHP tests", "rspec": "Write and run Ruby tests",
    "ruff": "Format Python code and check common code issues",
    "prettier": "Keep JavaScript and TypeScript formatting consistent",
    "spotless": "Apply consistent Java formatting", "gofumpt": "Format Go code",
    "rustfmt": "Format Rust code", "php-cs-fixer": "Format PHP code",
    "rubocop": "Format Ruby code", "docker": "Manage container images and deployment workflows",
    "sphinx": "Build Python documentation", "vitepress": "Build documentation sites",
    "typedoc": "Generate TypeScript API documentation", "yard": "Generate Ruby API documentation",
    "phpdocumentor": "Generate PHP API documentation",
    "tiktoken": "Count tokens for supported models", "jtokkit": "Count tokens for supported models",
}
SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+$")


def slug(value):
    value = value.removeprefix("https://github.com/").removesuffix(".git").strip("/")
    if not SLUG.fullmatch(value) or value.split("/")[1] in {".", ".."}:
        raise ValueError("Expected a GitHub owner/repo name")
    return value


def manifest_dependencies(name, content):
    """Extract declared package names without executing manifests."""
    names = set()
    if name == "requirements.txt":
        for line in content.splitlines():
            match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9_.-]*)", line)
            if match:
                names.add(match.group(1))
    elif name in {"pyproject.toml", "Cargo.toml"}:
        sections = re.split(r"(?m)^\s*\[([^\]\n]+)\]\s*$", content)
        for i in range(1, len(sections) - 1, 2):
            section, body = sections[i].lower(), sections[i + 1]
            if "dependencies" in section:
                names.update(re.findall(r"(?m)^\s*([A-Za-z0-9_-]+)\s*=", body))
            if section == "project":
                for block in re.findall(r"(?s)\bdependencies\s*=\s*\[([^\]]*)\]", body):
                    names.update(re.findall(r"""["']([A-Za-z0-9][A-Za-z0-9_.-]*)""", block))
    elif name == "Gemfile":
        names.update(re.findall(r"""(?m)^\s*gem\s+["']([^"']+)""", content))
    elif name == "pom.xml":
        for block in re.findall(r"(?s)<dependency>.*?</dependency>", content):
            names.update(re.findall(r"<artifactId>\s*([^<]+?)\s*</artifactId>", block))
    elif name.startswith("build.gradle"):
        names.update(re.findall(r"""["'][\w.-]+:([\w.-]+):[^"']+["']""", content))
    elif name == "go.mod":
        names.update(re.findall(r"(?m)^\s*(?:require\s+)?([\w./-]+)\s+v\d", content))
    return {n.lower() for n in names}


def inspect_project(root, limit=12000):
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("Project directory does not exist")
    stacks, deps, links, files, markers = set(), set(), set(), 0, set()
    signals = set()
    truncated = False
    for base, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith(".")
                         and not (Path(base) / d).is_symlink())
        for name in sorted(names):
            files += 1
            if files > limit:
                truncated = True
                break
            p = Path(base) / name
            if p.is_symlink() or name.startswith(".") or any(
                x in name.lower() for x in ("secret", "credential", "private", "token")):
                continue
            stacks.update(MANIFESTS.get(name, ()))
            if p.suffix.lower() in EXT:
                stacks.add(EXT[p.suffix.lower()])
            if p.suffix.lower() in {".js", ".jsx"} and not name.endswith(".config.js"):
                signals.add("javascript-source")
            markers.add(name.lower())
            if name.lower() in {"manage.py", "app.py", "server.py", "server.ts", "server.js"}:
                signals.add("application")
            if p.suffix.lower() == ".py" and (name.startswith("test_") or name.endswith("_test.py")):
                try:
                    with p.open(encoding="utf-8", errors="replace") as source:
                        sample = source.read(32768)
                    if re.search(r"(?m)^\s*(?:import unittest|from unittest\b)", sample):
                        deps.add("unittest")
                except OSError:
                    pass
            if name not in MANIFESTS:
                continue
            try:
                if p.stat().st_size > 262144:
                    continue
                content = p.read_text(encoding="utf-8-sig", errors="replace")
                links.update(re.findall(r"https://github\.com/([\w-]+/[\w.-]+)", content))
                if name in {"package.json", "composer.json"}:
                    data = json.loads(content)
                    if name == "package.json":
                        if data.get("exports") or data.get("types"):
                            signals.add("library")
                        if isinstance(data.get("scripts"), dict) and "start" in data["scripts"]:
                            signals.add("application")
                    for key in ("dependencies", "devDependencies", "require", "require-dev"):
                        if isinstance(data.get(key), dict):
                            deps.update(str(k).lower() for k in data[key])
                else:
                    if name == "pyproject.toml" and re.search(r"(?m)^\s*\[project\]", content):
                        signals.add("library")
                    deps.update(manifest_dependencies(name, content))
            except (OSError, ValueError, TypeError):
                continue
        if truncated:
            break
    if "TypeScript" in stacks and "JavaScript" in stacks:
        # A package.json commonly accompanies TypeScript. Preserve JavaScript
        # when actual JavaScript source was observed in a separate package.
        if "javascript-source" not in signals:
            stacks.discard("JavaScript")
    return {"stacks": sorted(stacks), "dependencies": sorted(deps),
            "links": sorted(links), "markers": sorted(markers & set().union(*MARKERS.values())),
            "files": min(files, limit), "truncated": truncated, "signals": sorted(signals)}


class GitHub:
    def __init__(self):
        self._repos = {}

    def get(self, path):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "repo-finder-skill"}
        # Public API only. No project credentials are read or transmitted.
        req = urllib.request.Request("https://api.github.com" + path, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429):
                raise RuntimeError("GitHub rate limit or access restriction; verification unavailable") from exc
            if exc.code == 404:
                raise LookupError("Repository not found or not public") from exc
            raise RuntimeError(f"GitHub returned HTTP {exc.code}") from exc
        except (OSError, ValueError) as exc:
            raise RuntimeError("GitHub unavailable; verification could not be completed") from exc

    def repo(self, name):
        name = slug(name)
        key = name.lower()
        if key not in self._repos:
            data = self.get("/repos/" + name)
            self._repos[key] = data
            if data.get("full_name"):
                self._repos[data["full_name"].lower()] = data
        return self._repos[key]

    def search(self, term, language):
        q = urllib.parse.urlencode({"q": f"{term} in:name language:{language} archived:false",
                                    "per_page": 5})
        return self.get("/search/repositories?" + q).get("items", [])


def health(repo, now=None):
    now = now or dt.datetime.now(UTC)
    pushed = repo.get("pushed_at")
    age = None
    if pushed:
        try:
            age = (now - dt.datetime.fromisoformat(pushed.replace("Z", "+00:00"))).days
            if age < 0:
                age = None
        except (ValueError, TypeError):
            pass
    lic = (repo.get("license") or {}).get("spdx_id")
    if not lic or lic == "NOASSERTION":
        lic = "unknown"
    reasons = []
    if repo.get("archived"):
        reasons.append("archived")
    if repo.get("disabled"):
        reasons.append("disabled")
    if age is None:
        reasons.append("last push unknown")
    elif age > 365:
        reasons.append("last push over a year ago")
    else:
        reasons.append("push within a year")
    if lic == "unknown":
        reasons.append("license unknown")
    else:
        reasons.append("license " + lic)
        if lic.startswith(("GPL-", "AGPL-", "LGPL-")):
            reasons.append("copyleft: review obligations for commercial use")
    poor = repo.get("archived") or repo.get("disabled") or (age is not None and age > 365)
    rating = "low" if poor else "uncertain" if age is None or lic == "unknown" else "good"
    return {"rating": rating, "reasons": reasons, "license": lic,
            "last_push": pushed or "unknown", "stars": repo.get("stargazers_count", "unknown")}


def describe(repo, fit):
    return {"repo": repo.get("full_name", "unknown"), "url": repo.get("html_url", "unknown"),
            "fit": fit, **health(repo)}


def recommend(info, api, stage=None):
    if stage and stage not in STAGES:
        raise ValueError("Unknown stage. Available: " + ", ".join(STAGES))
    result = {}
    dependencies = set(info["dependencies"])
    dependencies.update(dep.rsplit("/", 1)[-1] for dep in list(dependencies))
    signals = set(info.get("signals", []))
    if dependencies & {"fastapi", "flask", "django", "express", "next", "nestjs",
                       "@nestjs/core", "spring-boot-starter-web", "gin-gonic", "laravel"}:
        signals.add("application")
    for name, terms in STAGES.items():
        if stage and name != stage:
            continue
        if name == "llm-usage" and not any(
            x in dep for dep in info["dependencies"]
            for x in ("openai", "anthropic", "langchain", "llama", "transformers")
        ):
            continue
        # Deployment and API documentation are optional. In a full run, require
        # evidence of a relevant project before suggesting additional tooling.
        if not stage and name == "deployment" and "application" not in signals:
            continue
        if not stage and name == "documentation" and "library" not in signals:
            continue
        if name == "testing" and "unittest" in dependencies and info["stacks"] == ["Python"]:
            continue
        if (dependencies | set(info["markers"])) & MARKERS[name]:
            continue
        picks, seen = [], set()
        for lang in info["stacks"]:
            if lang not in terms:
                continue
            term = terms[lang]
            if term in seen:
                continue
            seen.add(term)
            # Canonical mappings are hints; only live API responses are displayed.
            if term in CANON:
                try:
                    candidates = [api.repo(CANON[term])]
                except LookupError:
                    # A missing canonical project is not permission to pick a
                    # similarly named repository.
                    candidates = []
            else:
                candidates = api.search(term, lang)
            for candidate in candidates:
                if candidate.get("archived") or candidate.get("disabled"):
                    continue
                full = candidate.get("full_name", "")
                if term not in CANON and full.rsplit("/", 1)[-1].lower() != term.lower():
                    continue
                if not full or full.lower() in {p["repo"].lower() for p in picks}:
                    continue
                # Search results are verified by the repository endpoint too.
                try:
                    verified = api.repo(full)
                except LookupError:
                    continue
                if health(verified)["rating"] == "low":
                    continue
                picks.append(describe(verified, f"{PURPOSE.get(term, name)}; relevant to {lang}"))
                if len(picks) == 2:
                    break
            if len(picks) == 2:
                break
        if picks:
            result[name] = {"pick": picks[0], **({"alternative": picks[1]} if len(picks) > 1 else {})}
    return result


def audit(info, api):
    results = []
    for link in sorted(set(info["links"])):
        try:
            data = api.repo(slug(link))
            results.append(describe(data, "Referenced in a project manifest"))
        except (LookupError, ValueError):
            results.append({"repo": link, "rating": "unknown", "reasons": ["not found or invalid"]})
    return {"repositories": results, "package_names": "See project manifests",
            "note": "Package names without an explicit GitHub URL remain unverified."}


def compare(names, info, api):
    lines = ["| Repository | Fit | Last push | License | Health |",
             "| --- | --- | --- | --- | --- |"]
    for name in names:
        repo = api.repo(name)
        h = health(repo)
        language = repo.get("language") or "unknown"
        fit = ("Matches project language" if language in info["stacks"]
               else "Language fit unconfirmed") + f" ({language})"
        lines.append(f"| [{repo['full_name']}]({repo['html_url']}) | {fit} | "
                     f"{h['last_push']} | {h['license']} | {h['rating']}: "
                     f"{', '.join(h['reasons'])} |")
    return "\n".join(lines)


def confirm(message):
    if not sys.stdin.isatty():
        raise ValueError("Approval requires an interactive terminal")
    return input(message + " [y/N] ").strip().lower() in {"y", "yes"}


def fetch(name, kind, root, api):
    name = slug(name)
    data = api.repo(name)
    canonical = slug(data["full_name"])
    if data.get("archived") or data.get("disabled"):
        raise ValueError("Refusing to fetch an archived or disabled repository")
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("Project directory does not exist")
    parent = root / "external-repos"
    if parent.is_symlink():
        raise ValueError("external-repos must not be a symbolic link")
    dest = parent / canonical.replace("/", "--")
    if dest.exists():
        raise ValueError("Destination already exists; inspect it before retrying")
    if not confirm(f"Clone {canonical} as a {kind} into {dest}?"):
        return {"status": "cancelled"}
    if not shutil.which("git"):
        raise ValueError("Git is unavailable")
    parent.mkdir(exist_ok=True)
    # A temporary directory keeps interrupted clones separate from completed ones.
    with tempfile.TemporaryDirectory(prefix=".partial-", dir=parent) as tmp:
        checkout = Path(tmp) / "checkout"
        subprocess.run(["git", "clone", "--no-recurse-submodules", "--",
                        "https://github.com/" + canonical + ".git", str(checkout)], check=True)
        commit = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"],
                                         text=True).strip()
        if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
            raise ValueError("Could not determine the cloned commit")
        record = {"repository": canonical, "commit": commit, "kind": kind}
        (checkout / ".repo-finder.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        checkout.rename(dest)
    return {"status": "cloned", "path": str(dest), **record}


def render(result):
    lines = ["# Repository recommendations", ""]
    for stage, choices in result.items():
        lines += ["## " + stage.title(), ""]
        for role, item in choices.items():
            lines.append(f"- **{role.title()}** [{item['repo']}]({item['url']})")
            lines.append(f"  - Fit: {item['fit']}")
            lines.append(f"  - Health: {item['rating']} ({'; '.join(item['reasons'])})")
            lines.append(f"  - Last push: {item['last_push']}. Stars: {item['stars']} (popularity only).")
        lines.append("")
    if not result:
        lines += ["No useful verified recommendations found.", ""]
    lines += ["## Next step", "",
              "Review the fit and license. Use your package manager for libraries. "
              "For a template, tool or reference, run `fetch owner/repo --kind template` "
              "with the appropriate kind. Fetch asks for approval.", ""]
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")
    for command in ("find", "plan", "stage", "audit", "compare", "fetch"):
        p = sub.add_parser(command)
        p.add_argument("--project", default=".")
        if command in ("find", "plan", "stage"):
            p.add_argument("--write", action="store_true", help="Request approval to write REPOS.md")
        if command == "stage":
            p.add_argument("name", choices=sorted(STAGES))
        if command == "compare":
            p.add_argument("repos", nargs=2)
        if command == "fetch":
            p.add_argument("repo")
            p.add_argument("--kind", required=True, choices=("template", "tool", "reference"))
    args = parser.parse_args(argv)
    command = args.command or "find"
    api = GitHub()
    try:
        info = inspect_project(getattr(args, "project", "."))
        if command == "fetch":
            output = fetch(args.repo, args.kind, args.project, api)
        elif command == "audit":
            output = audit(info, api)
        elif command == "compare":
            print(compare(args.repos, info, api))
            return 0
        else:
            if not info["stacks"]:
                print("No supported stack detected. Describe the project and intended stack.", file=sys.stderr)
                return 1
            if info["truncated"]:
                print("Project scan reached its file limit; findings may be incomplete.", file=sys.stderr)
            output = recommend(info, api, getattr(args, "name", None))
            report = render(output)
            if getattr(args, "write", False):
                path = Path(args.project) / "REPOS.md"
                if path.exists() or path.is_symlink():
                    raise ValueError("REPOS.md already exists; preserve or move it before writing")
                if confirm(f"Write {path.resolve()}?"):
                    with path.open("x", encoding="utf-8") as f:
                        f.write(report)
            print(report)
            return 0
        print(json.dumps(output, indent=2, ensure_ascii=False))
        return 0
    except (ValueError, RuntimeError, LookupError, OSError, subprocess.SubprocessError) as exc:
        print("Repo Finder: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
