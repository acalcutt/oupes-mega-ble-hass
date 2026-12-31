# OUPES Guardian 6000 V2 & Mega — Home Assistant Custom Integration

A local Bluetooth (BLE) integration for **OUPES Guardian** and **OUPES Mega**
power stations. Connects via BLE (continuous or polled) and exposes sensors,
binary sensors, toggle switches, and writable device settings — all with no cloud
dependency. This build is labelled for and tested on the **Guardian 6000 V2**;
see [Guardian / D5 V2 stations](#guardian--d5-v2-stations-ble-name-wp) for what
those units additionally need (the user ID it was paired with) and how they
differ.

---

## Requirements

| Component | Notes |
|-----------|-------|
| Home Assistant | 2023.6 or later (Python 3.11+) |
| HA `bluetooth` integration | Built-in — must be enabled and working |
| USB Bluetooth adapter | Plug into your HA server if it has no built-in BT |
| OUPES power station | Any supported model (see below). Power on, BLE enabled — press the IoT button on the unit to enable it (indicator flashes rapidly when ready, goes solid when a BLE connection is active); the setting persists after that. Hold for 5 s to factory-reset the BLE pairing. |

### Supported Models

The integration recognises the following models by their BLE product ID and
applies model-specific feature sets (settings, entity availability) automatically:

| Series | Models | Settings |
|--------|--------|----------|
| **Mega 1** | Mega 1 | Screen timeout, machine/WiFi/USB-car/AC standby timeouts, breath light, silent mode, charge mode |
| **Mega 2/3/5** | Mega 2, Mega 3, Mega 5 | Same as Mega 1, plus Car & 12V standby timeout |
| **Exodus** | Exodus 1200, Exodus 1500, Exodus 2400, S024 Lite, S1 Lite | Screen timeout, breath light, silent mode, charge mode, AC/DC ECO modes + thresholds |
| **Guardian** | Guardian 6000, HP2500, D5 V2 | Same as Mega 2/3/5, plus XT90 standby timeout |
| **Other** | S2 V2, DC 800, LP350, LP700, PB300, UPS 1200, UPS 1800 | Subset of settings per model |

Unrecognised product IDs get a conservative safe set of settings.

### Guardian / D5 V2 stations (BLE name `WP`)

The Guardian family — the **Guardian 6000 V2** (`D5 V2`, product ID `95haDY`) and
its siblings — advertises the BLE name **`WP`** instead of `TT`, and differs from
the Mega family in three ways that matter here:

1. **AUTH carries the owner's cloud identity.** Rather than the key plus random
   token a Mega accepts, these stations expect the *config-net-info* frame, which
   embeds the numeric **userId** of the Cleanergy account the
   station is bound to. If either is missing, or belongs to a different account,
   the station drops the link about four seconds after connecting — which looks
   exactly like a range problem. Enter both under **the cog on the OUPES card →
   Configure**; the integration logs a warning at startup when it sees a
   Guardian / D5 V2 without them.

   One caution about reading the wire by hand: `03 80 01 01 01` is often quoted as
   "wrong identity", but on a station that is **bound** to the vendor app that frame
   arrives unsolicited the moment you subscribe to notifications, before it has read
   anything you sent. It announces that the station holds a key; it is not a verdict on
   yours. Keys tested against a bound station are unmeasurable — see
   [the pairing guide](../../docs/GUARDIAN-WP-BLE.md), §7.
2. **Telemetry is one packed TLV stream** — `[0x02][0x05][dpid][uint32 LE]`,
   7 bytes per entry, entries straddling the 17-byte payload slices, and
   notifications prefixed `0x03` instead of `0x01`. `parse_wp_stream()` handles
   it; the existing parsers are unchanged, so `TT` devices are unaffected.
3. **Attr 23 packs two readings.** On these units it carries the power of **both
   DC inputs** as two little-endian uint16 halves, low half first, so decoding it
   as a single uint32 gives roughly 131,000,000 W. The sum stays published as
   **Solar Input Power** (attr 23) and each input appears separately. On the Guardian
   6000 V2 / D5 V2 they are named **DC XT60 Power 1** and **DC XT60 Power 2**
   — an owner-reported connector name, see the caveat below — and on any other model
   **DC Input 1 Power** / **DC Input 2 Power**, because nobody has confirmed those
   sockets. Two things to know about them.

   - **They report 0 W, not *unknown*,** when nothing is producing. The station puts both
     inputs in one field, and this build splits that field for product id `95haDY`
     whatever the value reads, because the packing for that product is proven: in every
     daytime sample the two halves add up to the station's own Total Input Power, and a
     packed 0 has only one decomposition. Other models use attr 23 as one wattage, so for
     them the split still engages only from 65536 W upward, where a reading cannot be plain
     watts. Builds up to and including **1.4.4** left both sensors *unknown* at zero input.
   - **"Input 1" and "Input 2" name the low and high half of the field.** That is not a
     claim about which physical socket they are, and it does not say which half is which.
     These are the station's **dual XT60 PV inputs**, per the owner of the unit tested
     here; the two sockets are identical and the wire carries no connector label, so
     Input 1 versus Input 2 is still open. Settle it on your own unit: shade one string
     and watch which entity drops.

Tested on a single Guardian 6000 V2 with three expansion battery packs (a third was
added part-way through testing, which is why some earlier notes here say two). There is no
software version worth quoting for that unit: the Cleanergy app shows `0.0.4` while the
vendor's cloud record for the same station says `1.2.0`, and the vendor does not change
those strings on every update. Match your unit by BLE name (`WP`) and product id
(`95haDY`), and by behaviour - if pairing with your Cleanergy user ID authenticates, this
page describes your station whatever the app says.

#### Which pairing method to choose

**Use my Cleanergy user ID** is the one to pick on a `WP` station. Enter the
five-digit user ID — the Cleanergy app shows it under **Settings** (the cog) —
and everything else is derived for you. Nothing has to be captured, looked up
or pasted.

**Fetch key from your account** does the same thing one step further removed: it
logs in with your email and password, reads the user ID out of the login
response and derives the key. Two things to know:

- **The password is not stored.** It goes into one request and is discarded; the
  fields the flow writes are assembled one by one and the password is not among them,
  so it cannot reach `.storage`. The vendor API is plain HTTP, so the password does
  cross the network unencrypted, exactly as in the official app.
- **It needs the station to still be in that account's device list.** A station that
  was unbound from the cloud returns an empty list, and the flow says so instead of
  reporting a bad password.

**Enter an existing device key** is for a key that is somehow not the derivation,
which has not been observed on this family.

**Create a new device key** does not work on `WP` stations and is documented under
§5 of [the pairing guide](../../docs/GUARDIAN-WP-BLE.md). It stays because the same
code path is how the older `TT` stations are set up.

#### Where to enter them — order matters

These two fields live in the integration's **options**, not in the setup flow, so
the dialog that holds them does not exist until the station has been added. In
order:

1. Install this build and **restart Home Assistant**.
2. Make sure the station has been added in the Cleanergy app at least once, because
   that is what writes the identity into it. Then turn the phone's Bluetooth off, or
   force-stop the app: the station answers one Bluetooth client at a time.
3. Add the station: accept the Bluetooth discovery card (or add it manually). On the
   pairing-method screen choose **Fetch key from Cleanergy cloud account** and sign in
   with the email you use in the app - that reads your user ID and derives the key,
   and the password is not stored. Or choose **Use my Cleanergy user ID** and
   type the user ID directly. Then fill in **Connection settings**. Neither path writes
   anything to the station; it authenticates with the pair the app left behind.
4. Telemetry normally appears within about twenty seconds of the entry loading.

The options dialog still carries **Cloud userId** and **Cloud openId** fields for
stations configured before this flow existed. Reach the dialog with the **cog on the
OUPES card → Configure**. `userId` there overrides whatever the
entry was built with, and `openId` is not read by the station at all - it is kept in
the frame because older firmware expects the field to exist. Neither needs filling in
on a station set up through the user ID screen.

`userId` is stored as a number, so a zero-prefixed value will not match what the
station holds, and both fields must come from the account the station is bound to.
If they are missing, the log carries a warning at startup naming the integration
options dialog.


### USB Bluetooth adapter for HA

1. Plug any standard USB Bluetooth 4.0+ adapter into your HA server.
2. In HA, go to **Settings → System → Hardware** and confirm the adapter appears.
3. Go to **Settings → Devices & Services** and verify the **Bluetooth** integration
   is listed and shows "Running".
   - If it doesn't appear, add it via **+ Add Integration → Bluetooth**.
4. You're ready — no further adapter configuration is needed.

---

## Installation

### Option A — Manual (no Marketplace)

1. Copy the `custom_components/oupes_mega_ble/` folder into your HA configuration
   directory so the path becomes:

   ```
   <ha-config>/custom_components/oupes_mega_ble/
   ```

2. Restart Home Assistant.

### Option B — Marketplace

Home Assistant 2026.11 replaced HACS with the built-in **Marketplace**:

1. **Settings → Marketplace**.
2. Click **Add from link** (top right).
3. Paste `https://github.com/acalcutt/oupes-mega-ble-hass`.
4. Install **OUPES Power Station BLE** from the Browse tab.
5. Restart Home Assistant.

Marketplace installs the BLE integration from `custom_components/oupes_mega_ble/`. A
separate WiFi integration exists upstream
([acalcutt/oupes-mega-wifi-hass](https://github.com/acalcutt/oupes-mega-wifi-hass))
for the older models, but **it does not work on Guardian / D5 V2 / D5 6000 Plus
(`WP`) stations** — there is no local network protocol on that firmware, so
Bluetooth is the only transport. If your station is out of range of your
Bluetooth proxy, add a proxy nearer to it rather than reaching for WiFi.

---

## Adding the Integration

### Step 1 — Device discovery

**Automatic (recommended):** If your OUPES Mega is powered on and in Bluetooth
range, HA auto-discovers the `TT` or `WP` advertisement — Guardian / D5 V2
stations advertise as `WP` — and shows a **"New device discovered"**
notification. Click it, confirm the device name and MAC, and click **Submit**.

**Manual:** Go to **Settings → Devices & Services → + Add Integration →
OUPES Mega** and enter the Bluetooth MAC address (e.g., `8C:D0:B2:A7:EC:AF`).

> **Tip:** The MAC address is printed on a label on the bottom of the unit,
> or you can find it by running `python debug_info/scan_ble.py` from this repo.

### Step 2 — Provide the device key

After discovery, the integration asks how the station should authenticate
itself. On a Guardian / D5 V2 choose the user ID option and type the five-digit
number from the Cleanergy app's **Settings** screen; the rest is derived. The
screen offers four options, listed in this order:

1. **Use my Cleanergy user ID** — see
   [Which pairing method to choose](#which-pairing-method-to-choose) above. This
   is the one for Guardian / D5 V2 (`WP`) stations.
2. **Fetch key from Cleanergy cloud account** — detailed in Option C below.
3. **Enter an existing device key** — detailed in Option B below.
4. **Create a new device key (requires factory reset)** — detailed in Option A
   below, and the one `WP` stations must not use.

The headings below keep their original letters, so older links to them still
work; the order on screen is the list above.

#### Option A — Create New Key (BLE pairing)

*On screen: "Create a new device key (requires factory reset)".*

Pairs the device with a new key directly over BLE, with no cloud or app
dependency. This replicates the Cleanergy app's pairing protocol.

1. **Factory-reset the device first:** Press and hold the IoT button for
   **5 seconds** until the indicator light changes to rapid flashing. This
   clears the stored pairing key and puts the device into pairing mode.
2. **Re-enable the IoT module:** After the reset the IoT module turns off —
   press the IoT button once to turn it back on (indicator flashes rapidly).
3. A random new key is pre-filled (you can change it).
4. Click **Submit** — a progress spinner appears while pairing runs (~20 s).
5. When pairing completes, the integration is ready.

> On `TT`-family stations this is the best option when setting up from scratch,
> taking ownership of a used unit, or avoiding the Cleanergy cloud entirely.
>
> **Do not use it on a Guardian / D5 V2 (`WP`) station.** That family only
> authenticates the pairing the Cleanergy app wrote into it, so a key created
> here leaves the station silent. It is offered because the same code path sets
> up the older stations.

#### Option B — Enter Existing Key

*On screen: "Enter an existing device key".*

On a **Guardian / D5 V2 (`WP`)** station you should not need this screen at all —
the **Use my Cleanergy user ID** option derives everything from your user ID.

This is the **device key** field - it is not where the user ID goes. Your
five-digit user ID belongs only in the **Use my Cleanergy user ID** option, never
here. You would own a device key only if you had extracted one from a Bluetooth
log; almost no owner has, and on a `WP` station this screen exists for you to
ignore. If you are reading it during a normal setup, go back and pick the user ID
option instead.

What is left for this screen: older stations whose key came from the pairing procedure, or
a key you recovered from your own capture. See
[Finding an existing key](#finding-an-existing-key-without-cloud-login) — and read the
warning at the top of it if your station is `WP`.

#### Option C — Fetch from Cleanergy Cloud

*On screen: "Fetch key from Cleanergy cloud account".*

Log in with your Cleanergy account credentials. The integration calls the
OUPES cloud API (`api.upspowerstation.top`) to fetch the device key
automatically. Your credentials are used once and **not stored** — only the
retrieved key is saved.

> **Note:** The OUPES cloud API uses unencrypted HTTP (matching the official
> app's own behaviour). Your device must already be registered in the
> Cleanergy app for it to appear in the device list.

---

## Entities Created

### Sensors (numeric)

| Entity | Attr | Unit | Notes |
|--------|------|------|-------|
| Battery Charge | 3 | % | State of charge |
| AC Output Power | 5 | W | Load on the AC outlets - the figure the Cleanergy app shows as AC (matched against 13 app screenshots of a Mega 1) |
| Total Output Power | 4 | W | Everything leaving the station. On the Mega 1 that is AC + 12 V + USB-C + USB-A (measured on two units: it rises by the DC watts, and reads 2 W with only USB-C drawing 2 W); on the Guardian it is AC only (DC loads of 100-200 W never moved it) |
| AC Output + Inverter | 5 | W | The AC outlets **plus** the inverter's own appetite: dpid 5 with the measured loss curve added back. Gated on the AC-output bit in dpid 1, so switched-off or ECO-asleep outlets report the raw register — an inverter that is not switching has nothing to burn. On every series since v1.4.16 |
| Inverter Self-Use | derived from 5 | W | **Guardian / D5 V2 only.** That same loss standing on its own in watts — `AC Output + Inverter` minus `AC Output Power`, from the same curve and the same gate (outlets off ⇒ 0 W). **Modelled, not metered**, and the entity's `source` attribute says so. See the note under this table |
| DC 12V Output | 6 | W | 12 V cigarette lighter output |
| USB-C Output | 7 | W | USB-C port output power |
| USB-A Output | 8 | W | USB-A port output power |
| Total Input Power | 21 | W | Grid + solar combined |
| Grid Input Power | 22 | W | Grid only |
| Solar Input Power | 23 | W | MPPT solar input. On Guardian / D5 V2 stations attr 23 packs both DC inputs as two uint16 halves; the sum is published here and each input appears below |
| DC Input 1 Power | 23 (low half) | W | Guardian / D5 V2 only — power on the first DC input. Named **DC XT60 Power 1** on product `95haDY`, where the owner confirmed the sockets; `entity_id` is unchanged either way |
| DC Input 2 Power | 23 (high half) | W | Guardian / D5 V2 only — power on the second DC input. Named **DC XT60 Power 2** on product `95haDY` |
| Remaining Runtime | 30 | min | Firmware's own estimate. **Demoted to the Diagnostic section** — it jumps to nonsense (e.g. 5940 min) near full charge or idle load; prefer Runtime Left below. Still enabled, still logging history |
| Combined Battery Reserve | 3 + 79 | % | Mean state of charge of the main unit and every pack reporting this poll. Since v1.4.23 an impossible sample is **dropped before the average, never clamped** — see the SoC note under this table; the entity carries `soc_rejected_total` (drops since Home Assistant started) |
| Battery Energy Stored | derived | Wh | Guardian family only: Σ (SoC × 4,608 Wh) over the main unit **and every expansion pack reporting this poll** — add a G5 and the ceiling rises automatically; nothing reported means unknown, never a fake number |
| Runtime Left | derived | min | Battery Energy Stored ÷ **measured total load** (AC from dpid 5 + 12 V + USB-C + USB-A; dpid 4 is AC-only on the Guardian but already includes DC on the Mega 1, so it is only the fallback when dpid 5 is missing). Refuses instead of lying: idle load under 5 W and horizons past a week both report unknown |
| Time To Full (Estimated) | derived | min | Energy deficit ÷ **net** charge input (Total Input Power dpid 21 − live load, so passthrough watts that never reach the battery don't flatter the answer). Refuses when full, idle, discharging, or beyond a week; linear, no efficiency modelled |
| Time To Full (Reported) | 83 | text | The station's **own** minutes-to-full charge, undecoded until v1.4.24. Counts down one unit per minute during a charge (owner capture: 114 -> 0 across a 66 %->100 % run). Reads **Not charging** when the station is idle or discharging and **Full** at 100 %, because attr 83 is 0 in those states and `Unknown` would carry no information; it follows Battery Status so the two can never contradict each other. Compare with Time To Full (Estimated) above — that one is modelled, this one is reported, and the two disagreeing is the useful signal |
| Battery Status | derived | — | One word — **Charging / Discharging / Full / Idle** — from the same net-input math as the time sensors, so it can never contradict an `unknown` next to it; it explains *why* there is no minute estimate (e.g. "Idle — not charging") |
| Main Unit Temperature | 32 | °F | Internal temperature (÷10; e.g. raw 963 → 96.3 °F) |
| External Battery 1–N Runtime | 78 | min | Per battery module. Clamped to the configured runtime cap (default 5940 min / 99 h) when charging or idle. |
| External Battery 1–N Voltage | 78 | text | Per module pack voltage, e.g. `53.02 V`. Attr 78 is **multiplexed by value range** — 0–5,940 is runtime minutes, 44,000–58,500 is millivolts, 8,000–30,000 unidentified — and the firmware only emits the millivolt band while that pack sits at **100 % SoC** (3,812 of 357,757 frames in a four-day capture). So the entity reads **only reported at 100 %** the rest of the time rather than Unknown, which is the honest answer and explains itself. A numeric `..._voltage` sensor exists too and ships **disabled** for anyone who wants it on a graph; use per-pack SoC for anything daily. No equivalent register exists for the main unit's own pack |
| External Battery 1–N Charge | 79 | % | Direct battery percentage (raw value = %) |
| External Battery 1–N Temperature | 80 | °F | Per module temperature (÷10; e.g. 878 → 87.8 °F) |
| Connected Expansion Batteries | 51 | — | Count of connected expansion battery packs (0–2 on Mega 1). On models that do not answer attr 51 unless queried, this is derived from the slots reporting per-pack telemetry, so it still follows packs being added or removed |

> **`Inverter Self-Use` is modelled, not metered.** Nothing measures the
> inverter's logic-supply draw, so the watts come from a loss curve measured on
> the owner's Guardian 6000 V2 across nine battery-only discharge nights: 57 W
> flat up to 65 W of load (the idle floor), 120 W at 500 W, 225 W at 2100 W,
> 450 W at 4000 W, and 1059 W at the 6000 W pin — the owner's measured 85 %
> efficiency point, because losses roll off past the sweet spot and extending
> the line straight would lie. Piecewise linear between anchors, **clamped
> outside them**: an unmeasured region never invents slope. Read it as a loss
> trend rather than a metered circuit. It is deliberately absent on Mega and the
> other series — absolute watts do not scale to a smaller unit, so those get no
> number at all until a curve is measured per series. `AC Output + Inverter` is
> the half of the pair that ships everywhere.
>
> **Impossible state of charge is dropped, not clamped.** Corrupt frames have
> been recorded writing values like 134,300,300 into the SoC registers. Clamping
> laundered those into a plausible-but-false average, so since v1.4.23 any
> sample outside 0–100 % is removed *before* the mean. `soc_rejected_total` and
> a `guard` line sit on Combined Battery Reserve so a curve held flat by the
> guard can be told apart from one that is genuinely flat, and when every
> candidate for a poll is impossible the aggregate reports unknown while the
> sensor keeps its last good value instead of publishing a fabrication. The same
> rule protects everything else built on SoC: Battery Energy Stored, Runtime
> Left and Time To Full Charge.

> **Battery modules:** The Mega 1 has two **internal** battery modules (slots
> 1 and 2). External **OUPES B2 Expansion Batteries** (LiFePO4, ~2 kWh each)
> connect via cable and appear as additional slots in the BLE telemetry:
>
> | Model | Internal modules | Max B2 expansion batteries |
> |-------|-----------------|-----------------------------|
> | Mega 1 | 2 | 2 |
> | Mega 2 | ? | 4 |
> | Mega 3 | ? | 6 |
>
> This integration creates sensor entities for up to 6 slots. Slots with no
> data are automatically marked **Unavailable** and become active when data
> arrives. When a poll fails, entities keep their last known value until the
> stale timeout passes — **15 minutes by default**, adjustable in the entry's
> options (the `stale_timeout` field in the options dialog).
>
> One exception, measured rather than inferred: if the entry reloads or Home
> Assistant restarts and the *first* refresh fails, the entities go unavailable
> straight away instead of waiting out the timeout. The timeout governs a running
> integration losing contact, not a start-up that never got a reading. This is what
> you see when the phone app is holding the connection - close it and reload.

### Battery Intelligence: a human-readable card (optional)

The four derived sensors (`Battery Energy Stored`, `Runtime Left`,
`Time To Full`, `Battery Status`) are exact instruments: whole-
second durations render as `11 h 3 min` on the device page, and the two ETA
sensors honestly report `unknown` when the question is void (not charging /
not discharging). If you want a card that answers in words anyway, add this
to `configuration.yaml` (adjust the entity prefix if your device is named
differently), restart, then build the card:

```yaml
template:
  - sensor:
      - name: "G6 Time To Full"
        unique_id: g6_time_to_full_text
        icon: mdi:timer-plus
        state: >-
          {% set s = states("sensor.basement_oupes_guardian_v2_estimated_time_to_full") %}
          {% if s not in ("unknown", "unavailable", "None") %}
            {% set t = s | float / 60 %}
            {{ (t // 60) | int }} h {{ (t % 60) | round(0) | int }} min
          {% elif is_state("sensor.basement_oupes_guardian_v2_battery_status", "Full") %}
            Full
          {% else %}
            Not charging
          {% endif %}
      - name: "G6 Runtime Left"
        unique_id: g6_runtime_left_text
        icon: mdi:timer-sand
        state: >-
          {% set s = states("sensor.basement_oupes_guardian_v2_estimated_runtime_left") %}
          {% if s not in ("unknown", "unavailable", "None") %}
            {% set t = s | float / 60 %}
            {% if t >= 60 %}{{ (t // 60) | int }} h {{ (t % 60) | round(0) | int }} min
            {% else %}{{ t | round(0) | int }} min{% endif %}
          {% else %}
            Not discharging
          {% endif %}
```

Card (raw configuration editor, an `entities` card):

```yaml
type: entities
title: "\U0001F50B Battery Backup"
hide_unavailable: true
entities:
  - entity: sensor.basement_oupes_guardian_v2_battery_status
    name: Status
  - entity: sensor.basement_oupes_guardian_v2_battery_energy_stored
    name: Energy Stored
  - entity: sensor.g6_runtime_left
  - entity: sensor.g6_time_to_full
```

The text sensors are a lens, never a replacement: automations and graphs
should still use the numeric entities (e.g. `numeric_state < 10800` seconds
for "under three hours of backup").

### Binary Sensors (on/off)

| Entity | Attr | Notes |
|--------|------|-------|
| AC Output | 1 (bit 0) | AC outlets enabled |
| Car Port / Car & 12V Output | 1 (bit 1) | Name depends on model: "Car Port" on Mega 1; "Car & 12V Output" on Mega 2/3/5 and Guardian |
| USB Output / Anderson & USB Output / XT90 Output | 1 (bit 2) | Name depends on model: "USB Output" on Mega 1; "Anderson & USB Output" on Mega 2/3/5; "XT90 Output" on Guardian |

### Switches (toggleable)

**Output switches** (attr-1 bitmask — always available):

| Entity | Notes |
|--------|-------|
| AC Output | Turns the AC inverter output on or off |
| Car Port / Car & 12V Output | Turns the car port (and 12V barrel jacks on Mega 2/3/5+) on or off. Name varies by model. |
| USB Output / Anderson & USB Output / XT90 Output | Turns USB ports on Mega 1, Anderson+USB on Mega 2/3/5, or XT90 on Guardian on or off. Name varies by model. |

**Setting switches** (Cmd3 DPID write — filtered by model series):

| Entity | DPID | Notes |
|--------|------|-------|
| Silent Mode | 63 | Fan speed limiting |
| Breath Light | 58 | Front LED breathing effect |
| Fast Charge | 105 | On = fast, off = slow (requires AC output off and no grid input) |
| Night Mode | 64 | Dimmed, quiet display; the station's own time window is the two time entities below |
| Output Port Memory | 27 | **Not a 0/1 boolean** - writes 3 (AC + DC memory) for on and 0 for off |
| AC ECO Mode | 110 | Auto-shutoff at low AC load (Exodus series only) |
| DC ECO Mode | 112 | Auto-shutoff at low DC load (Exodus series only) |

### Number Entities (writable settings)

**Standby timeout settings** (Cmd3 DPID write — filtered by model series):

| Entity | DPID | Unit | Range | Notes |
|--------|------|------|-------|-------|
| Screen Timeout | 41 | seconds | 0–3600 | Display auto-off delay |
| Machine Standby Timeout | 45 | seconds | 0–43200 | Full device auto-off; 0 = disabled |
| WiFi Standby Timeout | 46 | seconds | 0–86400 | WiFi module auto-off |
| USB/Car Port Standby Timeout | 47 | seconds | 0–21600 | USB + 12 V auto-off |
| XT90 Standby Timeout | 48 | seconds | 0–21600 | XT90 expansion port auto-off |
| AC Output Standby Timeout | 49 | seconds | 0–21600 | AC inverter auto-off |
| AC ECO Threshold | 111 | W | 0–100 | Exodus series only |
| DC ECO Threshold | 113 | W | 0–100 | Exodus series only |

**Energy Management settings** (Guardian 6000 V2, verified on hardware 2026-11-27 —
board values are written and the Cleanergy app reflects them within a few seconds):

| Entity | DPID | Unit | Range | Notes |
|--------|------|------|-------|-------|
| Battery Limit - Discharge (Lower) | 66 | % | 0–100 | Station stops discharging here and the house falls to grid. App recommends 10 %. Set it **high** and the loads drop to grid much earlier - reversible from the same entity |
| Battery Limit - Charge (Upper) | 67 | % | 0–100 | Hard ceiling the **station itself** enforces - independent of Home Assistant, so it holds even if HA is down. App recommends 90 %. Set it **below the current SoC** and the station simply stops charging until the pack falls under it |
| Night Mode Window Start / End | 65 | time | 00:00–23:59 | One register, `(end << 16) | start` in minutes from midnight; a write re-packs the pair so setting one end never clobbers the other. End wraps past midnight |
| AC Charging Power | 106 | W | 200–3600 | Input power limit. **Writable only with the unit's rear physical switch in the *Adjust* position** - an interlock, not a BLE restriction, so a write made while it is on *Maximum* is ignored by the station. The app's own slider follows the feed: 200–1800 W on 120 V, up to 3600 W on 240 V, which is why the entity allows 3600 and lets the station clamp a value the feed cannot supply. 113 mirrors 106 |
| Battery Limit - Backup Reserve | 60 | % | 15–100 | The reserve the station holds for outages (app: Energy Management → Energy Backup). **The on/off toggle is app/cloud state** - it writes no register in 27–160, tested with this integration running and disabled - so turn the feature on in the Cleanergy app first; this entity then sets the percentage. Below the threshold the station charges from AC + solar together, so it can buy grid power | The percentage is register 60 (proven), but the on/off toggle writes no register in 27–160 and appears to be app/cloud state. Its own help text says the station charges from AC + solar below this threshold, so enabling it can buy grid power |

### What the app offers but this integration does not expose

| App setting | Why not |
|---|---|
| Scheduled Tasks | registers not identified |
| Device Switch, Auto Connect Mode | toggling them moves no register in 27–160; app/cloud state |
| AC Output Frequency (61, reads 60 Hz) | deliberately not writable - 50/60 Hz affects clocks, motors and the inverter |
| Restore Default Settings, Firmware Upgrade | destructive / out of scope |

Toggling a switch, setting a number or setting a time writes the value to the device
over BLE. The UI updates immediately (optimistic); the device's confirmed response is
reflected on the next telemetry cycle.

**Two things to know before changing device settings** (learned on a Guardian 6000 V2,
2026-11-27):

- **The app cannot write while HA holds the BLE link.** If a change made in the Cleanergy
  app silently reverts, or its toggle will not move, disable this integration in HA,
  change the setting in the app, then re-enable. Values persist on the station, so reading
  afterwards is enough.
- **The unit's physical charge-mode switch matters.** With it on *Maximum* (the app calls
  this the maximum-input terminal, elsewhere "*Fast*"), the station ignores writes to both
  **AC Charging Power (106)** and **Energy Backup Reserve (60)**; set the switch to *Adjust*
  first. This used to be app-only behaviour - since 1.4.28 the AC Charging Power entity is
  exposed, so it now applies here too: the write appears to succeed (the UI is optimistic)
  and the next telemetry frame puts the old value back. Nothing else this integration exposes
  is affected.

---

## How It Works

The integration supports two connection modes (configurable per device):

### Continuous mode (default)

Holds a persistent BLE connection:

1. HA's Bluetooth scanner finds the `TT` advertisement.
2. Connects and waits ~1.8 s (matching the Android GATT timing the device expects).
3. Subscribes to notifications and sends the 11-packet init sequence (packet 7 carries the device key).
4. Sends **Cmd2 settings queries** to read current values for supported DPIDs
   (screen timeout, standby timeouts, breath light, silent mode, etc.).
5. Stays connected, receiving continuous telemetry (Cmd1) packets ~1/second.
6. Sends keepalive packets every 10 s to prevent the device from dropping the session.
7. Automatically reconnects on disconnect.

### Polled mode

Connects periodically (configurable interval, default 30 s):

1. Connects, initializes, sends settings queries, collects telemetry for ~15 s.
2. Disconnects and updates entities.
3. Waits for the next poll interval.

### BLE protocol overview

The device uses three packet types:

| Type | Direction | Purpose |
|------|-----------|--------|
| **Cmd1** (telemetry) | Device → HA | Continuous sensor data (battery %, power, temperature, etc.) |
| **Cmd2** (query) | HA → Device | Request current setting values for specific DPIDs |
| **Cmd3** (write/response) | Both | Write a setting value; device echoes confirmation |

Telemetry uses standard TLV encoding (`[0x0A][length][attr][value…]`).
Settings use compact TLV (`[length][attr][value…]`) — confirmed by
`BleCmdResultBuildParser.getCmd2_3_10Result` in the Cleanergy APK.

Packets are 20 bytes with multi-packet reassembly for larger payloads (byte 1
low 7 bits = packet index, bit 7 = last flag, byte 19 = CRC-8 checksum).

### Connection notes

- If a poll or connection fails, entities **retain their last known values** for
  a configurable period (default 15 minutes) before going unavailable.
- Cold-probe drops (device disconnects in <400 ms) are retried automatically.
- The device only supports **one BLE connection at a time.** Close the Cleanergy
  app when HA is connected. The IoT indicator goes **solid** while a connection
  is active — if it’s solid and HA isn’t connected, the Cleanergy app (or
  another device) is holding the connection.
- For devices far from the HA server, an **ESPHome Bluetooth Proxy** placed near
  the device significantly improves reliability — especially for settings queries.

---

## Connection Options

All connection settings are configurable per device through the HA UI:
**Settings → Devices & Services → the cog on the OUPES card → Configure**

The `Cloud userId` field there also tells you which user ID the entry is using, which is
the quickest way to read your own number back out. It only holds a real value if the
entry went through the email login, since that request is what looks the number up; an
entry built by typing a device key shows `0`, which is expected and not a fault. The
Cleanergy app also displays the number on its **Settings** (cog) screen.

| Option | Default | Description |
|--------|---------|-------------|
| Continuous connection | On | Hold BLE connection open permanently vs. periodic polling |
| Poll interval | 30 s | (Polled mode only) How often to reconnect and collect telemetry |
| Stale timeout | 15 min | How long to keep last known values before marking entities unavailable |
| Debug attr logging | Off | Log parsed attribute values to a CSV in the HA config directory |
| Debug raw logging | Off | Log every raw BLE packet (hex) to a separate CSV |

Changes take effect immediately — no restart required.

---

## Removing the integration

Removing is not the mirror image of installing, because the two install paths differ.

```
Marketplace-tracked   untrack the repository, then restart and delete the config entry.
                      Untracking removes the source and its update entity; it does not
                      delete files, on purpose.
manual folder         stop Home Assistant BEFORE deleting custom_components/oupes_mega_ble/.
                      Deleting it while loaded makes Home Assistant fail that platform on
                      every start until the folder comes back.
```

After a restart, delete the config entry in **Settings → Devices & Services**, and the
device row if it lingers under **Devices**. That removes the entities; automations and
dashboards referencing them are left with broken references, so check for
`oupes_mega_ble` entity ids first.

Uninstalling writes nothing to the station. The user ID and key live only in the config
entry, so re-adding later means entering the user ID again on a `WP` station.

The one state to avoid is deleting the folder while keeping the entry: Home Assistant then
reports the integration as missing on every restart.

## Never "remove and re-add" — and what changed so it matters less

Two separate failures were measured on 2026-12-04, both from deleting and re-adding an entry:

1. **Every entity was renamed.** Entity ids are built from *area + device name + entity name*, and
   the device's user name had been set to `G6`. The re-add produced `sensor.basement_g6_*` where the
   old entry had `sensor.basement_oupes_guardian_v2_*` — 116 entities renamed in one step, which
   broke 112 references across automations, packages and dashboards with nothing in the UI saying so.
2. **Unique ids were keyed on the config entry.** `unique_id = f"{entry.entry_id}_{key}"` meant a
   re-add created brand-new entities rather than re-attaching the old ones.

Both are now addressed:

* `unique_id` is derived from the **station's MAC** (`entity_uid()` in `const.py`). The device
  registry row is keyed on that MAC and survives a re-add, so a re-add regenerates the same unique
  ids and the same entity ids — as long as the **device name has not changed**.
* Existing installs are migrated in place on setup (`_async_migrate_unique_ids()`), which rewrote
  the registry once and left every entity id untouched (verified: 73 entities, 0 legacy unique ids).
* The manual-add form now proposes the same default name as discovery, so the two paths cannot
  disagree about what the entities will be called.

**Still true and worth saying plainly:** changing the entry's name (or the device name) changes every
entity id the next time the entities are created. Treat the name as part of the identity, not a
label.

**So: for a station that stopped working, use Reconfigure — never remove and re-add.** Reconfigure
keeps the entry id, the device and every entity id; a re-add cannot.

## Re-pairing an Existing Device

If a device stops responding because it lost its pairing (or you changed WiFi
networks), you do **not** have to delete and re-add it. Use
**Settings → Devices & Services → OUPES Power Station BLE → ⋮ → Reconfigure**
on the entry. The MAC, name and current device key are pre-filled, and the
entry keeps its identity — all entity IDs, history and dashboards survive.

Two modes:

| Mode | What it does | Device prep |
|------|--------------|-------------|
| *Re-run BLE pairing* **unchecked** + WiFi fields filled | Re-sends the stored device key plus WiFi credentials (AUTH sequence only) | None — device just needs to be on and in range |
| *Re-run BLE pairing* **checked** | Runs the full claim sequence with the key shown, exactly like first-time setup | Hold the IoT button 5 s until rapid flashing, then press it once to re-enable the IoT module |

> **On Guardian / D5 V2 (`WP`) stations only the second row exists.** These units
> will not accept WiFi credentials over Bluetooth: the AUTH frame that carries them
> is not the frame these stations authenticate with, so the first row is refused by
> the form with an explanation rather than being attempted and timing out. Use
> *Re-run BLE pairing* to repair the connection.

Leave the pre-filled device key alone to re-claim as the same device. Change it
only if you deliberately want to program a new key.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|-------------|-----|
| Entities always Unavailable | Device out of range or off | Check device is on and in range |
| Entities always Unavailable | BLE disabled on unit (**`TT`/Mega models**) | Press the IoT button on the device to re-enable it (indicator flashes rapidly when ready, solid when connected). The equivalent button sequence is not documented for Guardian / D5 V2 - see [the WP guide](../../docs/GUARDIAN-WP-BLE.md) |
| Entities always Unavailable | Another poller (a second HA instance or script) holds the single BLE link | Only one BLE client is served; stop the other poller |
| "BLE device not found" in logs | HA hasn't scanned recently | Check Bluetooth integration is running |
| Entities always Unavailable | App open on phone | The device only allows one BLE connection at a time — force-stop the Cleanergy app or switch the phone's Bluetooth off, then wait for the next poll. Swiping the app away is often not enough; it can keep the connection. If the IoT indicator is solid but HA isn’t polling, another device is holding the connection. |
| Cleanergy app can no longer reach the station | Home Assistant is holding the single BLE connection — normal while the entry is enabled | If you want the app back (a setting change, an over-the-air firmware update), **disable** the entry rather than deleting it: disabling frees the radio and keeps the entities, deleting costs them and the whole setup. To hand it back, force-close the app first, then re-enable. |
| Entities go *unavailable* right after you re-enable the entry | The station serves one BLE client, and the Cleanergy app is holding it | Force-close Cleanergy (or switch the phone's Bluetooth off), then reload or re-enable the entry. Do not re-pair and do not factory-reset the station for this. |
| Settings entities blank/unknown | Device too far from BLE adapter | Cmd2 settings queries are request-response; if the signal is weak, responses get lost. Move the device closer or use an ESPHome BLE proxy |
| Settings entities blank/unknown | Frequent connection gaps | Enable debug raw logging and check for gaps >2 min — indicates BLE range issues |
| "Cold-probe drop" repeated | BLE interference or device busy | Usually self-resolves on next poll |
| Setup fails with ConfigEntryNotReady | Device not reachable at startup | HA will retry — power on the device |
| Connects, then the link drops after ~4 s, on repeat | Guardian / D5 V2 (`WP`) station with no user ID stored | Re-add or reconfigure with the user ID the app paired; the startup log names the integration |
| DC Input 1 Power / DC Input 2 Power do not exist | Not a Guardian / D5 V2 station | Those two entities are only created for the `WP` family, where attr 23 carries both inputs |

Enable debug logging for more detail:

```yaml
# configuration.yaml
logger:
  logs:
    custom_components.oupes_mega_ble: debug
```

---

## Understanding the Device Key

**Plain words first: you only ever need the five-digit user ID** — the app shows it
under **Settings** (the cog). Home Assistant works everything else out by itself.
This section explains what it works out, for the curious.

The **device key** (`device_key`) is a short code that authenticates Bluetooth
sessions. The device and the app must agree on the same key for telemetry to flow.

### How the key is derived (Cleanergy app convention)

The official Cleanergy app derives the key from your five-digit user ID:

```python
import hashlib
device_key = hashlib.md5(str(user_uid).encode()).hexdigest()[:10]
```

The app computes the key this way, and the station checks the exact value it was
paired with — on **Guardian / D5 V2** stations the derivation is enforced: saving a
wrong user ID re-derives a wrong key and the station drops the link within seconds
(measured). Two family-specific notes:

- On **Guardian / D5 V2 (`WP`)** stations the paired key *is* that derivation, so
  every station on your account shares one key. It is not unique to a device, and there
  is no key to capture.
- On the older **`TT` (Mega)** stations the key is written during pairing, so two units on
  the same account can carry different keys. That per-unit behaviour comes from the pairing
  procedure; it has not been measured on that family here.

> **Note:** If the Cleanergy app runs before login completes, it falls back to
> uid `"0"` (giving key `cfcd208495`). This can happen if the app is opened
> immediately after a cache clear before the login HTTP response arrives.

### Where the key comes from

During the integration setup (Step 2 above), the screen titled *How would you
like to provide the device key?* offers four methods:

- **Use my Cleanergy user ID:** Give the five-digit user ID and the integration derives
  the key locally. One request is
  never made, and nothing is sent anywhere. This is the option to pick on a `WP` station.
- **Fetch key from Cleanergy cloud account:** Sign in with the email and password you use
  in the app; the integration reads your user ID out of the vendor's own login response and
  derives the key from it. The password is not stored. Pick this if you are unsure, or if
  you do not know your user ID - it is the route that finds it for you.
- **Enter an existing device key:** For a key that is not the derivation. See Option B.
- **Create a new device key (requires factory reset):** Claims a blank station with a
  generated identity. **Does not work on the `WP` family** - measured twice on a Guardian
  6000 V2, once after a factory reset, both ending in a pairing timeout.

### Standalone pairing script

If you want to pair outside of HA — for example, on a laptop for testing —
use `debug_info/pair_device.py` from this repo:

```powershell
# Factory-reset the device first: hold IoT button 5 s until rapid flashing
python debug_info/pair_device.py <MAC> --key <new_key>
```

The script replicates the exact BLE pairing protocol the Cleanergy app uses
(AUTH → handshake polling → CLAIM with key + dummy MQTT token), with no cloud
or app dependency. On the **`TT`/Mega** family pairing completes in one cycle
(~18 seconds, from the captured sequence). On `WP` stations this path does not
complete - measured twice on a Guardian 6000 V2, both ending in a pairing timeout -
which is why the matching UI option says not to use it there.

All `debug_info/` paths are relative to the repo root (`oupes-mega-ble-hass/`).

### WiFi provisioning

The OUPES Mega 1 has an on-board ESP32 WiFi module. WiFi credentials are
provisioned over BLE with the verified config-net CMD1 protocol, not the older
AUTH (0x01) handshake. The Home Assistant integration sends a bind command,
then the credentials, and waits for the device's CMD12 join status.

Use `ble_confignet.py` for standalone provisioning:

```powershell
# Provision WiFi with the existing key
python debug_info/ble_confignet.py <MAC> --key <key> --ssid "MyWiFi_2.4GHz" --psk "MyPassword"

# A target access point may be specified when changing networks
python debug_info/ble_confignet.py <MAC> --key <key> --ssid "MyWiFi_2.4GHz" --psk "MyPassword" --bssid "AA:BB:CC:DD:EE:FF"
```

The SSID limit is 32 UTF-8 bytes and the password limit is 64 UTF-8 bytes.
The setup and reconfigure flows accept an optional access-point BSSID. When
changing networks, provide the target router/AP's BSSID if the device does not
join with the zero-BSSID default. The standalone script accepts the same option.

#### Legacy AUTH provisioning

`pair_device.py` remains available for BLE-only pairing and for the older
WiFi provisioning experiment:

```powershell
# Pair in BLE-only mode
python debug_info/pair_device.py <MAC> --key <key>

# Legacy AUTH WiFi provisioning
python debug_info/pair_device.py <MAC> --key <key> --ssid "MyWiFi_2.4GHz" --psk "MyPassword"

# Specify a different server region (default: wp-cn)
python debug_info/pair_device.py <MAC> --key <key> --ssid "MyWiFi" --psk "MyPassword" --region wp-cn
```

The legacy AUTH implementation carries SSID/password data in the 0x01 handshake
(reverse-engineered from Cleanergy app btsnoop captures):

| Pkt | Index | Content |
|-----|-------|---------|
| 0 | `0x00` | `[2]`=0x01, `[3]`=0x99+len(psk), `[4:19]`=SSID first 15 chars |
| 1 | `0x01` | `[2:19]`=SSID remaining chars (null-padded) |
| 2 | `0x02` | `[2:19]`=WiFi password (null-padded) |
| 3–5 | `0x03`–`0x05` | Zero payload |
| 6 | `0x06` | `[2:4]`=length header, `[4:14]`=key, `[14:19]`=token prefix |
| 7 | `0x07` | `[2:19]`=token bytes 5–21 |
| 8 | `0x08` | `[2:10]`=token bytes 22–29, rest zeros |
| 9 | `0x89` | `[4:9]`=region code (e.g., `wp-cn`) |
| 10 | `0x80` | Negotiation close (same as BLE-only) |

When `--ssid` / `--psk` are omitted, the standard BLE-only AUTH is sent
(packets 0–1 filled with `0x01` padding, packets 7–8 and 0x89 all zeros),
and WiFi remains unconfigured.

**Limits:** SSID max 32 chars, password max 17 chars.

This older mode is retained for compatibility and field comparison. It is
superseded for WiFi provisioning by `ble_confignet.py` and the config-net CMD1
path, which support UTF-8 SSIDs, 64-byte passwords, and an optional BSSID.
The legacy script limits SSIDs to 32 characters and passwords to 17 characters.

> **Note:** After the device accepts the WiFi credentials over BLE, it
> attempts to connect to the specified network. The device connects outbound
> to the cloud broker at `47.252.10.9:8896`, but **only while a phone
> is BLE-paired** — the cloud connection drops when BLE disconnects.
> WiFi provisioning is currently useful for cloud integration or future
> local-WiFi communication; it is not required for BLE-only HA operation.

### Finding an existing key (without cloud login)

> **`WP` (Guardian / D5 V2) readers: skip this section.** Your key is
> `md5(user ID)[:10]` - one command, no phone, no capture. These recipes are also
> misleading on that family: the vendor's own device list reports `device_key` as the
> literal string `"WP"` for these stations, measured on a Guardian 6000 V2. It is a model
> tag, not a binding key, so anyone who runs the listing below and reads `"WP"` will
> conclude their key is two characters long. It is not.

If the device is already paired and you need to recover the key:

**ADB logcat (reported for older stations; not reproduced here):** Connect your
Android phone via USB with USB debugging enabled, then:

```
adb logcat | findstr "8888888888888888888"
```

Open the Cleanergy app — within seconds the terminal prints a JSON line
containing `"device_key":"<your_key>"`.

**PowerShell (no phone needed):**

```powershell
$body = '{"account":"YOUR_EMAIL","password":"YOUR_PASSWORD","client_type":2}'
$r = Invoke-RestMethod -Uri "http://api.upspowerstation.top/api/app/user/login" `
     -Method POST -Body $body -ContentType "application/json"
$token = $r.data.token

$devices = Invoke-RestMethod -Uri "http://api.upspowerstation.top/api/app/device/list" `
           -Headers @{Authorization = "Bearer $token"}
$devices.data | Select-Object name, mac_address, device_id, device_key | Format-Table -AutoSize
```

---

## Debug Tools

The [`debug_info/`](../../debug_info/) directory contains standalone diagnostic
scripts and a detailed [protocol reference](../../debug_info/README.md) covering the
full BLE and WiFi/cloud communication protocol.

Key tools for troubleshooting:

| Script | Purpose |
|--------|---------|
| `debug_info/scan_ble.py` | Scan for TT devices and display live telemetry |
| `debug_info/parse_btsnoop.py` | Parse btsnoop HCI logs from Android bugreports |
| `debug_info/pair_device.py` | Standalone BLE pairing (factory-reset + re-key) |
| `debug_info/probe_key.py` | Try candidate keys against a device to find the right one |
| `debug_info/ble_diag.py` | Verify BLE GATT services and characteristics |

See [`debug_info/README.md`](../../debug_info/README.md) for the complete protocol
documentation, including the pairing/claiming protocol, packet format,
telemetry attribute map, and output control commands.
