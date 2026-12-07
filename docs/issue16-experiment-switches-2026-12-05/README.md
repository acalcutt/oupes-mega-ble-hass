# Issue #16 — guide for the three experiment switches (draft)

Status: draft, not posted. Target: the reporter's per-unit issue in #16, or a comment on #16.

- `GUIDE.md` — the text to paste verbatim; **this is the version already posted** to #17/#18 (no internal notes at the top; headings start at `##` so it nests under an issue comment)
- Companion: `../issue16-tcp-walkthrough-2026-12-05/` covers the LAN transport, which is the path
  most likely to work for him; this guide is the Bluetooth-side homework
- No screenshots: the switches are text-labelled and the guide says where they are
- `FOLLOWUP-snoop-log.md` — NOT posted. Separate file on purpose: it is a short reply to send only
  if the switches do nothing, and it asks for an Android `btsnoop_hci.log` (Bluetooth HCI snoop) if the switches do
  nothing. That is the measurement that would replace inference about what the app sends; the
  privacy caveat (the log contains other devices' traffic and possibly the station key) is stated in
  the guide, not just here.

Written 2026-12-05 after measuring on a Guardian that `claim_on_connect` moves a working station into
the untagged state and an ordinary connect clears it. That is why the guide puts the claim switch
last and warns against using it on a station out of reach.
