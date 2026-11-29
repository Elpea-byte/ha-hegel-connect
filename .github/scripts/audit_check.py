"""Judge a pip-audit report (JSON) for the CI.

A known vulnerability fails the build, except in a package whose version Home Assistant itself pins
(for example Pillow): this project cannot change that version, so it is shown as a warning and fixed
by the next Home Assistant test package. The integration itself has no requirements of its own.

Usage: python audit_check.py audit.json
"""

from __future__ import annotations

import importlib.metadata
import json
import re
import sys


def pinned_by_home_assistant() -> set[str]:
    """Names of the packages Home Assistant pins to an exact version."""
    names = set()
    for requirement in importlib.metadata.requires("homeassistant") or []:
        # Extras are allowed before the pin, as in "aiohttp[speedups]==3.13.2".
        match = re.match(r"([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*==", requirement)
        if match:
            names.add(match.group(1).lower().replace("_", "-"))
    return names


def main(path: str) -> int:
    with open(path, encoding="utf-8") as file:
        report = json.load(file)
    dependencies = report["dependencies"] if isinstance(report, dict) else report
    upstream = pinned_by_home_assistant()
    failed = False
    for package in dependencies:
        vulns = package.get("vulns") or []
        if not vulns:
            continue
        name = str(package["name"]).lower().replace("_", "-")
        fixes = sorted({fix for vuln in vulns for fix in vuln.get("fix_versions", [])})
        text = f"{package['name']} {package['version']}: {len(vulns)} known vulnerabilities, fixed in {fixes or '?'}"
        if name in upstream:
            print(f"::warning::{text} (pinned by Home Assistant, not by this project)")
        else:
            print(f"::error::{text}")
            failed = True
    print("pip-audit:", "failed" if failed else "no vulnerabilities in packages this project chooses")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
