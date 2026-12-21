# control-evidence-map

An offline check that maps evidence to controls and reports the gaps.

A control is only as good as the evidence behind it, and evidence ages. An access
review from eighteen months ago, a restore test nobody repeated, a screenshot
that supports no control at all: each one looks like coverage in a spreadsheet
until someone asks for the date. This tool takes a controls list and an evidence
list and shows what is missing, stale or mislabelled.

Educational prototype by Dahoba. Initial code is AI-assisted. It is a small
offline checker, not a GRC platform, and it has not been used on a real audit.

## What it reports

| Check | Severity | Meaning |
| --- | --- | --- |
| `control-without-evidence` | high | No evidence item covers this control |
| `stale-evidence` | high | Collected longer ago than its validity window |
| `unknown-control-reference` | medium | Evidence covers a control ID that is not in the list, usually a typo |
| `evidence-without-date` | medium | No readable collected date, so freshness cannot be shown |
| `evidence-dated-in-future` | medium | Collected date is after the review date |
| `evidence-covers-nothing` | low | Evidence lists no controls |
| `duplicate-control-id` | low | Same control ID appears twice |
| `control-without-id` | low | Control entry has no ID, so nothing can point at it |

Freshness uses `validity_days` on each evidence item, falling back to
`--validity-days` (default 365), measured against `--as-of` (default today).

## Input format

```json
{
  "controls": [
    {"id": "CTRL-01", "title": "Access review for production roles"}
  ],
  "evidence": [
    {"id": "E-001", "title": "Quarterly access review export",
     "covers": ["CTRL-01"], "collected": "2026-11-15", "validity_days": 120}
  ]
}
```

The control IDs are whatever your framework uses. Nothing here is tied to one
standard, so the same file shape works for a NCA ECC subdomain list, an ISO/IEC
27001 Annex A theme list, or an internal control set. Titles are for humans and
are never interpreted.

`sample-controls.json` has five controls and four evidence items: one current,
one stale, one pointing at a mistyped control ID, and one that covers nothing.

## Usage

```
python3 control_evidence_map.py sample-controls.json --as-of 2026-12-21
```

Output on the sample file:

```
control-evidence-map: 5 control(s), 3 with evidence (60%), as of 2026-12-21
  critical 0 | high 3 | medium 1 | low 1

HIGH     E-002     stale-evidence            collected 2025-06-01, 568 days old, validity 180 days
HIGH     CTRL-04   control-without-evidence  no evidence item covers this control
```

Options:

```
--as-of YYYY-MM-DD     review date used for freshness (default: today)
--validity-days N      default evidence validity when an item sets none (default: 365)
--json                 findings as JSON
--fail-on {low,medium,high,critical,never}
                       exit 1 when a finding at or above this severity exists
                       (default: high)
```

Exit codes: `0` clean or below the threshold, `1` findings at or above the
threshold, `2` the input or the date could not be read.

## Limits

- It checks that evidence exists and is dated. It cannot tell whether the
  evidence actually proves the control. That judgement stays with a person.
- It does not store the evidence itself, only references. A broken link or a
  deleted screenshot is invisible to it.
- It has no notion of control dependencies, compensating controls, or scope.
- A clean report means every control has a recent reference, nothing more.

## Tests

```
python3 -m unittest -v test_control_evidence_map
```

CI runs the tests and the sample check on every push
(`.github/workflows/tests.yml`). `[VERIFY: test count and local run result]`
`[VERIFY: CI run status]`

## Related

- `backup-coverage-check` looks for resources no backup plan selects.
- `log-retention-audit` checks how long logs are kept.
- `credential-report-audit` reviews IAM user credentials.
