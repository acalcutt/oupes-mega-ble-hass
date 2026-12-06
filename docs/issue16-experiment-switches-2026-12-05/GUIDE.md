## The three experiment switches — what to do, in order

The new build adds three checkboxes that are off by default. They are not settings - they are
ways to poke the Bluetooth behaviour from your side, one hypothesis at a time. If you are willing to
run them, this is how: one at a time, never two at once, and turn each one back off before the next.

## Where they are

Settings → Devices & Services → **OUPES Battery Systems** → your station's entry → **Configure** —
on Home Assistant that is the **gear / cog button (⚙)** at the right-hand end of the entry row.

Scroll to the bottom of the form. Three checkboxes, all off by default:

1. **Experimental: replay app claim on connect**
2. **Experimental: send identity frames on this family**
3. **Experimental: send app keepalive pokes**

Leave both **Debug** boxes off — the diagnostics download already records what we need.

## Before you press Submit, every time

Clear the **Cleanergy email** and **Cleanergy password** fields. Your browser fills them in
automatically, and while they are filled the form tries a vendor-cloud login first; if that login
fails, the whole form refuses to save and your checkbox change silently does nothing. Empty fields =
no cloud login = the change saves.

You will know it saved because the dialog closes and the entry reloads.

## How to run one test

1. Tick **one** box. Submit.
2. Wait 5–10 minutes. The integration reconnects several times in that window.
3. Download diagnostics: Settings → Devices & Services → OUPES Battery Systems → the entry →
   **Download diagnostics**.
4. Untick the box. Submit (cloud fields cleared again) — same route: the entry's gear (⚙)
   → Configure.
5. Send me the diagnostics file. Tell me which box was ticked when you took it — the file records it,
   but saying it out loud prevents mix-ups.

Repeat for the next box only after the station is back to normal.

## What each one is testing

**Replay app claim on connect.** Sends the vendor app's own "claim this station" sequence, using the
key already stored for the entry, once per connect. This is the ownership handover the app performs
when it adds a station.

Measured on a Guardian on 2026-12-05: this puts a *working* station into the untagged state the
Mega 1s show, and an ordinary connect clears it again within about a minute. That is why it is a
switch and not something that runs on its own — and why I would run it **last**, not first.

**Send identity frames on this family.** Sends the account-identity frames even on families that
normally do not use them. On a Guardian this changes nothing (it already sends them). It only does
something on the Mega family, which is why it is interesting for your Mega 1s.

**Send app keepalive pokes.** Sends the two small "still there?" frames the app sends. The theory
under test: your units drop the Bluetooth link every ~28 seconds, and maybe the app avoids that by
poking the station this way.

## What I look for in the file

- `options` — which switches were on when it was taken (all three are listed)
- `connection.opcodes` — `cmd2_resp` present means the station answered with readable, tagged
  frames; only `cmd1` / `continuation` means it is still answering with the block we cannot read
- `connection.values_applied` — 0 means nothing was parsed; anything over 0 means values are landing
- `connection.exchange` — the TX labels. `claim#1…26` appear only when the claim switch fired;
  `poke` / `poke_first` only when the poke switch fired. This proves the switch really ran.

## If something goes wrong

The station going `unavailable` or all sensors going `unknown` after a test is recoverable: untick
every experimental switch, Submit, and wait a minute — on a station in reach, the next ordinary
connect restores it (measured twice on 2026-12-05).

**Do not run these on a station you cannot physically reach.** If a unit is at a second home and
only reachable over a VPN, wait until you are on site. Unexpected station states are not worth a
site visit.

## If you'd rather not

Entirely reasonable. None of them is required for the LAN transport, and that is the path most likely
to give you working Mega 1 data. These switches are only for chasing the Bluetooth behaviour.
