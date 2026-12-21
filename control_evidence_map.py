#!/usr/bin/env python3
"""Map evidence items to controls and report the gaps, offline.

Input is a JSON file with two lists: the controls you are claiming, and the
evidence items that support them. Each evidence item lists the control IDs it
covers and the date it was collected. The tool reports controls with no
evidence, evidence that points at a control ID that does not exist, evidence
older than its own validity window, and evidence that covers nothing.

Framework-agnostic: the control IDs are whatever you put in the file. Nothing is
hard-coded to a specific framework.

Standard library only. Educational prototype, not a GRC platform.
"""

import argparse
import datetime
import json
import sys

SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
DEFAULT_VALIDITY_DAYS = 365


def parse_date(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def load_input(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("input must be a JSON object")
    controls = data.get("controls")
    evidence = data.get("evidence")
    if not isinstance(controls, list) or not isinstance(evidence, list):
        raise ValueError("input needs 'controls' and 'evidence' lists")
    return controls, evidence


def control_id(control):
    return str(control.get("id", "")).strip()


def evidence_covers(item):
    covers = item.get("covers") or []
    if isinstance(covers, str):
        covers = [covers]
    return [str(c).strip() for c in covers if str(c).strip()]


def check(controls, evidence, as_of, default_validity_days=DEFAULT_VALIDITY_DAYS):
    findings = []
    seen = {}
    for control in controls:
        if not isinstance(control, dict):
            continue
        cid = control_id(control)
        if not cid:
            findings.append(
                {
                    "check": "control-without-id",
                    "severity": "low",
                    "control": "(blank)",
                    "detail": "control entry has no id, so nothing can point at it",
                }
            )
            continue
        if cid in seen:
            findings.append(
                {
                    "check": "duplicate-control-id",
                    "severity": "low",
                    "control": cid,
                    "detail": "control id appears more than once in the controls list",
                }
            )
        seen[cid] = control

    known = set(seen)
    covered = {cid: [] for cid in known}

    for index, item in enumerate(evidence):
        if not isinstance(item, dict):
            continue
        label = str(item.get("id") or "evidence-%d" % (index + 1))
        covers = evidence_covers(item)
        if not covers:
            findings.append(
                {
                    "check": "evidence-covers-nothing",
                    "severity": "low",
                    "evidence": label,
                    "detail": "evidence item lists no controls, so it supports nothing",
                }
            )
        for cid in covers:
            if cid not in known:
                findings.append(
                    {
                        "check": "unknown-control-reference",
                        "severity": "medium",
                        "evidence": label,
                        "detail": "covers %r, which is not in the controls list; check for a typo" % cid,
                    }
                )
                continue
            covered[cid].append(label)

        collected = parse_date(item.get("collected"))
        validity = item.get("validity_days", default_validity_days)
        if not isinstance(validity, int) or validity <= 0:
            validity = default_validity_days
        if collected is None:
            findings.append(
                {
                    "check": "evidence-without-date",
                    "severity": "medium",
                    "evidence": label,
                    "detail": "evidence has no readable collected date, so its freshness cannot be shown",
                }
            )
        else:
            age = (as_of - collected).days
            if age < 0:
                findings.append(
                    {
                        "check": "evidence-dated-in-future",
                        "severity": "medium",
                        "evidence": label,
                        "detail": "collected date %s is after the review date %s" % (collected, as_of),
                    }
                )
            elif age > validity:
                findings.append(
                    {
                        "check": "stale-evidence",
                        "severity": "high",
                        "evidence": label,
                        "detail": "collected %s, %d days old, validity %d days" % (collected, age, validity),
                    }
                )

    for cid in sorted(known):
        if not covered[cid]:
            findings.append(
                {
                    "check": "control-without-evidence",
                    "severity": "high",
                    "control": cid,
                    "detail": "no evidence item covers this control",
                }
            )

    findings.sort(
        key=lambda f: (
            -SEVERITY_ORDER[f["severity"]],
            f.get("control") or "",
            f.get("evidence") or "",
            f["check"],
        )
    )
    return findings, covered


def summarize(findings):
    counts = {name: 0 for name in ("critical", "high", "medium", "low")}
    for finding in findings:
        counts[finding["severity"]] += 1
    return counts


def render_text(controls, findings, covered, as_of):
    counts = summarize(findings)
    total = len(covered)
    with_evidence = sum(1 for cid in covered if covered[cid])
    percent = (100.0 * with_evidence / total) if total else 100.0
    lines = [
        "control-evidence-map: %d control(s), %d with evidence (%.0f%%), as of %s"
        % (total, with_evidence, percent, as_of)
    ]
    lines.append(
        "  critical %d | high %d | medium %d | low %d"
        % (counts["critical"], counts["high"], counts["medium"], counts["low"])
    )
    if findings:
        lines.append("")
        for finding in findings:
            subject = finding.get("control") or finding.get("evidence") or ""
            lines.append("%-8s %-30s %-26s %s" % (finding["severity"].upper(), subject, finding["check"], finding["detail"]))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Report controls without evidence, stale evidence and broken references."
    )
    parser.add_argument("path", help="JSON file with controls and evidence")
    parser.add_argument("--as-of", default=None, help="review date, YYYY-MM-DD (default: today)")
    parser.add_argument("--validity-days", type=int, default=DEFAULT_VALIDITY_DAYS, help="default evidence validity in days")
    parser.add_argument("--json", action="store_true", help="print findings as JSON")
    parser.add_argument(
        "--fail-on",
        default="high",
        choices=["low", "medium", "high", "critical", "never"],
        help="exit 1 when a finding at or above this severity exists (default: high)",
    )
    args = parser.parse_args(argv)

    if args.as_of:
        as_of = parse_date(args.as_of)
        if as_of is None:
            print("error: --as-of must be YYYY-MM-DD", file=sys.stderr)
            return 2
    else:
        as_of = datetime.date.today()

    try:
        controls, evidence = load_input(args.path)
    except (OSError, ValueError) as error:
        print("error: %s" % error, file=sys.stderr)
        return 2

    findings, covered = check(controls, evidence, as_of, args.validity_days)
    if args.json:
        print(
            json.dumps(
                {
                    "controls": len(covered),
                    "controls_with_evidence": sum(1 for cid in covered if covered[cid]),
                    "as_of": as_of.isoformat(),
                    "findings": findings,
                    "summary": summarize(findings),
                },
                indent=2,
            )
        )
    else:
        print(render_text(controls, findings, covered, as_of))

    if args.fail_on == "never":
        return 0
    threshold = SEVERITY_ORDER[args.fail_on]
    if any(SEVERITY_ORDER[f["severity"]] >= threshold for f in findings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
