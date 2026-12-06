# Issue #16 — guide for the three experiment switches (draft)

Status: draft, not posted. Target: the reporter's per-unit issue in #16, or a comment on #16.

- `GUIDE.md` — the text to paste verbatim (no internal notes at the top; headings start at `##` so it nests under an issue comment)
- Companion: `../issue16-tcp-walkthrough-2026-12-05/` covers the LAN transport, which is the path
  most likely to work for him; this guide is the Bluetooth-side homework
- No screenshots: the switches are text-labelled and the guide says where they are

Written 2026-12-05 after measuring on a Guardian that `claim_on_connect` moves a working station into
the untagged state and an ordinary connect clears it. That is why the guide puts the claim switch
last and warns against using it on a station out of reach.
