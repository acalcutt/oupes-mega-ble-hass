# Next two tests for #18 — draft

Status: draft, NOT posted.

- `COMMENT.md` — short comment for #18: Test A (claim + continuous connection) and Test B (claim +
  pokes), raw logging on both, diagnostics + CSV after each
- Why: his 2026-12-06 CSV shows the claim makes the station send its address and product id every
  cycle, but never attribute values. The app holds a link and pokes it; both tests vary exactly that,
  with no code change needed
