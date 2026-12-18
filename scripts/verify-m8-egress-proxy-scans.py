#!/usr/bin/env python3
"""Gate Trivy and Grype scan reports for the M8 Squid image."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


ALLOWED_VEX_FIXED = {
    ("CVE-2026-150246", "passwd", "1:4.17.4-2ubuntu3.2"),
    ("CVE-2026-150246", "login.defs", "1:4.17.4-2ubuntu3.2"),
}
EXPECTED_VEX_PRODUCTS = {
    "pkg:deb/ubuntu/passwd@1%3A4.17.4-2ubuntu3.2?arch=amd64&distro=ubuntu-26.04&upstream=shadow",
    "pkg:deb/ubuntu/login.defs@1%3A4.17.4-2ubuntu3.2?arch=all&distro=ubuntu-26.04&upstream=shadow",
}
EXPECTED_CVE = "CVE-2026-150246"


def load(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def key(match: dict) -> tuple[str, str, str]:
    vuln = match.get("vulnerability", {})
    artifact = match.get("artifact", {})
    return (vuln.get("id", ""), artifact.get("name", ""), artifact.get("version", ""))


def count_severities(matches: list[dict]) -> dict[str, int]:
    return {severity: sum(m.get("vulnerability", {}).get("severity", "").lower() == severity
                          for m in matches)
            for severity in ("critical", "high", "medium", "low")}


def verify(trivy_path: Path, grype_raw_path: Path, grype_vex_path: Path,
           vex_document_path: Path) -> dict:
    trivy = load(trivy_path)
    trivy_matches = [v for result in trivy.get("Results", [])
                     for v in result.get("Vulnerabilities", [])]
    trivy_counts = {severity: sum(v.get("Severity", "").lower() == severity
                                  for v in trivy_matches)
                    for severity in ("critical", "high", "medium", "low")}
    if trivy_counts["critical"] or trivy_counts["high"]:
        raise ValueError("Trivy reports active HIGH or CRITICAL findings")

    raw = load(grype_raw_path)
    raw_matches = raw.get("matches", [])
    raw_counts = count_severities(raw_matches)
    raw_high = {key(m) for m in raw_matches
                if m.get("vulnerability", {}).get("severity", "").lower() in {"high", "critical"}}
    if not raw_high <= ALLOWED_VEX_FIXED:
        raise ValueError(f"Grype raw HIGH/CRITICAL findings outside reviewed VEX scope: {sorted(raw_high - ALLOWED_VEX_FIXED)}")

    vex_document = load(vex_document_path)
    statements = vex_document.get("statements", [])
    if len(statements) != 1:
        raise ValueError("VEX document must contain exactly one reviewed statement")
    statement = statements[0]
    products = {product.get("@id") for product in statement.get("products", [])}
    if (statement.get("status") != "fixed"
            or statement.get("vulnerability", {}).get("name") != EXPECTED_CVE
            or products != EXPECTED_VEX_PRODUCTS):
        raise ValueError("VEX must mark only the two pinned Ubuntu package PURLs fixed for the reviewed CVE")
    action_statement = statement.get("action_statement", "")
    if "USN-9867-1" not in action_statement or "oval:com.ubuntu.resolute:def:20261502460000000" not in action_statement:
        raise ValueError("VEX fixed status must retain the Canonical USN and OVAL references")

    vex = load(grype_vex_path)
    active = vex.get("matches", [])
    ignored = vex.get("ignoredMatches", [])
    active_counts = count_severities(active)
    if active_counts["critical"] or active_counts["high"]:
        raise ValueError("Grype still reports active HIGH or CRITICAL findings after VEX")
    ignored_fixed = {key(m) for m in ignored
                     if m.get("vulnerability", {}).get("severity", "").lower() in {"high", "critical"}}
    if raw_high != ignored_fixed:
        raise ValueError("Grype VEX result does not classify exactly the raw HIGH/CRITICAL matches")

    return {"trivy": trivy_counts, "grype_raw": raw_counts,
            "grype_after_vex": active_counts,
            "vex_classified_high": sorted([list(item) for item in ignored_fixed])}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trivy", type=Path, required=True)
    parser.add_argument("--grype-raw", type=Path, required=True)
    parser.add_argument("--grype-vex", type=Path, required=True)
    parser.add_argument("--vex-document", type=Path, required=True)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.trivy, args.grype_raw, args.grype_vex, args.vex_document)
    except (OSError, json.JSONDecodeError, ValueError, TypeError, AttributeError) as exc:
        print(f"M8_EGRESS_PROXY_SCANS=FAIL reason={exc}", file=sys.stderr)
        return 1
    rendered = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.json_out:
        args.json_out.write_text(rendered, encoding="utf-8")
    print("M8_EGRESS_PROXY_SCANS=PASS")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
