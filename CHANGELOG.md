# Changelog

## master

* _...Add new stuff here..._

## 2.2.0 - 2026-12-30

* **2.2.0 is the first stable release of the 2.2 line** - the same code as 2.2.0-beta.12; the full
  detail of every change is in the beta sections below. The main points:
  * **Stations:** Mega 1 multi-packet replies decode correctly (Battery Charge no longer misreads or
    sticks at 32 %); Mega 2 Pro "Total Input Power" no longer repeats a stale charge figure; a
    station that advertises `WP` gets the account-identity AUTH even when its product id is filed
    under another family (the `xLtGhT` Mega 2 V2 / S2 V2 case); the LAN session fills attributes
    Bluetooth never sends.
  * **Bluetooth reliability:** the AUTH sequence is chosen from evidence (catalog, then the
    advertised family) and refused when unknown instead of guessed; a dropped link is retried
    after 2 s instead of 30 s; the HCI disconnect reason is recorded; with poke keepalive on the
    app's poke frames repeat while the link is held; a queued switch or setting write goes out at
    once; a refused pairing raises a repair issue in continuous mode too; a second config entry
    for the same station is refused.
  * **DC 800 alternator charger (`5cY3Mf`):** its own `charger` series with no power-station
    controls; its dpid 201-218 fields mapped (Charger Mode, Start Work, External Battery Voltage
    and Current, Reverse Charge Power, Maximum Output Power, Starting Voltage, Connected Station
    Voltage, Standby Timeout); controls for the writable ones (208, 209, 218 and an experimental
    Start Work switch on 202 - the station has not applied these writes in field testing so far);
    old power-station rows hidden on upgrade.
  * **Entities and reporting:** retired entities come back on their own when their field starts
    reporting; the report button asks for the diagnostics file and the vendor-app screenshot up
    front, plus the three physical checks.
  * **USB output on `xLtGhT`** uses bit 3 (0x08) on the attr-1 bitmask instead of the Mega 0x04.

## 2.2.0-beta.12 - 2026-12-24

* **The USB output bit is per product id now: `xLtGhT` (S2 V2 / Mega 2 V2) uses bit 3 (0x08),
  not the Mega default bit 2 (0x04).** Issue #51's reporter confirmed the layout through the
  station's local cloud path (`oupes_local 0.8.3`): 1 = AC, 2 = car port, 8 = USB. Writing 0x04
  on that model toggles nothing, which is why its USB switch never turned the port on. The
  override lives in `protocol.USB_OUTPUT_BIT_BY_PRODUCT` and is applied in `switch._resolve`;
  every other model keeps 0x04.
* **The last orphaned DC 800 row (beta.8's "Reverse Charge") is hidden too.** The beta.8 key
  `reverse_charge_active` could not be renamed to `start_work_active` when the later entity
  already existed, so it stayed as an Unavailable row after beta.11 (issue #50, 2026-12-18).
  It is now in `CHARGER_UNSUPPORTED_KEYS`, so the hide pass disables it; the live Start Work
  sensor is unaffected.

## 2.2.0-beta.11 - 2026-12-17

* **The remaining power-station rows on a DC 800 are hidden.** After beta.10 the reporter
  still saw Silent Mode, Breath Light, Screen Timeout, Machine Standby and AC Output Standby
  as Unavailable rows: they are old *setting* entities created while the charger was filed
  under `other`, and `CHARGER_UNSUPPORTED_KEYS` only listed the output switches and port
  sensors, so the hide pass skipped them. Every station setting key is now in that set (the
  charger's own `charger_*` controls deliberately are not).

## 2.2.0-beta.10 - 2026-12-17

* **The DC 800's settings become writable controls.** Issue #50's reporter could read the
  charger but not change anything. The charger series now gets three number entities -
  Maximum Output Power (dpid 208), Starting Voltage (209) and Standby Timeout (218, minutes) -
  and an experimental Start Work switch on dpid 202. All four use the same Cmd3 dpid write the
  power-station settings already use, which is unconfirmed on this hardware until the reporter
  tests it; the app may use a command frame for Start Work instead. The queried-settings row
  stays empty, and the writable dpids are listed separately in `CHARGER_WRITABLE_DPIDS`.
* **Older DC 800 installs: the old power-station rows are hidden and the renamed beta.8 entity
  is carried over.** Issue #50's reporter updated to the charger series and still saw AC Output,
  Car Port, USB Output, Silent Mode, Breath Light, Screen Timeout and the standby numbers as
  `Unavailable`: the hide pass that disables rows a series no longer provides returned early for
  every series except UPS. It now runs for any series with an absent-field list. And the
  `reverse_charge_active` row created by beta.8 is moved to the renamed `start_work_active`
  unique_id, so it keeps its entity id and history instead of sitting beside the new "Start Work"
  sensor as another Unavailable row.

## 2.2.0-beta.9 - 2026-12-16

* **A switch or setting write now goes out at once on a live link instead of waiting for the
  next keepalive tick (up to 10 s).** Issue #51 reported output switches that flipped On and
  straight back to Off in the UI, with the port never actually switching. In continuous mode
  `queue_command()` only stashed the packet until the keepalive loop's next iteration, while
  the station's telemetry (every ~1 s) and the optimistic update overwrote each other before
  the write left. The loop now wakes immediately when a command is queued. Whether this
  station's firmware honours the USB/DC output bits at all is a separate question that the
  reporter's next diagnostics will answer.
* **DC 800 dpid 202 is "Start Work", not "Reverse Charge".** The reporter tested beta.8 and
  corrected the reading: 202 is On in any active mode and Off otherwise, not something specific
  to reverse charging. The entity is renamed from `reverse_charge_active` to `start_work_active`
  (label "Start Work"). The old name only ever existed in beta.8, so no one loses entity
  history. No value or scaling changed, and dpid 218 is confirmed as the standby timeout in
  minutes.

## 2.2.0-beta.8 - 2026-12-16

* **The DC 800 alternator charger's own fields now have sensors.** The reporter walked through
  the vendor app one setting at a time and compared frames, which maps its private dpid block
  (issue #50): charger mode (Charge / Reverse Charge / Maintenance), reverse-charge on/off,
  external battery voltage and current, reverse-charge power, maximum output power, starting
  voltage, the connected station's voltage and the standby timeout. These entities exist only
  on the `charger` series; the fields the reporter could not pin down (205-207, 210, 212, 213,
  215-217) stay unmapped rather than guessed, and there is still no start/stop control - no
  write opcode has been found yet.
* **A refused pairing now shows up as a repair issue in continuous mode, and a second entry for
  one station is refused.** Issue #48 turned out to be two config entries on one Bluetooth
  address: an older one the station accepted, and a newer one whose key it answered with
  `03 80 01 01 01` every time. Two things let that get this far. `_raise_refusal_issue()` was
  only called from the poll path, so a continuous entry produced 36 refusal frames and no
  explanation at all - it is now raised and cleared from the continuous keepalive tick too, and
  the flag resets as soon as a sequence parses. And the uniqueness check compared unique_ids
  exactly, so a lowercase discovery address and the same address typed in capitals were treated
  as different stations; every entry-creating path now compares the address itself,
  case-insensitively, and aborts with a message that points at **Configure** rather than telling
  anyone to delete and re-add.

## 2.2.0-beta.7 - 2026-12-15

* **A held BLE link that ends is now repaired in two seconds, and the file says why it
  ended.** Issue #51 reported a WP station that worked for about ten minutes and then went
  unresponsive for good. Three defects made that hard to see and hard to survive: the
  reconnect loop waited a flat 30 s after any drop (long enough for an idle station to stop
  advertising), nothing recorded the HCI disconnect reason (so "the station hung up" 0x13 and
  "the radio lost it" 0x08 looked identical), and the `poke_keepalive` option sent the app's
  poke frames once per connect instead of repeatedly. The ramp is now 2 s / 5 s / 10 s / 30 s,
  reset by any link that came up; `connection` carries `last_disconnect_reason` and a plain
  name for it; and with the option on, the poke burst repeats once a minute on a held link.
* **A DC 800 alternator charger no longer creates power-station controls.** It was catalogued
  under the generic series, so it got Car Port, AC Output, Breath Light, USB Output, Silent Mode
  and the standby timeouts - none of which that device answers - leaving eleven entities on
  `unknown` for good (issue #50). It is now its own `charger` series: no station settings, no
  output switches, no port power sensors. What it does publish (battery, temperatures, runtime,
  stored energy, charge mode) is untouched, and its own `201-218` block is still unmapped,
  pending the vendor-app screenshots the reporter offered.
* **A station that advertises `WP` now gets the account-identity AUTH even when the catalog
  files its product id under another family.** The product-id row for `xLtGhT` says S2 V2
  (series `other`), so a Mega 2 V2 owner whose unit advertises `WP` was sent the legacy (TT)
  AUTH: the station accepted the link, answered nothing, and every entity stayed `unknown`
  (issue #51). The advertised name is the station's own claim about which family it speaks, so
  it now outranks a non-Guardian catalog row; catalogued Guardians are unchanged, and an
  uncatalogued `TT` station still gets the legacy sequence.
* **The report button now asks for everything up front, in a list that cannot be scrolled past.**
  A short "What to attach" section (diagnostics file, plus the vendor-app screenshot when readings
  are wrong) sits directly under "What is wrong?", with the three-dot menu's *Download diagnostics*
  offered as the fallback when the written file's path cannot be reached; and a new "Quick checks"
  section asks the three questions that explain most silent stations - the phone still holding the
  Bluetooth link, an asleep station, or a different Cleanergy account. Issue #48 arrived without
  either file and without those answers, so every report now asks for them before we ask in the
  thread. The notification points at the checks as well.

## 2.2.0-beta.6 - 2026-12-11

* **The authentication frames are no longer chosen by a guess.** The integration picked between the
  WP (account identity) and TT (legacy) AUTH sequences from the product-id catalog alone, so any
  model missing from that catalog was silently treated as "not WP" and handed the TT sequence. On
  issue #41 a Guardian was briefly unlisted and received eleven TT AUTH frames every reconnect; it
  then stopped streaming telemetry and needed a power cycle. The choice now uses the catalog, then
  the family the station advertises in its Bluetooth name (`WP` / `TT`), and when neither
  identifies it **no frames are sent at all** - a repair issue explains why and asks for a
  diagnostics file. A missing sensor is recoverable; a station sent the wrong AUTH sequence is not.
  Nothing changes for any catalogued model.

## 2.2.0-beta.5 - 2026-12-11

* **Mega 2 Pro: "Total Input Power" no longer sits at a stale charge figure, and is named for what
  it is.** On that model (product id `LtQmdj`) dpid 21 is the AC charge power, and the station keeps
  repeating the last value after charging stops - measured at 914 W for twenty minutes with the plug
  out, and 331 W through a whole idle stretch. The sensor now publishes 0 when grid draw minus AC
  load is below the station's idle overhead (60 W on this model), and the station's own value
  otherwise; it never computes a charge figure. The entity is renamed **AC Charging Power** there,
  while its key and unique id stay the same, so entity ids and history are unaffected. Scoped by
  product id - every Guardian 6000, D5 V2, D5 V2 Pro, Mega 1 and Mega 2 behaves exactly as before.
  Also corrects the `SIGNED_ATTRS` note: a watt meter showed grid power negative means drawn from
  the wall, not exported, and the app shows that same reading as positive.
* **Report a problem now writes the diagnostics file itself, and says so when your model is not in
  our catalog.** One press produces `oupes_diagnostics_<entry>.json` in the Home Assistant config
  folder - the same redacted payload as the menu item, no user id, device key or openId - and the
  notification tells you the exact path, that nothing was uploaded, and that attaching it is your
  choice. If the file cannot be written the report still goes ahead and the notification says why.
  A product id the integration has never seen now gets a short section in the prepared issue saying
  that an unknown family is the safe default rather than a fault, so the thread does not open with
  "which model is this?".

## 2.2.0-beta.4 - 2026-12-09

* **The second half of the Mega 1 reply bug: Battery Charge could still stick at 32 %.** The
  2.2.0-beta.3 fix read the tagged stream but assumed the firmware always repeats the tag when an
  entry does not fit in a packet. It does not always: the same station also ends a packet with the
  tag and puts the *length* in the next one (`... 02 02 1e ff | 02` then `03 20 87 03 ...` is attr
  32 = 903). Dropping the carried tag there made the reader refuse the packet and fall back to the
  old one-byte-off path, so Battery Charge sat at 32 % for a whole night while the station counted
  22 -> 19 and the app showed the same; plugging in happened to switch the frame shape back. The
  reader now carries the fragment and lets the next packet decide - repeated tag means drop it,
  anything else means continue the entry - which matches every frame in all five captures (zero
  disagreement against the same packets parsed one at a time).

## 2.2.0-beta.3 - 2026-12-09

* **Battery Charge no longer misreads the Mega 1's multi-packet replies.** On a Mega 1 the station
  answers a Cmd2 read with an index-0 packet plus a continuation, and byte 2 of that first packet is
  the first entry's tag - the same byte a Cmd2 echo would occupy. The reassembly stripped it as an
  echo and then read the stream with the compact reader, so every entry was one byte off: the next
  entry's *attribute number* became Battery Charge's value. On issue #18 that meant 32 %, 21 %, 30 %
  and 80 % while the station was really sending 50-54 % (the LAN channel read 54 % at the same
  moment). Input power, temperatures and the external battery could be swallowed the same way, and a
  phantom `DPID 2` appeared. Reassembly now reads this firmware's tagged stream directly, per packet,
  and drops the incomplete entry a full packet leaves behind instead of gluing it to the next one.

## 2.2.0-beta.2 - 2026-12-08

* **The LAN session fills the attributes Bluetooth never sends.** Measured on the reporter's
  `2.1.5-beta1` diagnostics: `lan_session.dpids` contained `53/54/78/79/80` (the whole expansion pack),
  `7/8` (USB-A/USB-C watts) and `30` (runtime), none of which ever appeared on Bluetooth. Those sensors
  had never worked for him - the data was arriving and being discarded since 2.0.20 made that channel
  publish nothing. The LAN channel now publishes a value **only** for a dpid Bluetooth has never
  produced in this session, so anything that already works keeps a single source of truth (the two
  channels disagree on Battery Charge: 100 % combined versus 32 % internal pack).
* Diagnostics gain `lan_session.dpid3`, Battery Charge as the LAN channel reads it, so the 32 %/100 %
  question can be settled from a report.

## 2.2.0-beta.1 - 2026-12-08

* **Retired entities come back on their own.** The pass that hides entities for fields a station never
  sends was one-way: once an attribute had not appeared within 20 polls it was disabled for good, and
  the registry keeps that across updates and reinstalls. On issue #18 that verdict was reached while
  the decoder was dropping every frame, so seven sensors (AC Output Power, AC Output + Inverter, Main
  Unit Temperature, Total Output Power, USB-A/USB-C) were switched off and had to be re-enabled by hand
  after each update. They are now re-enabled as soon as their attribute reports, straight after a
  restart too. Entities the user disabled by hand are still never touched, and neither are fields a UPS
  never sends or sensors that ship disabled by default.
* **A silent decoder is no longer evidence about the firmware.** The retire pass does nothing until at
  least one attribute has been decoded.
* Diagnostics list, per channel, which dpids were seen - `connection.dpids_from_bluetooth` and
  `lan_session.dpids`, numbers only. Issue #18's overnight log showed the expansion pack's voltage,
  temperature and power never arriving over Bluetooth while the LAN session was answering, and this is
  what says whether those replies carry the pack.
* If you tested 2.1.5-beta1 over Bluetooth: its retire pass never ran there, so retired entities did not
  come back. Fixed.

## 2.1.4 - 2026-12-07

* The Bluetooth form suggests a station you once pressed **Ignore** on, too; 2.1.3 left it out.
* Live updates no longer start on a worker thread and log a stack trace ("live push requested off the
  event loop"): the delayed push, and the early Bluetooth release at Home Assistant shutdown, now run on
  Home Assistant's event loop directly.

## 2.1.3 - 2026-12-07

* Picking **Bluetooth (BLE)** in the add menu works again. Since 2.0.21 it showed an empty "Error" box,
  because the menu's Bluetooth option had no step behind it; LAN worked.
* A station is offered in **Discovered** again as soon as its entry is deleted, instead of after a
  Home Assistant restart. The Bluetooth form also suggests a station that isn't set up yet, not the
  first one again.

## 2.1.2 - 2026-12-07

* The integration's name in Devices & services and the add-integration list is **OUPES Power Station
  BLE** too (it said "OUPES Battery Systems"), so it matches the Marketplace and the discovery dialog.
  Display name only; config entries and entity ids are not affected.

## 2.1.1 - 2026-12-07

* The Marketplace name and the Bluetooth discovery dialog both say **OUPES Power Station BLE**: since the
  merge they said "OUPES Guardian 6000 V2 BLE", which read as one model to owners of every other station.
  Display names only; installs are not affected.

## 2.1.0 - 2026-12-07

* README: "Migrating from another copy" now moves installs from bandit8623's fork (and
  `HeedfulCrayon/...`) to this repository - it still told people tracking this one to switch away - and
  the obsolete "Upstream" section is gone, since the fork was merged here at v2.0.21. Remaining
  "this fork" wording now names the author or this repository. No code change.

## 2.0.21 - 2026-12-07

* This release comes from `acalcutt/oupes-mega-ble-hass`, where bandit8623's fork was merged with its
  history and authorship intact (#16); releases continue here. Installed from the fork? Add this
  repository instead - same integration domain, so it replaces the fork's copy in place.
* The report-a-problem button, the manifest's documentation and issue links, the issue templates and
  SECURITY.md point at this repository. Code owners: @bandit8623, @acalcutt and @HeedfulCrayon.
* The original Mega 1's settings replies decode correctly again. Their compact `[len][attr][value]`
  entries of length 2 start with the same 0x02 byte as the issue #18 Mega 1's tag, and the tag reading
  won: AC Output read as off (or landed on AC Output Power as 0 W), AC Output Control and Charge Mode
  were never set, and an unmapped setting turned into a phantom USB-C Output Power of 0 W. An 0x02 that
  can't be a tagged entry is now read as a compact length, and a whole unmapped entry in a cleanly read
  settings reply is skipped. Replaying 17 of the original captures (about 24,000 sequences) now gives
  the same values as v1.2.0 apart from one setting this integration doesn't map (attr 40).
* The issue #17/#18 Mega 1s' telemetry decodes fully over Bluetooth. Packets that start with the 0x02 tag
  were read as a Cmd2 echo plus a misaligned entry: AC Output Power was dropped as "phantom" attrs 89-97
  (it was the AC wattage one byte off), the 12 V / USB-C / USB-A outputs and Battery Charge were lost from
  those packets, AC Output read as off, and a phantom AC Output Power of 0 W appeared. A packet made only
  of well-formed 0x02 entries is now read as exactly that. Replaying akessel56's raw CSVs from both
  stations: AC Output Power 39-116 W (97 readings), USB-A 5 W and Battery 100 % appear, matching what the
  app showed.
* Settings in a single-packet reply reach their entities (screen and standby timeouts, battery limits,
  ECO settings, AC charge power): the decoder only accepted readings, so these were dropped unless a
  reply spanned packets.
* Runtime Left no longer counts a Mega 1's DC load twice. On the Mega 1, dpid 4 (Total Output Power) is AC
  plus DC - measured on two units - while on the Guardian it is AC only; the load is now AC from dpid 5
  plus the 12 V and USB outputs. The README documents dpid 4 and 5 per family; AC Output Power (dpid 5)
  is what the Cleanergy app shows as AC.

## 2.0.20 - 2026-12-07

* The LAN session keeps the session and publishes **nothing**. It exists so the station streams
  readable Bluetooth telemetry, but it also merged its own readings into the entities, and the two
  channels genuinely disagree on Battery Charge - Bluetooth reads 100 %, the LAN reply reads 32 %
  (the internal pack versus the combined total). Precedence rules were tried in 2.0.18 and the
  reporter still saw the value flip on 2.0.19. One entity with two sources is the bug, so Bluetooth
  is now the only source of values; since 2.0.14 decodes the 0x02-tagged frames, nothing is lost.

## 2.0.19 - 2026-12-06

* Sensor values survive a Bluetooth reconnect. Five of issue #18's captures give the same number:
  `last_disconnect_after_s` is 28.2 seconds in every one, with the vendor app open and closed, across
  five different builds - so the station drops a BLE connection on its own schedule and reconnecting
  is normal operation, not an error. Each new connection used to publish only what it had seen so far,
  which made every sensor blink to Unavailable for most of each cycle even though the values were
  already known. They are now carried across reconnects and expire on the stale timeout, so nothing
  older than that is ever presented as current. The pack slot marker (dpid 101) is deliberately not
  held, because holding it would attribute later frames to an old slot.

## 2.0.18 - 2026-12-06

* Battery Charge no longer flips between 100 % and 32 %. Measured on issue #18 with 2.0.17: every one
  of 131 Bluetooth frames read 100 %, while the LAN channel reported 32 % for the same attribute - and
  because a poll that happened to omit that attribute let the LAN value in, the UI showed 32 % until
  the next BLE frame. Any attribute Bluetooth has ever reported is now authoritative: the LAN channel
  cannot supply it at all. (The two channels genuinely disagree here - 32 % looks like the internal
  pack, 100 % the combined total - so preferring Bluetooth is also the honest choice.)

## 2.0.17 - 2026-12-06

* Expansion-pack values are held between frames. Measured on issue #18: ten pack frames in eight
  minutes while polling every 10 s, and each poll built a fresh per-pack dict - so the pack's entities
  flipped to Unavailable between frames even though the data was fine. They are now carried forward
  for the stale timeout, which is what "stale" already means for every other sensor.
* The LAN session no longer overwrites a fresh Bluetooth value. The two channels disagree on Battery
  Charge (100 % over Bluetooth, 32 % in one LAN merge, flickering in the UI), and a LAN value must not
  win over one Bluetooth is actively providing - it now only fills attributes Bluetooth is missing.

## 2.0.16 - 2026-12-06

* Diagnostics open with a **summary**: a plain verdict ("values are landing", "the station is
  answering but nothing parsed", "connected, station silent", plus "LAN session is not reaching the
  station" when that is the case), then version, transport, `values_applied`, notifications, attributes
  present right now, the LAN session's own counters and how many entities are not reporting. Issue #18
  produced files where one question needed four sections read in the right order; the summary answers
  it at the top, and everything below it is unchanged.

## 2.0.15 - 2026-12-06

* The LAN session now also asks for the car-port and USB watts (6, 7, 8) and the expansion-pack group
  (53, 54, 78, 79, 80). Measured on issue #18: in a 12-minute capture those attributes arrived only
  inside an 88-second window, while the vendor app was open - so the station either answers a query
  for them or only volunteers them to the app. The integration this protocol was copied from supports
  ten sensors and never asks, which is why it never showed them either. This is the cheap test of
  which it is; if it is the second, the pack is not reachable over this path at all.

## 2.0.14 - 2026-12-06

* The Mega family tags its telemetry with **0x02**, not 0x0A: `[0x02][len][attr][value]`. Those frames
  carried attrs 6, 7 and 8 - car port and both USB outputs - which is why exactly those three sensors
  never reported while everything else did (issue #18, measured 2026-12-06). The parser accepts both
  tags; the WP family keeps its own reader, because on that family 0x02 means a stream header.
* Misaligned reads can no longer invent attributes. The same capture produced phantom dpids 89-97
  when a value byte looked like a tag; entries are now only accepted for dpids this integration maps,
  which drops the phantoms and keeps every real attribute.

## 2.0.13 - 2026-12-06

* LAN session now matches the client that is known to work on this family (read from
  ryanbytes/ha-oupes-mega2, 2026-12-06): query groups `[1,3,4,30,32,51,105]` and `[5,21,22,23]`,
  asked every 3 seconds. Ours used different groups and a 20 s cadence, and the reporter's run
  produced bursts of values rather than a steady stream (his screenshots show different sensors
  unknown minutes apart). Reproducing a working client beats approximating one.
* LAN session records its transitions: `connects`, `disconnects` and `last_close` alongside
  `messages`/`attributes`, so a report can say whether the session is dying or merely quiet.

## 2.0.12 - 2026-12-06

* Optional **LAN session keeper** on a Bluetooth entry (default off). Reported and measured on a
  Mega 1 (issue #18, 2026-12-06): with the vendor app open on wifi and the phone's Bluetooth OFF,
  Home Assistant's BLE entities came alive - `values_applied` 270, `opcodes` gaining
  `cmd2_resp`/`cmd3_resp` - and went dead again when the app was closed. So the state the station
  needs before it streams proper telemetry is held by a *network* session, not by any Bluetooth
  frame. This keeps an equivalent subscription from Home Assistant and merges what it reads into
  the same snapshot the entities use. Read-only: it subscribes and asks for attributes, nothing is
  written to the station. Off by default, needs the station's own IP on your network.

## 2.0.11 - 2026-12-06

* Experimental switch `query_telemetry` (default off): also query the attributes that carry the
  readings. Every query this integration has ever sent is built from the settings list
  (41/45/46/47/49/58/63/105 on the Mega family); the readings (3/4/5/21/22/23/30/32) were assumed to
  be pushed by the station and were therefore never asked for. Measured on a Mega 1 (issue #18,
  2026-12-06): with the claim switch and a continuous connection, the station does answer queries
  with real values, so asking it for the reading attributes is the next thing to test.
* The "live push was requested off the event loop" message is gone from the log and became a
  diagnostics counter (`connection.live_push_offloop`). It fired 107 times in one report without ever
  naming a caller, because every call site already hops through `call_soon_threadsafe`; the hop is
  safe by construction, so the count belongs in the diagnostics file rather than the user's log.

## 2.0.10 - 2026-12-05

* The raw debug CSV no longer records outgoing payloads - only which frame was sent and how long
  it was. Those frames carry the device key in clear, and the file is meant to be attachable to a
  public issue: diagnostics already kept TX to label + size for the same reason. Received frames are
  unchanged, because those are what analysis needs.
* Experimental switch `token_auth` (default off): sends the vendor app's token-bearing AUTH
  (opcode `0xA3`) at connect. The app always has a token, so that is the frame it sends when it
  talks to a station - and an app session is the only behaviour seen to make a Mega 1 answer with
  readable frames (issues #17/#18).

## 2.0.9 - 2026-12-05

* Renamed to **OUPES Battery Systems**. The old label ("OUPES Guardian 6000 V2 BLE") was set when
  this fork only claimed the Guardian, and it has been wrong for a while: the integration also
  drives the Mega family, the UPS family and expansion packs, and now speaks two transports. Display
  name only - the domain stays `oupes_mega_ble`, so entity ids, unique ids and automations are
  untouched.
* The add flow's second choice is now labelled **LAN (TCP port 5555)**, and says which family it is
  proven on and that the port must be reachable. Labelled by capability rather than by a model list:
  TCP is proven on the Mega family and unverified on Guardian / D5 V2, and a model list would promise
  something we have not measured. A guard test fails if the label ever names individual models.
* The options dialog title is now plain "OUPES Options" instead of naming one build.

## 2.0.8 - 2026-12-05

* **Local-network (TCP) transport**, offered as a second choice when adding a station. The station
  runs its own server (port 5555 by default) that answers newline-delimited JSON keyed by the same
  attribute ids the Bluetooth protocol uses, so every existing entity works unchanged. This exists
  because the two channels fail independently: on the Mega family in issue #16 the Bluetooth link
  answers with a status block that parses to nothing while the same station reads fine over TCP
  (proven by a second integration working there). No existing entry changes: they carry no
  transport key and resolve to Bluetooth.
* The report button's notification now carries a real URL. The message was plain string concatenation,
  so `{url}` shipped literally and every click navigated nowhere; the two placeholder-carrying fragments
  are f-strings now, pinned by a guard test. The notification and the prefilled body also carry an
  open-issue search for this station's fingerprint, so a repeat report lands as a comment on the
  existing issue instead of a duplicate.
* External-battery entity groups are created only once a slot has actually carried data. The coordinator
  pre-seeds slot 1 as an empty dict, and creating entities on key presence put phantom Unavailable rows
  on stations with no expansion packs.
* Three experimental per-entry switches, default off, for field-testing what flips a station from the
  untagged broadcast to tagged unicast frames: `claim_on_connect` replays the vendor app's claim
  sequence with the entry's key, `force_identity` sends identity frames on families that do not use
  them, `poke_keepalive` sends the app's keepalive frames. Diagnostics record which were on.

## 2.0.7 - 2026-12-05

* Diagnostics carry `connection.exchange`: the last 24 events of a connection, in order, as
  `{t, dir, label, len}` - the init frames we send, the keepalives, the settings queries, and every
  frame received, each with its offset in seconds from the moment the link came up. **Labels and
  sizes only: TX payloads are deliberately not recorded**, because the init frames carry the user id
  and key; a test asserts no payload field can appear and that neither value leaks.
  Why: a 2026-12-05 report showed a station answering exactly one 20-byte frame per connection and
  then going quiet, and deciding whether that was a query problem or a protocol problem required the
  user to enable debug logging and attach a log file. This answers the same question from the same
  one-click diagnostics download, for every future report.
* The frames in that report were also decoded far enough to establish their shape: `01 80` header,
  three command bytes, three 4-byte little-endian values, two flag bytes, and a **CRC8/0x07 over
  bytes 0..18**. That is a fixed status block rather than a tagged TLV stream, which is why the
  existing parser - which looks for a `0x0A` tag or a Cmd2/Cmd3 echo byte - rejects every frame.
  Mapping those values to dpids needs the exchange record above, so this release does not guess.

## 2.0.6 - 2026-12-05

* Diagnostics carry `connection.recent_rx`: the last six frames the station actually sent, in hex
  with packet index and length, capped at about 200 bytes. RX only - the user id, key and openId
  travel host to station and are never received, so no credential can appear in it. Added because a
  2026-12-05 report showed frames arriving that the parser rejected (`notifications 4`, `bytes_rx
  80`, `sequences_parsed 0`) and the only way to see the wire format was to have the user enable a
  CSV log and find the file.
* New warning when the station speaks a format this build cannot decode: 20 or more notifications
  with zero sequences parsed says so once and points at `recent_rx`, instead of leaving it to be
  inferred from counters.
* `connection.last_disconnect_after_s` records how long the link survived before dropping, so a
  two-second drop and a ten-minute drop are no longer the same entry in a report.
* **A station family that does not use an identity is no longer given one.** The interactive step
  was already gated on the Guardian family, but the cloud-login path stored the account identity for
  any station - which is how the Mega in issue #16 ended up carrying a derived identity it never
  used and could not use. The decision now lives in one tested helper, `series_wants_identity()`,
  used by the coordinator and the config flow alike.

## 2.0.5 - 2026-12-04

* **Fix: a Mega / TT station is no longer sent Guardian AUTH frames.** `build_init_sequence()`
  switches to the account-bound `config-net-info` frames whenever an open_id or user_id is present,
  and this fork mints an identity for every station - upstream only stores a user id when the user
  types one on the WP path. A `TT` install therefore had AUTH frames written to it on every connect.
  Reported shape (issue #16, Mega 1, product `O44A5o`): link accepted, keepalives sent,
  `notifications 0`, `bytes_rx 0`, link dropped, no BLE error - silence rather than a decode
  failure. The gate now lives at construction: only the `guardian` series passes an identity
  through. Existing entries are fixed by upgrading; no re-add is required.
* A silent link is now named instead of looking healthy: one WARNING per connection once three
  keepalives have gone out with zero bytes received, and `connection.station_silent` in diagnostics.
  This was the failure mode that showed `connected: true`, entities Unknown, and no error anywhere.

## 2.0.4 - 2026-12-04

* `reconnects` now means every re-establishment, and `disconnects` is counted explicitly. Until now
  `reconnects` was only incremented in the BLE error path, so a radio move, a proxy reboot or a
  dongle death left it at 0 while the link was actually churning - a file reading
  "connects 40, reconnects 0" would look healthy after 39 drops. Measured need: a 2026-12-04 probe
  saw the station re-choose its radio twice with `reconnects` stuck at 0.
* `reconnects` is derived from `connects` rather than incremented by hand, so it cannot drift out of
  sync with the connect count.
* `link_uptime_s` is reported, so "up for 4 s" and "up for 9 h" are distinguishable in one line.
* Known imprecision, stated rather than hidden: a connection that aborts before notification
  subscription succeeds does not fire the disconnect callback, so right after a restart
  `connects - disconnects` can briefly exceed 1. Steady-state churn detection is unaffected.

## 2.0.3 - 2026-12-04

* Diagnostics carry link telemetry: connected state, connects/reconnects, keepalive cycles,
  notifications received, bytes, packet sequences parsed vs empty, values applied, an opcode
  histogram, the last BLE error and how long ago the last frame arrived. "Connected but silent",
  "arriving but unparseable" and "dropping the link" used to look identical in a report - measured
  on 2026-12-04, from a file that showed 39 silent entities and could not say which of the three
  it was. Verified on a live link: 2624 notifications, 524 sequences parsed, histogram populated.
* Diagnostics keep only the vendor prefix of the hardware identifiers: the address shows as
  `C0:5D:89:xx:xx:xx` and the derived device id as `933ea0********`, with a test asserting the full
  values never appear.
* The counters start when the link connects, so nothing has to be enabled or left running first: a
  diagnostics download a minute after setup is enough.

## 2.0.2 - 2026-12-04

* **Diagnostics now include the attribute map.** Every report that says "X is unknown" needed the
  same missing datum: which dpids this firmware actually sends and what they carried. The download
  now carries `attributes`: the last poll's dpid -> value map, the dpids seen this session (split
  into numeric dpids and per-pack keys), the poll count, and which external-battery slots reported.
  Verified on the live station: 45 values in the last poll, 49 dpids seen, 3 battery slots, and
  confirmed that neither the device key nor the user id appears in the file.
* Two crashes this exposed on the live box are fixed and covered by tests: the attribute map and the
  coordinator's seen-attribute set mix integer dpids with string keys, so sorting them raised
  "'<' not supported between instances of 'str' and 'int'".

## 2.0.1 - 2026-12-04

* **Entity ids are repaired, and the rule is now enforced.** Entity ids are slugs of the display
  name, so improving a name in a release moves the id - and every automation, dashboard and history
  reference with it. Ten entities moved between 1.4.41 and 2.0.0; three of them were only found on a
  dashboard as "Entity not found". `CURRENT_TO_LEGACY_OBJECT_ID` now maps today's suffix back to the
  one users already have, applied at setup, so a re-add (which recreates ids from current names)
  ends up with the ids your config expects. Verified by breaking three entities on purpose and
  watching the migration restore them.
* **A guard test fails the build if an entity is renamed again without a mapping entry**, which is
  the only thing that stops this class of breakage recurring.
* Documented: an entity id has two inputs - the device name (prefix) and the entity name (suffix).
  Renaming the device renames every entity; the suffix migration cannot repair that, so the device
  name is part of the identity too.
* Tests: 476 pass, including the double-rename case (`estimated_runtime_left` contains
  `runtime_left`, which renamed it twice during the test - caught and fixed).

## 2.0.0 - 2026-12-04

**Pair a station without the Cleanergy app.** Everything below was measured on a Guardian 6000 V2
(`WP`, `95haDY`, firmware 1.2.0) on 2026-12-03/04; the claim sequence, the 187-byte AUTH and the
task field map are single-unit evidence and are unverified on other families.

* **Claim without the vendor app.** The app's 26-frame sequence is reproduced exactly - two hello
  packets, a nine-chunk claim, the 153-byte AUTH a claim uses (not the 170-byte form a paired
  connection uses) and three pokes - and pinned to the capture by
  `tests/test_claim_app_sequence_capture.py`. A factory-reset station accepted a claim carrying a
  generated key and no account identity at all. `APP_CLAIM_SEQUENCE` had existed as dead code; it is
  now wired, which is what made the difference.
* **Pairing results are truthful.** `PairingResult.REFUSED` covers the station's `03 80 01 01 01`
  answer, a mid-cycle link drop returns `CONNECTION_FAILED` instead of a blanket `TIMEOUT`, and
  `SUCCESS` logs which signature produced it. A station that refuses the stored pair now raises a
  repair issue naming the station instead of leaving 60+ entities `unavailable` with no explanation.
* **Read-only cloud mirror, opt-in.** Firmware version, firmware-update availability and the
  account's scheduled-task list, refreshed every 30 minutes. The account credentials are stored only
  when `remember_cloud_login` is enabled, and the session is *refreshed* rather than re-created -
  the old pattern logged the owner out of the vendor app on every poll.
* **Entity identity survives a re-add.** `unique_id` is keyed on the station's MAC instead of the
  config entry id, with a one-time in-place migration for existing installs. Recovery for a broken
  station is **Reconfigure**, never remove-and-re-add: that path renamed 116 entities and broke 112
  references in one measured case, because entity ids are built from the device name.
* **WiFi frame decoded, not yet used.** `build_wifi_payload()` reproduces the app's `0xA3`
  provisioning frame (SSID at offset 2, PSK at 34); the two trailing fields are unidentified, so it
  is dormant rather than guessed.
* Tests: 476 pass, including 5 for the identity migration and 2 that fail the build if the tree
  moves past a tag without a version bump.

## 1.4.41 - 2026-12-02

* **Entities for fields the firmware never sends are no longer created at all.** A new model used to
  show `unknown` for every register its firmware omits - the UPS 1200 report (issue #7) is the
  example: eleven entities that could never report. Attribute-backed sensors and binary sensors are
  now created the first time their attribute actually carries a value, so a model only ever shows what
  it sends. This replaces per-model knowledge with one rule that works for hardware we have never
  seen. Existing cards stay as they are; a field that reports appears within the first poll.
* **Retired rows from older versions get cleaned up**, conservatively: an entity created by a previous
  version whose attribute has not appeared in 20 polls *and* 60 minutes of uptime is disabled (hidden,
  history kept, reversible) - but only if the station is still reporting (a successful poll within
  10 minutes), so a station that has been unreachable is never judged on a partial view. Fields that
  firmware omits rather than zeroes - grid, solar and total input, remaining runtime - are on a
  never-retire list. Every retirement is logged by name.
* **UPS 1200 / UPS 1800 create no expansion-battery entities.** Those models have no expansion port,
  so the per-slot sensors were six permanent `unavailable` rows (#7 follow-up).

## 1.4.40 - 2026-11-30

* **A "Report a problem" button that fills in the issue for you.** Pressing it composes a GitHub
  new-issue link with the integration version, model, product id, series, options, the station's
  address shortened to its last two octets, and the list of entities that are silent right now - then
  drops that link into a local notification. **Nothing is sent anywhere**: the integration never
  phones home, and the issue is created only if the user clicks through and submits it. The user id,
  device key and openId are never rendered into that text; they are the station's BLE credentials and
  a GitHub issue is public.
* **Diagnostics now list the entities that are not reporting.** `entities_not_reporting` gives the
  count and up to 40 `entity_id=state` pairs, so "X is unknown" reports can be answered without a
  second round trip. Entity ids only - no values, nothing identifying.

## 1.4.39 - 2026-11-30

* **A byte-swapped battery limit no longer makes the station charge on-peak.** On a G6 V2, dpid 66
  ("Battery Limit - Discharge (Lower)") arrived as **167772160** - `0x0A000000`, which is 10 shifted
  24 bits, the same byte-order fault already handled for the expansion-pack count. The TOU policy
  compares the pack's SoC against that entity for its "at or below the hardware floor, charge
  regardless of tariff" override, so `86 <= 167772160` was always true and the station charged
  straight through the 17:58-21:02 peak at 95 %. Every `%` number entity now passes through
  `sane_percent_limit()`, which recovers the top-byte form (167772160 -> 10) and refuses anything
  that is not a plausible percentage instead of publishing it.
* **Upgrades hide entities the model no longer reports, instead of leaving them `Unavailable`.**
  1.4.37 stopped creating eleven fields on the UPS 1200/1800, but registry rows created by older
  versions survive a reload and stay `Unavailable` for ever - Home Assistant never retires them.
  Setup now disables our own orphaned rows for that series (`disabled_by: integration`), logging one
  line per entity. Nothing is deleted: the entity and its history stay, they simply leave the UI, and
  a firmware that starts reporting the field later finds the history still attached. Other series are
  untouched.

## 1.4.38 - 2026-11-30

* **Test-only fix for 1.4.37's CI.** `tests/test_ups_series_unsupported.py` imported the integration
  package, whose `__init__` pulls in `homeassistant`; the suite's standalone runner (`python
  tests/test_*.py`, no conftest, no HA stubs) therefore failed on both Python versions. It imports
  the `const` module directly now. No integration code changed since 1.4.37 - same behaviour, the
  test job just goes green again.

## 1.4.37 - 2026-11-30

* **The pairing-code repair shows the code.** It asked the user to type their five-digit code to
  confirm they had saved it, but nothing ever displayed it - the issue text pointed at *Configure*
  instead - and a fixable repair cannot be dismissed. Anyone who had not written the number down was
  stuck with a repair they could neither complete nor ignore. The code is still absent from the
  issue data (that is persisted in `.storage/repairs` and can surface in diagnostics); it is shown in
  the fix dialog, which is rendered on demand.
* **UPS 1200 / UPS 1800 no longer create entities their firmware never reports.** Eleven entities -
  AC/Car/USB output (binary sensors and switches), DC 12V output, expansion battery count and
  grid/solar/total input power - read `unknown` for ever on a UPS 1200, on 1.4.23 and 1.4.35 alike,
  because that model's payload carries none of those fields. Disabling them by default would have
  made users enable an entity just to discover it can never report, so they are **not created on the
  `ups` series at all**. Every field the unit does send is unchanged, and other series are untouched.
  Existing entries keep their old registry rows, which turn `unavailable` - delete them if you want
  them gone.

## 1.4.36 - 2026-11-30

* **Re-pairing releases the station's Bluetooth link before it claims.** A `WP` station serves one
  BLE client, and with continuous connection enabled the coordinator holds that slot - its
  background task even reconnects by itself ("reconnecting in 30s"). A claim started from
  *Reconfigure* therefore competed with this integration for its own station; at the unit the
  Bluetooth indicator went solid before the claim ran. The flow now unloads the entry first and the
  entry is reloaded when it finishes.
* **A failed re-pair brings the entry back.** Because the claim unloads the entry, a failure used to
  leave Home Assistant blind to the station until the next restart. The flow reloads it explicitly
  now.

## 1.4.35 - 2026-11-30

* **Capacity comes from the product id, not the firmware family.** A Mega 2 Pro reports product id
  `LtQmdj`, which the catalog files under the `WP`/guardian family - correct, because that is how it
  speaks the protocol - but it holds **2048 Wh** per unit, not the Guardian's 4608, so its stored
  energy read 4147 Wh at 90 % instead of 1843. The family flag stays untouched (it decides which
  entities and settings exist); only the nameplate changed.
* **UPS 1200: 369 Wh** (vendor spec 368.64 Wh, non-expandable LiFePO4), so its stored-energy and
  runtime sensors stop being unknown. The UPS 1800 shares the family and stays unknown rather than
  borrowing a number.
* `LtQmdj` is also named **Mega 2 Pro** now instead of "HP2500".

## 1.4.34 - 2026-11-29

* **Setup asks you to save the five-digit pairing code, and Repairs checks that you did.** On a `WP`
  station the device key is `md5(user ID)[:10]` and the station accepts no pair it did not get from
  the vendor app, so that number is the entire recovery credential - it re-adds Home Assistant after a
  rebuild or an integration reinstall with no app, account or internet. Setup shows it once and will
  not finish until the box is ticked; entries installed before this release get a fixable repair that
  asks for the digits you saved and clears itself only when they match. Neither text claims it can
  undo a factory reset or a removal from the Cleanergy app, because it cannot.
* **The code is also an entity, disabled by default.** `Pairing Code`, diagnostic, off unless you
  enable it - so it does not sit in everybody's recorder database or turn up in dashboard screenshots.
  It reads a stored value, so it stays available when the Bluetooth link does not.
* **Diagnostics no longer hand out the pairing pair.** New `diagnostics.py`: user ID, device key and
  openId are redacted, while `identity_source`, a `key_derives_from_user_id` boolean and a one-digit
  `user_id_hint` stay - which is what a bug report needs and a public issue should not get.
* **The Configure field says where the number lives.** *Cloud userId* now explains that it is the
  five-digit account number from the app's Profile -> Settings cog, not the email.
* **Grid input power can read negative.** A Mega 2 Pro reported 4,294,967,196 W while exporting in EPS
  mode: `2^32 - 100`, i.e. the decoder reading -100 W as unsigned. Attr 22 is sign-extended now;
  total input (21) and solar (23) stay unsigned on purpose, so an impossible value there stays visible.
* Housekeeping: the Repairs error string sits on `fix_flow.error` where hassfest expects it, the issue
  card's text lives on the fix-flow step (an issue cannot carry both `description` and `fix_flow`),
  and the diagnostics test runs standalone the way CI runs every test file.

## 1.4.30 - 2026-11-29

* **Grid input power can now read negative.** A Mega 2 Pro reported **4,294,967,196 W** while
  exporting in EPS mode (issue #2). That is `2^32 - 100`: the station sent -100 W and the TLV decoder
  read the little-endian value as unsigned. Attr 22 is sign-extended now. Total input (21) and solar
  (23) stay unsigned deliberately - they are sums of sources and have only been seen at or above zero,
  so a value near 4.29e9 there means a different bug worth seeing rather than one to mask.
* **A diagnostics download.** Settings â†’ Devices & Services â†’ OUPES â†’ â‹® â†’ *Download diagnostics* now
  returns the entry's shape with the pairing pair removed: user id, device key and openId are
  redacted, `identity_source` and a "key derives from the user id" boolean stay, and a one-digit
  `user_id_hint` distinguishes "no user id on this station" from "the owner cannot find it".
* **The Configure field says where the number lives.** *Cloud userId* now explains that it is the
  five-digit account number from the app's Profile â†’ Settings cog, not the email, and that TT (Mega)
  stations do not use one.

## 1.4.29 - 2026-11-28

* **The Adjust-mode interlock is now visible on the entity itself.** Home Assistant has no per-entity
  help text, so `AC Charging Power` carries a `note` attribute saying the rear switch must be in
  Adjust, that a write on Maximum/Fast is silently ignored, and what the app's own slider range is.
  Number descriptions gained an optional `note` field for this; other settings can use it later.
* **Corrected a wrong README line**: "with it on Fast ... this does not affect anything this integration
  exposes" stopped being true in 1.4.28, when register 106 became an entity. It now names both affected
  settings (AC Charging Power 106, Energy Backup Reserve 60) and describes the silent revert.

## 1.4.28 - 2026-11-28

* **AC Charging Power as a number entity (register 106, watts).** The app's AC Charging Power screen
  showed 900 W and register 106 read 900; writing 1200 from Home Assistant moved the app to 1200 W, so
  the mapping is 1:1 in watts in both directions. Range 200-3600 W, step 100: the app narrows its own
  slider to 200-1800 W on a 120 V feed and doubles it on 240 V, so the entity allows the wider range and
  lets the station clamp what the feed cannot supply.

  One thing it cannot do: the station only accepts this write with the unit's **rear physical switch in
  the Adjust position**. With the switch on Maximum the write is ignored, and that is a hardware
  interlock, not a limitation of the entity - documented in the settings table.

  Also queried now: 113, which mirrors 106 (not yet confirmed to track writes).

* Yesterday's note that 106 read 900 while the app showed 1800 W was a comparison of two different
  screens (fast-charge vs Adjust), not a scale factor. `docs`/settings map corrected.

## 1.4.27 - 2026-11-28

* **The three battery limits now sit next to each other in Home Assistant.** The device page sorts
  entities alphabetically by name, so `Lower Discharge Limit` (L) and `Upper Charge Limit` (U) were
  separated by everything in between. Renamed, display names only:

  | was | now |
  |---|---|
  | `Energy Backup Reserve` | `Battery Limit - Backup Reserve` |
  | `Lower Discharge Limit` | `Battery Limit - Discharge (Lower)` |
  | `Upper Charge Limit` | `Battery Limit - Charge (Upper)` |

  No register, key, `unique_id` or behaviour changed, and existing installs keep their entity ids -
  a rename only affects the generated id for a **new** install. Installations that renamed these
  entities by hand keep their own names and will not see this until the override is cleared.

## 1.4.26 - 2026-11-28

* **Per-pack voltage now says something when it has nothing to say.** The firmware only reports a pack
  voltage at 100 % SoC - 3,812 of 357,757 attr-78 frames in the owner's four-day capture - so the
  numeric sensor reads Unknown almost always and shipped disabled. A text companion,
  `External Battery N Voltage`, is now enabled by default and reads `53.02 V` when a reading exists
  and **`only reported at 100 %`** otherwise. Clearer than a blank row, and it does not pretend the
  field is an instrument. The numeric sensor stays available, still disabled by default.

## 1.4.25 - 2026-11-28

* **Energy Backup Reserve (dpid 60), Guardian only.** The percentage the station holds back for
  outages. Written from HA after enabling the feature in the Cleanergy app - the on/off toggle itself
  is app/cloud state and writes no BLE register, so the entity documents that step rather than
  pretending to control it. Its own help text warns the station charges from AC + solar below the
  threshold, which can mean buying grid power.

## 1.4.24 - 2026-11-28 (owner field data 2026-11-27 to 2026-11-28)

* **Time To Full (Reported) - attr 83.** The station answers "how long until
  full" itself and nothing read the field. In a four-day capture it counted down
  one unit per minute through a 66 %-to-100 % charge (114 -> 0) and read 0 in
  every non-charging state, so the entity says **Not charging** / **Full**
  rather than Unknown, driven by Battery Status so it can never contradict the
  sensor beside it. Guardian / D5 V2 only (`_GUARDIAN_ONLY_SENSOR_KEYS`): no
  Mega capture contains an attr 83, and a permanently-Unknown entity is worse
  than no entity - the same rule the WP-only sensors already follow.
* **Time To Full renamed by method, not circumstance.** `Time To Full Charge`
  is now **`Time To Full (Estimated)`** (inlet watts x measured efficiency,
  computed here) beside **`Time To Full (Reported)`**. Names only: entity_ids
  and their history are untouched, so the two remain directly comparable, and a
  disagreement between them is the finding rather than a rounding argument.
* **Per-pack voltage - `External Battery 1-N Voltage`, disabled by default.**
  Attr 78 was already decoded but only ever read as a runtime, so the millivolt
  band of that multiplexed field was discarded. `protocol.pack_voltage_v`
  publishes 44,000-58,500 as volts (53,025 -> 53.02 V) and refuses everything
  else: the 5,940 min charging/idle sentinel, the unidentified 8,000-30,000
  band, non-int and bool inputs. It ships disabled because the field is not an
  instrument: in the same four-day capture the pack sat at 100 % for 183,095
  attr-78 frames and reported millivolts in only 3,812 of them, in the same
  `cmd1`/packet-0 shape as the runtime, so there is no query that provokes a
  reading and its absence means nothing. Enable it for a full-charge check; use
  per-pack SoC for anything daily. No equivalent register exists for the main
  unit's own pack.

* **Energy Management for the Guardian 6000 V2** - three controls the app has had all
  along and the integration never did:
  * **Lower Discharge Limit (66)** and **Upper Charge Limit (67)**, both `number` 0-100 %.
    Verified on hardware in both directions: 0 -> 10 % and 95 -> 85 -> 100 %, each reflected
    in the Cleanergy app within a few seconds. The upper limit is the useful one - the
    **station enforces it itself**, so a charge ceiling no longer depends on Home Assistant
    being awake or on a relay behaving.
  * **Night Mode Window Start / End** (`time`, register 65). Decoded from the app:
    `65 = (end << 16) | start` in minutes from midnight; the app's 23:10 - 00:30 (+1)
    read back as `(30 << 16) | 1390` exactly. A write re-packs the pair, so setting one end
    never clobbers the other, and the end may wrap past midnight.
* **Night Mode (64)** and **Output Port Memory (27)** switches. The latter is a bitmask,
  not a boolean - 3 means AC + DC memory, 0 means neither - so the setting-switch
  description grew `on_value`/`off_value`; writing 1 would have silently dropped the DC bit.
* **Energy Backup reserve (60)** is read back for visibility. Its on/off toggle writes no
  register in 27-160 (tested with the integration running *and* disabled, so not a BLE
  contention artefact) and appears to be app/cloud state, so it is not exposed.
* Guardian-only throughout: `SERIES_SETTINGS` gating means every other series' entity list
  is unchanged. Nothing here is a power path - all of it is settings.
* README gained a settings table for the above, a "what the app offers but we do not" list,
  and two operational notes: the Cleanergy app cannot write while HA holds the BLE link, and
  the unit's physical switch must be on *Adjust* for the AC-side sliders to move.

**Upgrading from 1.4.23:** no entity_ids change. Two entities are new
(`Time To Full (Reported)`, and one voltage sensor per pack - disabled). On a
non-Guardian model only the voltage sensors appear.

## 1.4.23 - 2026-11-08 (owner field data 2026-10-29 to 2026-11-08)

* **State-of-charge plausibility guard.**  Combined Battery Reserve published
  `226,575,051 %` once every day or two, and every tap-through graph of it
  auto-scaled to the garbage and went unreadable.  The recorder's raw history
  holds the culprits from 2026-10-29 through 2026-11-08: `226,575,051 %`,
  `159,418,385 %`, `88,162,978 %` and four separate `134,300,3xx %` samples -
  one poisoned sample per affected hour, normal value on the next poll.  That is
  a 4-byte field read misaligned or truncated, not a battery that can exist.
  `protocol.pack_soc_samples` now passes every SoC candidate through
  `soc_is_plausible` (an int, 0-100) before any aggregate averages it, and
  `battery_reserve` holds the last plausible reading when a whole update is
  junk.  The entity publishes `soc_rejected_total` and a `guard` string, because
  a line held flat by a guard and a genuinely flat battery look identical from
  the graph.  Dropped, NOT clamped, and that is the load-bearing part:
  `stored_energy_wh` used to `max(0, min(100, soc))`, which laundered a corrupt
  `137 %` into a full 4,608 Wh pack - the Wh tank jumped, fell back, and every
  runtime / time-to-full built on that difference lied.  Raw per-pack mirror
  entities still show exactly what the station sent, as always; only aggregates
  are guarded.  New `tests/test_soc_plausibility_guard.py` pins both wrong
  behaviours the fork previously had (averaging garbage in, clamping it), and
  the `test_stored_energy_runtime.py` pin that demanded the clamp is re-anchored
  to the new semantics as `test_out_of_range_soc_dropped_not_clamped`.

* **New integration entity: `Inverter Self-Use`.**  The subtraction
  `AC Output + Inverter` minus `AC Output` standing on its own in watts - what
  the inverter burns making the outlets work - on the device page, under the
  same attr-1 gate as `AC Output + Inverter`: outlets switched off or ECO-asleep
  answers 0 W, not the idle constant.  Guardian-series only
  (`_WP_ONLY_SENSOR_KEYS`), on purpose: the loss curve is guardian-measured - 9
  battery-only discharge nights off the owner's 6000 W unit, median 139 W, 86.2 %
  battery-to-outlet, shipped curve inside +/-10 W across that unit's usual
  665-1405 W band - and an absolute watt curve does not port to a smaller
  station, so a Mega or D5 waits for a per-series curve rather than inherit a
  Guardian number.  It carries a `source` attribute saying it is modelled from
  the loss curve and not metered; there is no wattmeter on the logic supply and
  the number must never read like there is one.  Owner-local template sensor on
  2026-11-07, shipped here as an integration entity so it lands on the device
  page for everyone and not only for one dashboard.

## 1.4.22 - 2026-11-01 (owner-math ETA: usage + total input, no windows)

* **Owner-math primary (time-to-full).**  Owner directive 2026-11-01,
  watching a true ~6 h charge render as `8h 48m` through `22h 41m`:
  "it should be simple - base it off usage and total input, we don't need
  an hour of data to calculate this."  Right.  dpid 21 (everything
  entering the station) minus dpid 4 (house AC out) IS the charge rate;
  `CHARGE_PATH_EFFICIENCY` (guardian 0.89, fitted from the stored-Wh tank
  slope against net input on two live sessions: 0.85 and 0.93) turns it
  into pack-side watts.  Correct on the FIRST update of a charge session,
  tracks cloud edges and load steps live (field: 5h44m at 3.1 kW net, a
  cloud steps input to 2.7 kW and the ETA answers 6h32m within one
  update), no history windows to poison.  The meter/chord machinery stays
  verbatim as fallback for series without a measured efficiency or silent
  inlet registers.  Field-verified end to end 2026-11-01 05:34 UTC:
  displayed ETA == independent deficit/net-input cross-check.

* **Chord trough clamp (fallback path).**  The Wh chord's 30-minute window
  spans regime changes it knows nothing about: the rack discharged 70 min
  (tank FALLING ~1.5 kW), then transferred to charging at 4 kW.  For the
  chord's first half hour the oldest endpoint sat on the downhill leg, so
  a tank genuinely climbing at 2.9 kW produced a few hundred Wh across
  the V - a fake ~750 W rate, printing `86h 42m -> 21h 29m -> 19h -> 17h`
  and crawling back only as stale samples aged out (recorder-verified
  snap to `5h 54m` at 03:00 UTC).  Now when the window holds a fall, the
  oldest endpoint clamps forward to the trough: the chord integrates the
  RISE only, never the net across the V.  A pure-downhill window still
  returns None, leaving the meters / `Measuring` fallbacks untouched.

## 1.4.21 - 2026-10-25 (owner field reports: deep-bottom ETA lie + cold-start blind spot)

Two related time-to-full fixes, both born from owner field traces.

* **Meter priority over clamped registers.**  Below ~5% SoC the ETA could
  read hours while kilowatts poured in (`9h` at a measured 4.0 kW): the
  BMS freezes its SoC/stored-Wh registers during the bottom
  pre-charge/balance hold, so the v1.4.20 Wh-chord rate became a trickle
  while the pack-side watt meters told the truth.  New
  `protocol.meter_priority_w`: when a COMPLETE set of pack-side meters
  out-runs the inferred chord by >2x + 400 W, the meters win.  An
  incomplete meter set never overrides - the 2026-10-22 partial-set
  under-read (1.86 kW vs a true 2.9 kW) stays protected, with regression
  tests pinned to both field traces.

* **Cold-start provisional rate.**  After a full HA restart time-to-full
  answered `Measuring` for minutes while the main unit's AC net input
  plainly showed kilowatts flowing in - the Wh window had no history yet
  and the pack-side meter set was incomplete.  The main unit's
  net AC input (dpid 21 - dpid 4) now fills just that hole as a
  provisional rate, clamped to the rack ceiling and outranked the moment
  the chord or a complete meter set qualifies.  First ETA after a cold
  boot is now a real number, not a wait.

## 1.4.20 - 2026-10-24 (owner overnight soak, same 4-pack Guardian rack)

### Fixed
- **A pack that skips one BLE answer no longer deletes its ~3 kWh from every
  aggregate.** `stored_energy_wh()`/`average_pack_soc()` silently skip silent
  slots, so one missed dpid 79 reply blinked Combined Battery Reserve, Battery
  Energy Stored and the ETA by a whole pack.  The soak log caught the exact
  signature: `-8893 Wh / +8847 Wh` round-trips, 60 of them overnight.
  `merge_held_pack_socs()` keeps each slot's last SoC for 10 min (BLE blip =
  held; genuinely unplugged for 10 min = dropped, so real disconnects still
  move the total).  Aggregates - Combined Battery Reserve, Battery Energy
  Stored, the ETA's sample series - read the held view; per-pack raw entities
  still go Unknown the moment their pack stops answering.
- **`Time To Full Charge` sawtooth, the real root cause.** The soak captured
  468 ETA state changes with perfect doubling ladders - `2h -> 4h -> 8h ->
  34h -> 65h -> 99h` snapping back to `2h 50m` - on a rack charging steadily
  at ~1.7 kW.  Cause: SoC registers are INTEGER percents, so the stored-Wh
  tank is a staircase of 46 Wh steps, and `absorption_ewma_w` differentiates
  30 s pairs of it: between steps every pairwise slope is exactly 0, the
  median-clipped EWMA decays toward zero, and the ETA doubles once per poll
  until the next step lands.  Replaced with `absorption_chord_w`: the endpoint
  chord over a 7-30 min window integrates the steps instead of differentiating
  them, so the rate is steady whatever the quantization phase.  The 10-22
  meter-under-read case keeps the chord as primary over the meters; the
  meters stay the complete-set cold-start path; `Measuring` still answers
  while history is too short.

## 1.4.19 - 2026-10-23 (owner field case, same 4-pack Guardian rack)

### Fixed
- **`Time To Full Charge` no longer abandons the honest rate for the meters.**
  Owner field case 2026-10-23, a 4 h solar charge replayed from the HA recorder
  (248 samples, least-squares absorption 2671 W): the sensor displayed **10h42m
  against a measured 2h42m truth**, 25% of consecutive updates moved by 2 h or
  more, and the worst sample read 56h12m.  Three causes, all in the ETA path:
  - `absorption_ewma_w` mistook the Wh tank's own artifacts for lies about
    physics.  `stored_energy_wh()` sums only the packs that ANSWERED, so one pack
    skipping a poll cycle reads as ~700 Wh vanishing; and the tank is derived from
    integer-percent SoC, so two resyncs inside a single 30 s pair imply >10 kW.
    Any EWMA above `ABSORPTION_MAX_W` returned None, which silently handed the ETA
    to the instantaneous meters.
  - On a multi-pack rack those meters are not a charge rate: the main-pack input
    register reports 0-67 W while the rack charges (firmware quirk), and BLE
    answers packs in turn, so a cycle in which one of three externals replied
    summed ~800 W of a measured 2900 W.  `sensor.py` now requires **every known
    pack to have reported** before the meter sum may drive the ETA.
  - A config-entry reload emptied `energy_samples`, reopening the
    `ABSORPTION_MIN_SPAN_S` blind window exactly when the meters take over; an hour
    of samples now survives the rebuild (`_SAMPLE_MEMORY`, keyed by MAC, and a
    cache from a previous process fails the monotonic window check and is dropped).
  Artifacts are now removed where they are created - drop-hole sample pairs are
  skipped, spikes clipped and median-filtered - and an over-cap EWMA is clamped
  instead of refused, while a window that is *entirely* beyond physics still
  refuses as before (that invariant is `test_glitch_beyond_physics_is_refused`).
  Replaying the same recording: refused samples 59% -> 13%, median rate used
  5025 W -> 2940 W (truth 2671 W), median ETA error 133 min -> 50 min.
- **Refusal text is honest.**  The sensor said `Nearly full` at 57% SoC while the
  rate source was still warming up; it now answers `Measuring` until the deficit
  is genuinely under 400 Wh.

### Added
- `protocol.ttf_rate_hysteresis`: a candidate rate must disagree three
  consecutive times before it replaces the held one, so a one-sample artifact
  cannot move the displayed ETA while a real CV taper still tracks within ~90 s.
- `tests/test_absorption_artifacts.py` (6 tests) pins the reporting hole, the
  resync step, the still-refused counter lie, the hysteresis and the pack
  completeness gate.

## 1.4.18 - 2026-10-23 (owner field-test 2026-10-22)

### Fixed
- **`Expansion Battery Count` can no longer publish firmware nonsense.**
  Field case: a Guardian V2 pushed dpid 51 as 167,772,160 (0x0A000000 -
  byte-order garbage) straight onto the dashboard, overriding the honest
  slot-counted answer. dpid 51 is now trusted only when it's a possible
  number (0-8); any other value falls back to counting packs that report
  telemetry, and an honest 0 (packs switched off) still passes through.
- **`Time To Full` no longer trusts the instantaneous charge meters.**
  Field case: a charge the meters summed at 1.86 kW while the stored-Wh
  tank demonstrably filled at 2.90 kW; the ETA called an 84-minute charge
  "almost 2 hours" for its entire first half. The rate is now the EWMA of
  the station's own stored-energy slope (`protocol.absorption_ewma_w`),
  covering main + every external pack with the same inclusion rules as the
  sensor owners already audit, gated to evidenced-charging windows and
  backed by the old meter path for the first minutes after startup. The
  CV taper at the top of a charge is now tracked within minutes instead of
  flattering the ETA for half an hour. Tonight's soak CSV is a test fixture.

### Changed
- **`Estimated Runtime Left` renamed `Runtime Left`** - the sibling rename;
  matches what dashboard cards have been titling it since day one. Entity id
  unchanged; owner custom names untouched.
- **`Estimated Time To Full` renamed `Time To Full Charge`** - "Estimated" was
  honest but ate the dashboard tile; the refusal words (Full / Nearly
  full / Not charging) already tell the estimate's confidence. Entity id
  unchanged; HA keeps any owner-set custom name.

## 1.4.17 - 2026-10-21

### Fixed

- **`soc_slope_w` no longer reports 0 W while the battery is charging**
  when the firmware lies on the main-pack charge dpid (24): the main
  pack's share is now inferred from total input power minus the externals
  that are visibly charging. Verified against rack-scale field captures
  (0/1/3/6/8 expansion packs, main unit once).

- **SoC slope fallback for main-unit-only installs**: with no externals
  reporting, the fallback now gates on net input power instead of a
  non-zero charge register, so a lying zero no longer suppresses the
  runtime/charge-rate estimates.

### Changed

- **SoC sample recording throttled to one sample per 30 s.** The 1-2 s
  live-push cadence starved the 240-sample ring buffer below its own
  10-minute slope window, making the fallback fire on micro-movements.
  Live sensor pushes are untouched; only the slope history de-noises.

### Verified

- Live soak 2026-10-21: gridâ†’battery transition and the full 100â†’99â†’â€¦â†’70
  descent (8 h, ~13 min/%, monotonic, no adjacent-value jitter) on a
  Guardian v2 + 3-pack rack.

## 1.4.16 - 2026-10-20

### Added

- **`AC Output + Inverter` sensor** - the AC register plus the inverter's
  own appetite, from a piecewise loss curve anchored on measurements
  (57 W awake-idle from the 2026-10-20 BMS no-load day; owner-observed
  500/2100/4000 W points; 6000 W pinned at 85% efficiency by owner
  decision). AC switched off returns the raw register; an ECO-sleeping
  inverter has no overhead to report.

- **All device-page durations speak words now**: Estimated Runtime Left
  rendered as '69,138.00 s' on HA 2026.10 (the seconds-unit duration trick
  the frontend was supposed to prettify no longer is), and External
  Battery Runtime as raw '1,158m'. Both - and every slot runtime - now
  emit '19h 11m' text themselves. The numeric diagnostic 'Remaining
  Runtime' (raw firmware dpid 30, collapsed section) intentionally stays
  numeric history.

### Fixed

- **A blank `product_id` no longer silently loses every computed
  sensor.** Re-pairing a freshly power-cycled unit can discover it before
  its advertisement carries manufacturer data - the flow then correctly
  stores `product_id=''`, which resolves to series "unknown" at setup, so the series-gated entities (stored energy, both
  ETAs, battery status) were refused at creation - and HA's orphan sweep
  then deleted their registry entries permanently. Setup now falls back to
  the live BLE advertisement (the same source the config flow trusts) and
  self-heals the entry with the learned id. (Owner-hit 2026-10-20 after a
  device repair + entry reload; also required an active boot scan to warm
  the discovery cache, which is why the fallback persists what it learns.)

### Changed

- **`Estimated Time To Full` answers in words when it refuses numbers**
  (Not charging / Full / Nearly full) and formats real durations itself.
  Device-page `unknown` is not UX (owner rule 2026-10-20).

## 1.4.15 - 2026-10-20

### Fixed

- **Estimated runtime no longer refuses to exist at light loads.** Runtime
  math divided by output-register load only, which excludes the station's
  own awake-idle draw (measured: 57 W on Guardian V2, 8 h no-load day,
  BMS-energy route; invisible to every watt sensor). At filter-class loads
  that omission pushed the answer past the one-week honesty ceiling, so the
  sensor reported unknown while a correct number was one addition away.
  The measured idle draw is now a per-series constant (unknown series get
  0.0 - an unmeasured number never silently enters the math).

## 1.4.13 - 2026-10-19

### Fixed

- **Home Assistant can no longer be frozen by an unreachable station.**
  Config-entry setup used to await the first BLE poll with no deadline;
  when a proxy held a stale session the poll looped forever, bootstrap
  parked on "Waiting for integrations to complete setup", and the entire
  dashboard - including the automations meant to alert on it - never
  loaded. The first poll now gets a 90-second cap; past that the entry
  defers with `ConfigEntryNotReady`, HA finishes booting normally, and
  the integration retries in the background.
- **Debug CSV logging never touches the event loop.** All attr/raw log
  writes moved to Home Assistant's executor via a single `_csv_append`
  helper; file headers are created lazily on first write instead of at
  coordinator construction. HA 2026 was logging blocking-file-open
  warnings against the old code path.

- **Guardian 6000 V2 / D5 V2 DC sensors are named for the connector the
  owner actually has.** On `95haDY` the DC input sensors now read **DC XT60
  Power 1/2** (was "DC XT60 Input 1/2") and **DC XT60 Voltage 1/2** (was
  "DC Input 1/2 Voltage", renamed when dpid 115 shipped in v1.4.9) - one
  consistent vocabulary per device page. Other models keep the generic
  "DC Input â€¦" names: no product ID gets a connector name unless someone
  has looked at its case. Entity IDs and history are untouched (identity
  derives from the sensor key, not the name).

### Added

- **Three honest battery-intelligence sensors (Guardian / D5 family).**
  `Battery Energy Stored` (Wh) sums SoC Ã— 4,608 Wh nameplate over the main
  unit and every expansion pack reporting - the ceiling follows the
  hardware as packs are added or switched off. `Estimated Runtime Left`
  divides it by the **net battery drain** - all measured outputs (AC + 12 V + USB-C + USB-A; dpid 4
  alone is AC-only, proven from 170k logged packets), and `Estimated Time
  To Full` divides the deficit by *net* charge input (dpid 21 minus live
  load, so passthrough watts never flatter the answer). Both time sensors
  refuse rather than lie: idle loads, already-full, net-discharging and
  beyond-a-week horizons all report unknown - the failure mode that makes
  the firmware's own runtime read nonsense near full charge. Series with
  unverified nameplate capacity (Mega) get none of the three.
- **`Battery Status` text sensor** (Guardian family): Charging / Discharging / Full / Idle, computed from the
  same net-input math as the time sensors - so when they rightly report `unknown`, this one says why instead of shrugging., not removed.** It now lives in
  the device's Diagnostic section - still enabled, still logging history
  for comparison - but no longer sits next to the estimate that replaced
  it.

## 1.4.12 - 2026-10-17

### Fixed

- **The stop-time BLE release is now thread-safe.** Home Assistant can fire
  its stop signal while our listener callback runs on an executor thread;
  `hass.async_create_task` from a non-loop thread is rejected by HA 2026's
  frame guard, which silently skipped the disconnect. The visible stall
  this caused needs **two or more Bluetooth proxies within reach of the
  station**: observed in the wild when two overlapping restarts left the
  station linked to a *second* proxy, stopped advertising, and unreachable
  for 22 minutes (an HA-core reclaim gap - see
  `docs/HA-CORE-BLUETOOTH-RECLAIM-ISSUE.md`). Single-proxy installs share
  the skipped-farewell race but did not show this stall in practice;
  recovery there is normally prompt. The release now hands off via
  `loop.call_soon_threadsafe`, which is valid from any thread.

## 1.4.11 - 2026-10-17

### Fixed

- **The integration now says goodbye to the station before Home Assistant
  dies.** BLE is released at the very first moment HA begins shutting down
  (the stop bus event), instead of whenever the config-entry unload queue
  reaches us. On hosts with a short stop grace (the ~10 seconds a `docker
  restart` gives), the old timing could be outrun by the kill signal - the
  ESP32 Bluetooth proxy then kept a zombie GATT link, answered nothing, and
  every later connection failed with GATT errors until the proxy was power-
  cycled. Field-confirmed twice on 2026-10-17; the fix makes the restart
  race unreachable regardless of host grace settings.

## 1.4.10 - 2026-10-17

### Fixed

- **Mega installs no longer get two phantom voltage entities.** The DC input
  voltage sensors added in 1.4.9 keyed themselves to synthetic data keys
  (11501/11502) that only the Guardian/WP packed-power split can produce, but
  the sensors were not gated to that family - every Mega install created them
  and every Mega install watched them sit `unknown` forever. They are now in
  `_WP_ONLY_SENSOR_KEYS` alongside the two power sensors that got this gating
  in 1.4.7.
- **No sensor for a connector you do not have.** Any entity keyed to a derived
  split key (2301/2302/11501/11502) now stays unavailable until THIS station
  has actually reported that data. On the original Guardian 6000 (`oB6OKs`,
  one Anderson input, dpid 23/115 behaviour uncaptured) the split entities
  will be absent rather than permanent `unknown` rows.

### Added

- `docs/FIELD-TEST-ORIGINAL-GUARDIAN.md`: a ten-minute owner checklist that
  settles the three open dpid questions for the original Guardian, plus a
  draft path for the compatibility report it produces.
- Three regression guards (203 tests total) that fail the build if a derived
  key ships without family gating or a split entity renders on a station that
  never sent the data.

## 1.4.9 - 2026-10-16

### Added

- **DC input voltage sensors** (Guardian V2): the packed input-voltage field
  (dpid 115) is now split unconditionally into `dc_input_1_voltage` and
  `dc_input_2_voltage` â€” two unpowered inputs are a meaningful 0.0 V + 0.0 V,
  so there is no absurd-value gate and no misleading sum. Which half is which
  physical XT60 was established by the owner's unplug test on one unit; the
  wire itself never names a connector, and the docs say so.
- **Combined Battery Reserve** (`battery_reserve`): one sensor averaging main
  pack plus every external pack reporting this update (0-8 packs, silent
  slots skipped, zero treated as data). The math lives in the HA-free
  `protocol.average_pack_soc()` so it is unit-tested, not YAML-template
  per-house math.

### Changed

- **Guardian no longer publishes a USB/XT90 output switch.** Field testing
  (two enable-writes, multimeter across the USB ports) showed the firmware
  ignores group bit 2 on this series; publishing a control the device refuses
  teaches users the integration lies. The 12 V/car switch is labeled
  **DC Output** to match the single physical DC button on the front panel.
  Orphaned entities are filtered from setup; remove stale registry entries via
  Settings â†’ Devices â†’ remove service entries if present.

### Documentation

- README: app/cloud + HA/BLE coexistence â€” the one-client rule is Bluetooth
  only; the app over Wi-Fi and HA over BLE run side by side indefinitely.

## 1.4.8 - 2026-10-15

### Fixed

- **BLE proxy wedge after Home Assistant restarts.** Every config-entry
  reload or HA restart leaked the station's GATT connection onto the ESP32
  Bluetooth proxy: `async_unload_entry` never stopped the continuous task
  nor disconnected its BLE client, and the task's `finally:
  await client.disconnect()` was being cancelled before the disconnect
  could reach the radio. Two or three leaked slots exhaust a proxy's tiny
  connection pool and wedge BLE for *every* device on it (field-observed:
  station and two Yale locks all failing with `ESP_GATT_ERROR` /
  connect timeouts until the proxies were power-cycled). The coordinator
  now tracks the open client, `async_shutdown()` cancels the task *and*
  disconnects it with `asyncio.shield()` so the goodbye survives
  cancellation, and unload awaits it. Setup-cancellation also propagates
  unchanged instead of being converted to `ConfigEntryNotReady`, which had
  been holding a reload task past HA's shutdown final-write stage.

### Tests

- 3 new tripwire tests for the teardown contract (185 total).

## 1.4.7 - 2026-10-15

Live speed. On a continuous connection, Home Assistant now hears from the
station when the *station* speaks, instead of when this integration gets around
to asking. Field-tested on a live Guardian 6000 V2 against the running 1.4.5
install on the same box before a single tag moved.

- **Notification-driven pushes replace the 10-second heartbeat.** Every value
  the station sends over the open BLE link is published to HA within a short
  throttle window. Measured on the live station: entity updates that arrived
  every ~8-10 s now land every ~2-3 s - the station's own telemetry cadence,
  which is the floor no software can beat. Polled (non-continuous) mode is
  unchanged.
- **New user option: Live update throttle.** *Settings â†’ Devices & Services â†’
  your OUPES entry â†’ Configure (the cog)*, right under Poll interval. Range
  1-30 s, default 1, per entry. Field measurement: 1 s and 2 s cost the same
  HA-core CPU to two decimals (~0.25 %), so pick by feel.
- **Fixed: live pushes could run off the event loop.** The field test caught
  HA's own frame check warning that state writes were happening on an executor
  thread - a latent bug the heartbeat design had been living with. The push
  path now verifies its thread and hops to the event loop, with a one-time
  WARNING carrying the real caller stack. Zero violations since on the test
  box.
- **Fixed: `AttributeError: 'HomeAssistant' object has no attribute
  'async_call_later'`** in the deferred-push path (it lives in
  `homeassistant.helpers.event`). Caught during the same field test; it only
  bit the throttled pushes, which is exactly the kind of thing field tests are
  for.
- **README: Tuning section.** Every options-dialog field in one table, with
  the navigation written the way the UI shows it - including the cog.

## 1.4.6 - 2026-10-15

One behavioural change, warn-only: a hand-typed user ID that looks like a typed
placeholder now says so in the log at the moment it is accepted, instead of failing
later as a Bluetooth mystery. Nothing else moves; v1.4.5 installs upgrade in place.

- **Placeholder-shaped user IDs are named in the log.** The binding key is
  `md5(user ID)` truncated to ten characters, so a wrong typed ID still derives a
  perfectly well-formed key - the station refuses it about four seconds after AUTH,
  which reads exactly like a range problem. Now all three places that accept a
  hand-typed user ID (the account-number step, the manual identity step, and
  Configure/options) emit one WARNING explaining the shape problem and how to fix
  it. Cloud-fetched IDs are not judged: the vendor supplied those.
- **The check can warn; it cannot lock out.** Only strictly ascending or descending
  digit runs (`123`, `4321`) are flagged. Repeated digits (`999`) and short IDs stay
  plausible, and `0` keeps its "not set" meaning - a hard reject would be an account
  lockout for whoever holds the earliest account on the platform, which is the
  failure mode the v1.4.6 gap file argued about in advance.
- **The warning never echoes the number.** The user ID is the seed of that
  station's Bluetooth credential, so the log line describes the shape (`4-digit
  descending run`) and not the value - the same discipline as the field-name-only
  diagnostics in the cloud identity code. Pinned by a test.
- Docs: the second-user field test is recorded in the pairing section - a Guardian
  6000 V2 installed from scratch by a different user, over Bluetooth, authenticating
  with the same credentials they use to log into the official OUPES/Cleanergy app,
  paired on the first attempt.
- The three strict-xfail gap tests that drove this release were deleted with the
  fix, as `tests/test_known_gaps_for_1_4_6.py` instructed; they now stand as
  ordinary regression tests.

## 1.4.5 - 2026-10-15

Two behavioural fixes to the solar input data, both on the Guardian 6000 V2 / D5 V2
(product id `95haDY`). Nothing changes for other models.

- **Both DC inputs now report 0 W when nothing is producing, instead of `unknown`.**
  The split of attr 23 into two uint16 halves used to fire only when the combined value
  looked too large to be plain watts (>= 65536). Zero is not too large, so at night, on a
  cloudy day, or with nothing plugged in, the aggregate sensor published 0 W while both
  per-input sensors went Unknown. If your energy dashboard recorded gaps or a zero that
  disagreed with its own two halves, this was the cause - it was never a wiring fault.
  Once a field is known to be packed, 0 has exactly one decomposition, so the split is
  now driven by the product id, never by the reading. It is enabled for `95haDY` alone:
  the other WP-family ids have no capture proving their attr 23 is packed, and a wrong
  entry here writes a wrong number onto someone's energy dashboard permanently.
- **The two inputs are renamed on that product to `DC XT60 Input 1` and `DC XT60 Input 2`.**
  The connector type is reported by the owner of the unit tested here, not read off the
  wire, and it is attributed as such in the docs. Your `entity_id` does **not** change -
  identity is derived from the sensor key, not the name - so dashboards, templates and
  automations keep working and no history is orphaned. Only the display name changes, and
  a fresh install will slug its entity_id from the new name, so copy entity ids from your
  own Home Assistant rather than from a document. The two halves are independent readings
  that usually differ (captured pairs include 1999 W / 2001 W and 647 W / 2002 W); the
  only guarantee is that they sum to Solar Input Power. Which of the two identical XT60
  sockets is Input 1 is still unverified - shade one string and watch which entity drops.
- Docs: entity count is now stated as a rule (about 29 for the station plus five per
  expansion pack that reports) instead of one unit's number; a stale "10 minutes" stale
  timeout corrected to 15; claims about removing the station from the app, pairing
  timings, and firmware versions scoped to what was actually observed; the wire-format
  finding recorded (continuous telemetry uses TLV tag `0x0A`, so grepping a hex capture
  for a dpid finds matches that are not real).
- Shipped help: the `Cloud userId` route corrected to the entry's cog, then Configure;
  an unreachable orphaned string block deleted; the "go back" checkbox given the label it
  was missing.
- New guards, all sabotage-verified: flow steps and fields must have real labels in both
  string files; docs may not quote a stale timeout or poll interval; any line naming
  XT60 must carry its provenance; the per-product rename must stay keyed by product id
  and must not move `unique_id` off the sensor key.

## 1.4.4 - 2026-10-15

Text and defaults only. No stored key, step id, or config key changes, so existing
entries are untouched and nothing on a running station is affected.

- The pairing control that asked for an "account number" now calls it what it is: the
  **Cleanergy user ID**. Renamed in the pairing-method option, the screen title, the
  field label, and the surrounding help text, plus the log lines and issue templates
  that used the old phrase. There is no such thing as an account number in this system,
  and readers went looking for one in an app that never showed it.
- That field's help text now says where the number actually comes from, instead of
  leaving people hunting through the app for a screen that does not exist.
- Four error messages across the config and options flows told people the Cleanergy app
  shows the value "on the device's settings screen" or "in the account screen". Neither
  screen exists on the app as shipped, so the advice could not be followed by anyone. The
  affected strings are `cloud_identity_no_open_id` and `invalid_user_id` in both flows.
  They now name the two routes that were checked on a real install: the `Cloud userId`
  field under the entry's Configure dialog, and the vendor login response field `uid`.
- Quick Start: setup steps expanded to cover waking the station before the first connect,
  the cloud-login route to the user ID, what a successful setup looks like (about fifteen
  seconds, roughly 44 entities, DC inputs reading unknown while nothing is plugged in),
  and why entities can come up *unavailable*. The before-you-start box now includes
  turning the phone's Bluetooth off, since the first reconnect after the phone let go took
  18 seconds against 12 - not a malfunction, but a real effect worth knowing about.
- Documentation claimed a pairing route called "Specify manually" leading to an "Other /
  already-paired device" choice. Neither string exists in the integration. Replaced with
  the two real routes, checked against `config_flow.py`: add from the discovered device
  card, or type the Bluetooth MAC address into the manual dialog. Every control named in
  the docs is now one that ships.
- Front page: a new step telling you to **disable** the entry rather than delete it when
  you want the app back for a setting change or an over-the-air firmware update.
  Disabling releases Bluetooth and keeps the entities, so dashboards and automations
  survive the round trip; deleting costs them.
- Documented that `Cloud userId` only holds a value when the entry came through the
  email-login path. An entry made by typing a device key shows `0` there, which is not a
  fault.
- The terminology guard no longer exempts any shipped label. It previously allowed the
  two controls that carried the old phrase inside bold quotes; that exemption list is now
  empty and the phrase is banned across docs, shipped strings, `config_flow.py` and the
  issue templates. The test also asserts the renamed labels still exist, so the ban cannot
  be satisfied by quietly deleting the control that needed renaming. Both it and
  `tests/test_no_phantom_screen_claims.py` are shown failing on planted violations, and the
  phantom-screen test was verified against the exact string that shipped in 1.4.3.


## 1.4.3 - 2026-10-14

### The error strings were filed where Home Assistant never looks

Home Assistant resolves a config-flow error at
`component.<domain>.<flow>.error.<key>`. The key inside `errors[...]` names the *field* the
message renders under; it does not move the lookup path. Error blocks nested under a step are
therefore dead text, and hassfest rejects them as
`not a valid option at 'options.step.init.error'` - the failure that was red on the upstream
PR all day.

Twenty-five strings across eight steps were in that state, in **two spellings**: `error`
(singular: three config steps plus the options flow) and `errors` (plural: six steps). So the
wording written for a failed cloud login, an unusable account number, a refused key and an
unconfirmed local claim had never displayed once - including the openId sentence reworded in
1.4.1, which went into a location no code path opens.

- Where nested and flow-level wording collided, **nested wins deliberately**: the flow-level
  text still told people to "enter openId and userId manually", the myth this work disproved,
  while the nested text reflected what the station actually does.
- `wifi_unsupported_guardian` was raised from two steps with two different texts. HA allows one
  string per key per flow, so they are merged instead of one losing quietly.
- `no_device_key` and `required` carried translations for messages no code path emits. Deleted.
- `validate.yml` now runs on `push` to `main`/`release`, not only `pull_request`. A branch that
  opens no PR was never hassfest-validated - which is how this survived a release cycle with a
  green tests workflow. The workflow was right; it was asked the wrong question.
- Issues were disabled on the fork since its creation. That, not the code, is what HACS
  validation was failing on, and it also meant the compatibility-report template other owners
  need could not be reached. Enabled.

### Added: `tests/test_strings_against_hassfest.py`

A local subset of Home Assistant's own `script/hassfest/translations.py` schema - the file that
emits the rejection message. Asserts step bodies contain only keys HA reads (whitelist, not a
list of the spellings already noticed), every `data_description` key has a matching field,
placeholders are valid identifiers, and every key the flow can raise resolves at flow level in
both `strings.json` and `translations/en.json`. Runtime-built keys
(`f"cloud_identity_{reason}"`, `self._pairing_error`) are derived from the real constants.

### Tooling
- `scripts/preflight.py`: one command to run before any commit or push. Tests (both pytest and
  the standalone CI path), module compilation, JSON validity, manifest version against the newest
  changelog header, secret scan of **tracked** files against a list kept outside the repository,
  tracked build junk, workflow triggers, and `--remote` for the repository settings HACS validates
  (which is what its failure was actually about). It refuses with exit 1 and named failures.

  Verified by sabotage rather than by optimism: nested `error`, nested `errors`, a version bump
  with no changelog entry, a committed credential, and a removed CI trigger all produce failures.

**The last test feeds both real bugs plus three invented ones back through the checkers and
requires rejection**, because round one fixed `error`, scanned for `error`, and wrote a test for
`error`; round two found `errors`, which neither the scan nor the test looked for. A checker that
cannot fail is the same failure as the diagnostic sensor that was documented but never existed.
`test_every_cloud_identity_reason_is_translatable` was itself reading `step.<step>.errors.<key>`
- a test enforcing the wrong location, which is affirmative evidence the layout was intentional.
Retargeted at flow level, and now asserts the nested block is absent.

## 1.4.2 - 2026-10-14

### Editing the account number kept the stale device key

The options form shows the device key and the account number on the same screen, and saving did
`raw_key or current_key`. Type a new account number - which is what you do after re-pairing the
station to a different Cleanergy account - leave the key box at the value already in it, and you
stored the **old** key next to the **new** account number. The station authenticates against the
`(account number, key)` pair the vendor app wrote, so it refused the frame, and the failure looked
exactly like the app having failed to re-pair. Nothing in the UI said a second field was still
holding an old credential.

Extracted as `resolve_key_on_account_change()`: a typed key always wins; a stored key is replaced
**only** when it equals `md5(previous account number)[:10]`, the only way to know we made it; with
no previous account number its provenance is unknown, so it is kept rather than guessed about; and
with no stored key at all, deriving beats storing nothing. Nine tests, two of which exist to prove
something is *not* overwritten.

## 1.4.1 - 2026-10-14

### Stop shipping the claim we disproved, and mark what we do not know

Three things in 1.4.0 were wrong, found by reading the release against the measurements instead
against the earlier drafts.

- The coordinator tested `not (open_id and user_id)` and so warned on **every** account-number
  setup that the station "needs the cloud openId" - firing on the exact path that proves openId is
  irrelevant. Now tests `not user_id` only, and instead warns when a WP station connects and drops
  immediately, which is the signature of a rejected identity.
- `docs/GUARDIAN-WP-BLE.md` described a diagnostic sensor with frame counters **that has never
  existed**. Removed. Two other doc claims were wrong the same way: expansion count is derived from
  the packs that report rather than read from a register, and the aggregate solar register is the
  *sum* of the two DC inputs, not a suppressed duplicate.
- The README stated openId as a requirement, contradicting the same release's headline finding.

### Added

- `docs/GUARDIAN-WP-BLE.md` **section 12, "How much of this is actually known"**: every claim, how
  it was established, and where it stops being safe - naming the n=1 scope (one Guardian 6000 V2,
  firmware 1.2.0, one account) instead of letting confident prose imply generality.
- A **compatibility-report issue template**, the only way the verified-models table grows past one
  row: model, firmware, product id, BLE name, how it was set up, whether the derived key was
  accepted, whether openId was needed.

## 1.4.0 - 2026-10-14

### The station never checked the openId, and the key is a hash of the account number

Two claims that had been repeated through the docs, the READMEs and the setup flow
turned out to be wrong, and both were blocking setups that would have worked.

**The openId is not verified.** A Guardian 6000 V2 was sent its real key and real
account number with the openId field zero-filled: accepted, 43 telemetry frames.
The same frame with a foreign account number: refused. So the station reads the key
and the userId and ignores the openId, which is the value the setup flow insisted on
and which the vendor's email-and-password API has never returned. The identity step
now asks for the account number alone, `CloudIdentity.ok` no longer requires an
openId, and the guide stopped sending people to hunt for one.

**The binding key is `md5(userId)[:10]`.** Read out of the Cleanergy APK
(`KeyUtils.createDeviceKey`), and confirmed against the station. That makes the
account number the only credential a setup needs, so there is a new pairing method,
**Use my Cleanergy account number**, which derives the key and writes nothing to the
station. Cloud login uses the same derivation instead of falling back to a claim the
station refuses.

Also documented from measurement, having been given the opposite advice earlier:
removing a station in the Cleanergy app wipes the pair that Home Assistant
authenticates with, while force-stopping the app only releases the radio. Nothing in
Home Assistant's own UI can write to a station; pairing is the only path that does.

Tests: `tests/test_key_derivation.py` pins the derivation to the two keys this
station actually accepted and refused, so a refactor cannot quietly change the hash.


### Added

- **`docs/GUARDIAN-WP-BLE.md`** â€” a complete pairing guide for `WP` stations, written
  from measurement rather than guesswork: where `openId` and `userId` come from and
  which of them the vendor API will not give you, how the device key is derived, what
  each of the station's refusal frames actually means, the app-versus-Home-Assistant
  single-connection conflict, and the privacy properties of the vendor's plain-HTTP
  API. Linked from the top of the README.

### Fixed

- **The `WP` device key is `md5(userId)` truncated to ten characters**, matching
  `KeyUtils.createDeviceKey()` in the vendor APK. This had been measured before and
  written off as not working: the probe that "disproved" it was run against a station
  still bound to the phone, and a bound station refuses every outsider whatever key it
  is offered. Both facts are now in the guide, along with the frame that tells the two
  cases apart, because the symptom of a wrong key and the symptom of a bound station
  are otherwise indistinguishable.

- **The cloud identity search now descends into nested objects, and reads
  `/device/info` as well as `/device/list`.** Measured on a live bound Guardian:
  the list entry exposes `addtime, device_id, device_key, device_product_id,
  firmware_version, home, id, mac_address, name, online, pic, sku, sn, system,
  title` and the login response exposes `api_host, avatar, email, is_update,
  mark, nickname, tcp_host*, token, udp_*, uid` â€” no openId at the top level of
  either. Matching is therefore by key shape rather than a copied spelling list,
  the search walks nested values (the unexamined `home` object being the one
  plausible owner container), and the per-station `/device/info` payload â€” which
  was being discarded after one field was read from it â€” is searched too. The
  failure warning now lists dotted field *paths* instead of flat key lists, for
  every endpoint searched.

- **Identity search now opens JSON documents hidden inside strings, and accepts
  list-shaped responses.** `/device/info` exposes `detail.config`; a walk that
  treats every string as a leaf cannot see an identity filed inside such a blob,
  and stringified JSON is how vendor config fields usually arrive. Separately,
  `extract_open_id` returned `None` for any response that was not an object while
  the key extractor beside it has always accepted a list â€” so the same payload
  was readable for a device key and invisible for an account identity. The field
  report marks opened blobs (`detail.config~json`) so "was empty" and "was never
  examined" are no longer the same line.

### Measured and removed

- **"Claim with a local identity" is no longer offered.** The premise was that a
  factory-reset station accepts any well-formed identity, because that is how the
  official app binds one. Tested on a Guardian 6000 V2 on 2026-10-14: two factory
  resets, each followed immediately by a claim with the minted identity confirmed
  present in the AUTH frame, both timed out with the claim uncompleted. The same
  frame carrying the real cloud identity is accepted by the same station, so the
  identity is the single variable that decides it, and the station checks it. The
  module, its tests and the plumbing around it stay, so this is revisitable by
  whoever reverses what the station actually verifies; the menu stops inviting
  people to spend a factory reset finding out.
- **Method order was inverted for the family that needs it most.** "Create a new
  device key" led, and on a `WP` station that option cannot finish without an
  identity sourced elsewhere first. Cloud recovery now leads for Guardian; the old
  order is kept for `TT`, where generating a key genuinely is the short route.
- **A failed pairing handed the user a different screen than the one they were on.**
  Failure routing was hardcoded to the create-key form, so a local-claim timeout
  rendered under a heading reading "Create New Device Key", with instructions for a
  procedure that had not just been attempted. It now returns to whichever method
  started the pairing.
- **Pairing instructions omitted the two things that actually break it.** The form
  now says to switch the phone's Bluetooth off first, and says out loud that a
  successful claim overwrites the key the app stored, so Cleanergy stops reporting
  the station until it is re-added.
- **Version bumped to `1.4.0.dev0`.** Home Assistant's frontend caches an
  integration's translations keyed by manifest version, so every dev build shipped
  under `1.3.0` left users reading strings from the original release - observed
  directly, two releases of wording changes after those strings were merged.

### Fixed

- **Fresh Guardian setups could not authenticate.** The setup flow ran the claim
  sequence without ever passing an account identity, so a Guardian / D5 V2 station
  ended up correctly paired to its key and then dropped Bluetooth four seconds
  later on every connection. `openId` / `userId` now reach
  `ble_pairing.async_pair_device()`, which lets `build_init_sequence()` emit the
  station's own config-net-info AUTH frame instead of the legacy Mega one. Only
  first-time setup was affected: stations already running were fine because the
  identity got typed into Options afterwards.
- **Setup no longer dead-ends when the cloud has no usable key.** On this firmware
  family the cloud record stores the family tag (`"WP"`) in `device_key` instead of
  a real key, so the cloud method reported a login failure after a login that had
  worked. The identity is the half a Guardian cannot do without, and it *does* come
  back, so setup now continues with a locally generated key instead of stopping.
- **"Optional" WiFi credentials broke Guardian pairings.** The pairing form offers
  optional WiFi fields, marked "leave blank to skip". On `WP` firmware the frame that
  carries WiFi settings and the frame that carries the account identity are different
  packets, and the station only accepts the identity one, so anything typed into a
  field labelled optional swapped in a frame the station answers and then drops - and
  the pairing then fails with a timeout that does not mention WiFi anywhere. The form
  now refuses that combination on Guardian / D5 V2 stations and says why, and the
  field descriptions say what the values are actually for (the vendor app's
  connection, never Home Assistant's).
- **Documentation pointed new Guardian owners at a transport that cannot work here.**
  The README recommended the companion WiFi integration for stations out of Bluetooth
  range. On this firmware family there is no local network protocol at all, so that
  advice sends the exact reader this fork exists for down a dead end. It now says the
  opposite, with the reasoning, and points at an ESPHome Bluetooth proxy instead.
- **Manual setup could not suggest a Guardian.** The manual add screen listed only
  stations advertising `TT`, so anyone adding a `WP` station by hand got an empty
  address field with no hint that the station was sitting right there in the
  discovery list. Both families are offered now.
- `strings.json` had fallen behind `translations/en.json`: the `go_back` and
  `runtime_max_minutes` labels were missing from it entirely, and the pairing
  instructions were an older revision (missing the "the IoT module turns off,
  press it back on" step). Anything generated from `strings.json` â€” including
  future translations â€” could not have had those strings.

### Added

- **Claim with a local identity - no cloud account.** For a factory-reset station,
  Home Assistant now mints the openId, the account id and the device key itself and
  writes them over Bluetooth: no OUPES / Cleanergy account, no password, no
  internet. A minted account id stays inside the 5-byte wire field *and* below
  2<sup>31</sup>, because an integer overflow in station firmware is the one
  mistake here that Home Assistant could not undo. Not yet verified against a
  physical station; the README spells out what trying it costs.
- **An identity step in setup.** When a Guardian's identity could not be recovered
  from the cloud, setup asks for it there and then, instead of creating an entry
  that silently drops the connection and leaving the fix for the options dialog.
- **Identity provenance is recorded, not guessed.** A locally minted openId is
  indistinguishable from a vendor-assigned one - same length, same alphabet, same
  `o` prefix - so where it came from is stored with the entry and the options dialog
  states it. That is the difference between "this station is missing from my cloud
  account" being an explanation and being an afternoon of debugging.

- **openId / userId can now be fetched from the vendor cloud instead of typed.**
  The options dialog gained two optional cloud-account fields: supply them and
  the integration logs in, reads `uid` and your station's `openId`, and fills the
  two identity fields. The password is used for that one request and is not part
  of the options that get written â€” the options dict is assembled field by field
  and the credential fields are deliberately excluded. If you pair using the
  existing **cloud login** method, the same lookup runs automatically during
  setup, so a Guardian bound to your account needs no typing at all.
- Distinct failure messages for "wrong credentials" and "this station is not in
  that account's device list". They need different fixes, and a station that was
  unbound from the cloud is a normal state, not an error.

### Tests

- 8 new tests in `tests/test_local_identity.py`: minted openIds keep the vendor
  shape and land at the correct offsets in the AUTH frame, the accepted `0x01` SSID
  pad byte survives minting, and minted account ids are proven to fit both the
  5-byte wire field and a signed 32-bit int.

- 27 new tests in `tests/test_cloud_identity.py` for the vendor-response parsing,
  including the two shapes confirmed against the live API (`uid` rather than
  `userId` at login, and the empty-`bind` response an unbound station returns).
  CI now runs every test file standalone, not just the protocol one.

## 1.3.0 - 2026-10-13

Guardian / D5 V2 stations (BLE name `WP`) â€” the reason this fork exists.
Verified end-to-end on a Guardian 6000 V2 (`product_id` `95haDY`) running
Home Assistant OS 2026.10.1 with HACS 2.0.5: 39 entities, all reporting live data.

### Added

- `WP` in the Bluetooth advertisement filter. Without it Home Assistant discards
  these advertisements and the station can never be added.
- AUTH via the owner's cloud identity: the `0xA8` config-net-info frame carrying
  `openId` + `userId` with an empty, `0x01`-padded SSID. These units reject the
  Mega-style key AUTH.
- Packed TLV telemetry reader for the `[0x02][0x05][dpid][uint32-le]` stream with
  prefix `0x03`, including entries that straddle 17-byte notification slices.
- Per-DC-input power (`dc_input_1_power`, `dc_input_2_power`) derived from the two
  uint16 halves of attribute 23.
- Expansion battery count derived from populated telemetry slots, for units that do
  not answer `dpid` 51 unless polled.
- `openId` / `userId` as integration options (not code), read from
  *Integrations â†’ OUPES â†’ Configure*.
- `tests/test_protocol_wp.py` â€” 13 tests over synthetic packets, including one that
  pins a Mega/TT initialisation sequence to byte-identical.

### Fixed

- "Solar Input Power" reporting ~131,000,000 W on WP units: attribute 23 was read
  as a single uint32 where it is two 16-bit watt halves.
- Stations titled `WP` after discovery: the advertised family tag was used verbatim
  as the entry name. Discovery now titles Guardian stations `OUPES Guardian`,
  Mega stations `OUPES Mega`, and keeps a real advertised name when there is one.

### Changed

- Display name is now **OUPES Guardian 6000 V2 BLE**; integration domain, directory
  and entity ids are unchanged.
- Issues and documentation links point at this fork.

### Not re-tested on hardware

Mega, Exodus and LP units. They are unchanged from upstream and protected by tests,
but this fork is verified against the Guardian 6000 V2 only.

## Upstream 1.2.0 and earlier

See the [upstream repository](https://github.com/acalcutt/oupes-mega-ble-hass/releases)
for the history this fork was built on (`266d14b`).
