# Experiment guide v2 (four switches) — draft

Status: draft, NOT posted. Supersedes `../issue16-experiment-switches-2026-12-05/GUIDE.md`, which is
what is currently in #17/#18.

Three corrections over the posted version:

1. Four switches, not three (`token_auth` shipped in 2.0.10).
2. **Debug: log raw BLE packets to CSV ON** for every run. The posted guide said to leave debug off,
   which became wrong the moment analysis needed the full frame log; that contradiction is what made
   the reporter ask whether he was doing it right.
3. Diagnostics must be downloaded **before** unticking, or the file records every switch as off.

Also states plainly that neither attachment needs trimming: the raw log never contained the key.
