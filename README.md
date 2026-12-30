# OUPES Power Station BLE - Home Assistant integration

A Home Assistant integration for OUPES power stations (**Mega**, **Guardian**, **D5 V2**,
**Exodus**, **LP**), the **UPS** family, the **DC 800** alternator charger, the **S2 V2**
(also sold as Mega 2 V2), and the expansion battery packs connected to them. It talks
to the station directly over Bluetooth, or over your LAN for the Mega family. Once the station is
set up, nothing goes through the vendor cloud.

What you get, depending on the model:

- **Readings**: battery charge, input and output power per port, stored energy, time to full and
  time to empty, temperatures, and charge, power, runtime and temperature for each expansion pack.
- **Controls**: switches for the AC, DC and USB outputs.
- **Station settings**: charge limits, backup reserve, AC charging power, standby timers, silent
  mode, night mode and more.

The full list of entities is in the [integration reference](custom_components/oupes_mega_ble/README.md#entities-created).

## Supported stations

| Series | Models | How well tested |
|--------|--------|-----------------|
| **Guardian** | **Guardian 6000 V2** | Maintained and tested here on real hardware |
| | Guardian 6000 (V1), HP2500, D5 V2, D5 V2 Pro, D5 6000 Plus, Mega 2 Pro | Recognised, not tested on hardware. V1 owners: see the [field-test checklist](docs/FIELD-TEST-ORIGINAL-GUARDIAN.md) |
| **Mega** | Mega 1, Mega 2, Mega 3, Mega 5 | Long-standing support from the original project |
| **Exodus** | Exodus 1200, Exodus 1500, Exodus 2400, S024 Lite, S1 Lite | Recognised, not tested on hardware |
| **DC 800** | DC 800 alternator charger | Reported working on real hardware (readings); its settings controls are not accepted yet |
| **UPS** | UPS 800, UPS 1200, UPS 1800 | Recognised, not tested on hardware |
| **Other** | S2 V2 (also sold as Mega 2 V2), S1 V2, S3 V2, S2 V2 Lite, S3 V2 Lite, LP350, LP700, PB300, IPS, 3-in-1, 3-in-1 Simple, HUB | Recognised; S2 V2 / Mega 2 V2 confirmed by a reporter |

"Recognised" means the integration knows the product ID and applies that series' entities and
settings, but nobody here has confirmed it on that model. If yours is one of those, a
[compatibility report](https://github.com/acalcutt/oupes-mega-ble-hass/issues/new/choose) is very
welcome, whether it works or not.

You can tell the two Bluetooth families apart by the name the station advertises: the Guardian /
D5 V2 family shows up as **`WP`** (the S2 V2 / Mega 2 V2 does too), older Mega stations as **`TT`**.
They are set up differently (see below).

## Installation

### What you need

- **Home Assistant 2023.6 or later.**
- **Bluetooth that can reach the station**: an adapter on the machine running Home Assistant, or an
  [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy) (any ESP32) within range of
  the station. Home Assistant uses whichever can hear it. Check **Settings → Devices & Services →
  Bluetooth** first: with no adapter and no proxy listed there, the station cannot be found. Stations
  often live in garages and outbuildings, so an ESP32 next to the unit is usually the fix for range.
- **For a Guardian / D5 V2: the Cleanergy app**, with the station already added to your account.
  Home Assistant reuses the pairing the app made; it cannot pair one of these stations on its own.
  During setup you choose **Fetch key from Cleanergy cloud account** and sign in with the app's
  email and password, which looks up everything Home Assistant needs.

> **WiFi does not work on Guardian / D5 V2 / D5 6000 Plus stations.** Their firmware has no local
> network interface; it only talks to the vendor cloud. Use Bluetooth, through a proxy if the station
> is far away. The WiFi name and password fields you may see during setup only hand your network to
> the station for the vendor app; Home Assistant keeps using Bluetooth either way, so leave them
> blank. (Mega stations can also be read over the LAN, see [Over the LAN](#over-the-lan-mega-family).)

### Marketplace (formerly HACS)

1. **Settings → Marketplace**, then **Add from link** (top right).
2. Paste `https://github.com/acalcutt/oupes-mega-ble-hass` and confirm.
3. Open the repository in **Browse** and install **OUPES Power Station BLE**.
4. **Restart Home Assistant.**

Updates show up under **Marketplace → Installed → Updates**, and as an `Update` entity.

### Manual

1. Copy `custom_components/oupes_mega_ble/` into the `custom_components` folder of your Home
   Assistant config directory.
2. Restart Home Assistant.

### Coming from another copy of this integration

If you installed from `bandit8623/oupes-mega-ble-hass` (merged here at v2.0.21) or
`HeedfulCrayon/...`, add this repository and install it over the top: it uses the same folder and
domain, so your entities and settings carry over. Then untrack the old repository. **Do not
uninstall first**: that deletes the config entry and renames your entities.
[docs/MIGRATING.md](docs/MIGRATING.md) has the details.

## Adding a station

### Guardian / D5 V2 (`WP`)

**Before you start:**

1. **Add the station in the Cleanergy app**, by Bluetooth, on your account. Skip this if it is
   already there.
2. **Free the station's Bluetooth**: turn the phone's Bluetooth off, or force-stop the Cleanergy app.
   The station talks to one Bluetooth client at a time, and a phone still holding it blocks Home
   Assistant completely.
3. **Wake the station**: press the IoT button once. An idle station goes to sleep and will not
   answer.

**Then:**

1. Go to **Settings → Devices & Services**. If the station appears under **Discovered**, click
   **Add**. Otherwise choose **Add Integration → OUPES → Bluetooth** and enter its address (your
   proxy's device list shows it; it advertises as `WP`).
2. When asked how to provide the device key, choose **Fetch key from Cleanergy cloud account** and
   sign in with the email and password you use in the Cleanergy app. It is a one-time request and the
   password is not stored. (The vendor's API is plain HTTP, just as it is for the app.)
3. **Write down the five-digit user ID** Home Assistant shows you. It is a number, not your email
   address. Setup will not finish until you confirm you have it. It is all you need to add the
   station again later, without email, password or internet.
4. Leave **Connection settings** at their defaults and submit.

Entities appear within about 15-20 seconds: about 29 for the station plus five for each expansion
pack. The DC input sensors read 0 W while nothing is plugged in.

**Adding it again later** (after a rebuild or reinstall): choose **Use my Cleanergy user ID** and
enter the five digits. You can also find the number in the Cleanergy app (**Profile → Settings**, the
cog) or on an existing entry under **Configure → Cloud userId**.

**Do not use "Create a new device key"** on these stations. It does not work on this firmware
family.

### Mega (`TT`) and other older models

1. Power the station on and press the IoT button (the indicator flashes).
2. Accept the discovery card under **Settings → Devices & Services**.
3. Choose how to provide the key:
   - **Fetch key from Cleanergy cloud account** if the station is in the Cleanergy app, or
   - **Create a new device key** to pair it from Home Assistant. Factory-reset the station's
     pairing first: hold the IoT button for 5 seconds until it flashes rapidly, then press it once to
     turn the IoT module back on. The Cleanergy app stops reaching the station over Bluetooth after
     this, because Home Assistant has written a new key.

### Over the LAN (Mega family)

Mega stations also answer on your network, on TCP port 5555. Choose **Add Integration → OUPES →
LAN (TCP port 5555)** and enter the station's IP address, plus the **device ID** and **device key**
from its vendor cloud record. Give the station a DHCP reservation, and close the Cleanergy app while
Home Assistant is polling.

## Living with the Cleanergy app

- **One Bluetooth client at a time.** While Home Assistant is connected, the app still shows the
  cloud figures, but live control from the app will not work. If the entities suddenly go
  unavailable while someone is using the app next to the station, that is the phone taking the
  connection; close the app and Home Assistant reconnects on its own.
- **To use the app for a while** (to change a setting, or install a firmware update), **disable** the
  Home Assistant entry from its ⋮ menu. That releases Bluetooth and keeps all your entities. When you
  are done, close the app or turn the phone's Bluetooth off, then enable the entry again. A firmware
  update attempted while Home Assistant is connected says "already up to date" and does nothing.
- **Uninstalling the app is fine**; the pairing lives in the station and on your account.
- **Never remove the station from the app.** That erases the pairing in the station, and only the app
  can pair it again. Factory-resetting the station has the same effect.
- **Don't re-add the station in the app while Home Assistant is connected to it.** The station then
  refuses Home Assistant and a repair issue appears.

## Settings

**Settings → Devices & Services → OUPES → Configure** (the cog). Saving reloads the entry; nothing
on the station changes.

| Setting | What it does |
|---|---|
| **Continuous BLE connection** | Keeps the connection open and receives updates as the station sends them (recommended). Turn it off to connect, read and disconnect on a schedule instead, which lets the app connect in between. |
| **Live update throttle** | Continuous mode: the shortest gap between two updates in Home Assistant, in seconds. Range 1-30, default 1. Raise it to 5 or 10 for a calmer dashboard. |
| **Poll interval** | Polled mode: how often to connect and read, in seconds. Range 10-600, default 30. |
| **Stale timeout** | How long the last values keep showing after the connection fails before entities go unavailable, in minutes. Range 1-120, default 15. |
| **Runtime noise filter** | Upper limit for runtime estimates, which the firmware sometimes reports as nonsense. Default 99 h; raise it only for a very large battery stack. |
| **Cloud userId** | Guardian / D5 V2 only: the user ID the key is derived from. Changing it re-pairs the station. |
| **Debug CSV logging** | Writes attribute values or raw Bluetooth packets to CSV files in your config folder, for troubleshooting. Leave off normally. |

## Troubleshooting

**Entities stay unavailable after setup.** The phone is almost certainly still holding the station
(turn its Bluetooth off or force-stop the app), or the station has gone to sleep (press the IoT
button once).

**It connects, then drops after a few seconds, over and over.** The station is checking against a
different account. Make sure the user ID under **Configure** belongs to the Cleanergy account the
station was added with. This looks like a range problem, but is not one.

**Values froze, but the app still shows the station online.** Look at the station's Bluetooth icon:

- **Blinking**: the station is fine and the Bluetooth proxy is stuck. Unplug and replug the proxy.
- **Solid**: the station is holding a stale session. Close the app or turn off the phone's
  Bluetooth, then press the IoT button briefly, wait ten seconds, and press it again. A *long* press
  is a factory reset, so keep it short.

Home Assistant reconnects within a minute either way, and the pairing survives.

**A station stopped working.** Use **Reconfigure** on the entry. Do **not** delete and re-add it:
entity IDs come from the device name, so a re-add can rename every entity and break your automations.

More detail for Guardian stations is in [docs/GUARDIAN-WP-BLE.md](docs/GUARDIAN-WP-BLE.md).

## What survives what

Measured on a Guardian 6000 V2.

| Situation | Survives? | What it takes |
|---|---|---|
| The station stops working | **yes** | **Reconfigure** the entry. Do not remove and re-add it. |
| Home Assistant rebuilt or the integration reinstalled | **yes** | Re-add with **Use my Cleanergy user ID** and the five-digit number. No app, account or internet needed. |
| The Cleanergy app or the OUPES cloud stops working | **yes** | Nothing, as long as the station keeps its pairing. The integration never calls the vendor after setup. |
| The station is factory-reset or removed from the app | **no** | The station forgets the pairing, and only the app can pair it again. |
| Firmware update | n/a | Only the app can do it. Disable the entry first (see above). |

## Reporting a problem

- **Download diagnostics**: **Settings → Devices & Services → OUPES →** the entry's ⋮ menu →
  **Download diagnostics**. The user ID, device key and openId are redacted, so the file is safe to
  attach to a public issue.
- **Report a problem button**: each station has a button that puts a link in your Home Assistant
  notifications: a pre-filled GitHub issue with a redacted snapshot of the station's entities, plus a
  search for an issue already open about it. Nothing is sent anywhere unless you open the link and
  post it.

[Open an issue](https://github.com/acalcutt/oupes-mega-ble-hass/issues/new/choose)

## Removing the integration

- **Installed from Marketplace**: untrack the repository, restart, then delete the OUPES entry in
  **Settings → Devices & Services**.
- **Installed by hand**: **stop Home Assistant first**, delete `custom_components/oupes_mega_ble/`,
  start it again, then delete the entry.

Deleting the entry removes its entities, so automations and dashboards that use them will break;
search for your OUPES entity IDs first. Nothing is written to the station, so its pairing is
untouched.

## More documentation

- [Integration reference](custom_components/oupes_mega_ble/README.md): every entity, how the
  connection works, re-pairing, device keys
- [Guardian / D5 V2 guide](docs/GUARDIAN-WP-BLE.md): pairing values, how the key is derived, what
  the station's refusals mean
- [Moving between repositories](docs/MIGRATING.md)
- [Protocol reference and debug tools](debug_info/README.md)
- [CHANGELOG.md](CHANGELOG.md): what changed in each release
- Maintainers: [docs/RELEASING.md](docs/RELEASING.md)

## Credits

BLE protocol reverse engineering by [@acalcutt](https://github.com/acalcutt) and
[@HeedfulCrayon](https://github.com/HeedfulCrayon). Guardian / D5 V2 support and v1.3.0 to v2.0.20
by [@bandit8623](https://github.com/bandit8623), developed in their fork and merged back here with
its history intact in December 2026 ([#16](https://github.com/acalcutt/oupes-mega-ble-hass/issues/16));
releases come from this repository from v2.0.21 on.

## License

MIT, see [LICENSE](LICENSE).
