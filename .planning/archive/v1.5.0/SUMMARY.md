# Release v1.5.0 Summary

## Objective

Return from an interruption without losing current work or mixing scope history.
The v1.4.0 feature plan ships here, not as an intermediate release.

## Delivered

- Reversible suspend/resume, name-only listing, collision checks and doctor diagnostics.
- Wrapped recovery fields, idle discovery hint, punctuated IDs and late-match excerpts.
- See README.md and the lifecycle reference for the single-writer boundary.

## Verification

118 selected pytest cases passed on Windows / Python 3.12, including the
Full/Local × release/task matrix, failed moves and writes, nested worktree,
both fresh project install paths and plugin checks. `install.py --check-plugin`
reported `PLUGIN IN SYNC`.

`tests/measure_recovery.py` (method in docs/design.md), v1.3.0 → v1.5.0:

- Complete packets: 2/4 → 4/4 at each of 1, 10, 30 and 100 archives. These
  are four fixture cases repeated at four scales, not 16 independent sessions.
- Visible top-five targets: 2/4 → 4/4. Eight frequent-term results across
  pages, zero omissions or duplicates in either version.
- Four packets per scale: 1903 → 1989 characters total. In-process brief
  median 1.61 → 1.71 ms, max 3.53 → 4.15 ms (16 calls per version, single
  run; no speed claim). The added text restores previously dropped fields.

## Important Decisions and Limitations

No automatic hooks or machine output; see docs/design.md. Archived Planscope
and synthetic local governance cases are CLI fixtures, not live agent runs.
No external active planning snapshot was available for the governed project.
All four host CLIs were unavailable. Host discovery, triggering, compliance,
first-action timing, repeat exploration and actual input-token distributions
(including cache effects) are unmeasured. Protocol: docs/compatibility.md.
