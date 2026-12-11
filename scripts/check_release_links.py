#!/usr/bin/env python3
"""Guard against stale release instructions in public-facing documentation.

Every release download/tag URL and artifact filename in the *public* doc set
must reference the release being cut (derived from the package version in
pyproject.toml, tag convention ``v<version>-alpha``). Historical records
(CHANGELOG.md, DEVELOPMENT_STATUS.md, docs/handoffs/, docs/adr/, audit and
resolution records) are deliberately excluded: they must keep their original
version references.

Run:  .venv/bin/python scripts/check_release_links.py
Exit: 0 clean, 1 stale references found (listed with file:line).
"""
from __future__ import annotations

import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent

# Public-facing docs: what new users read first. Historical records excluded.
PUBLIC_DOCS = [
    "README.md",
    "CONTRIBUTING.md",
    "docs/ONBOARDING.md",
    "docs/EDITOR_PLUGIN.md",
    "docs/RELEASE_PROCESS.md",
    "docs/TUTORIAL_GODOT_INTEGRATION.md",
    "docs/COMMUNITY_LAUNCH.md",
    "docs/BEHAVIOUR_CONTRACTS.md",
    "docs/GAME_ASSETS.md",
    "docs/media/README.md",
    "examples/waiver-workflow/README.md",
    "game/RELEASNOTES.md",
]

TAG_RE = re.compile(r"releases/(?:download|tag)/(v\d+\.\d+\.\d+(?:-alpha)?)")
ARTIFACT_RE = re.compile(r"continuitylab-(\d+\.\d+\.\d+)-(py3-none-any\.whl|tar\.gz)")


def expected() -> tuple[str, str]:
    text = (REPO / "pyproject.toml").read_text()
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    if not m:
        raise SystemExit("could not read version from pyproject.toml")
    version = m.group(1)
    return version, f"v{version}-alpha"


def main() -> int:
    version, tag = expected()
    problems: list[str] = []
    for rel in PUBLIC_DOCS:
        path = REPO / rel
        if not path.exists():
            problems.append(f"{rel}: listed in PUBLIC_DOCS but missing")
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            for m in TAG_RE.finditer(line):
                if m.group(1) != tag:
                    problems.append(f"{rel}:{lineno}: stale release tag {m.group(1)} (expected {tag})")
            for m in ARTIFACT_RE.finditer(line):
                if m.group(1) != version:
                    problems.append(
                        f"{rel}:{lineno}: stale artifact continuitylab-{m.group(1)}-{m.group(2)} "
                        f"(expected {version})")
    if problems:
        print("stale release references in public docs:")
        for p in problems:
            print("  " + p)
        print(f"fix them to v{version} / {tag}, or move the file out of PUBLIC_DOCS "
              "only if it is a historical record.")
        return 1
    print(f"release link check clean: public docs reference v{version} / {tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())