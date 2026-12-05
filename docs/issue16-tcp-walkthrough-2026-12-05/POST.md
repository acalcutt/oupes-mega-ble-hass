## A second way to connect: the station's own network port

Your Mega 1s read fine over Wi-Fi in the other integration you linked, and that integration does
not use Bluetooth at all — it talks to a small server built into the station on TCP port 5555.
The Bluetooth side of your units is what is stuck (the untagged frames we have been looking at),
not the stations.

So 2.0.8 adds that second channel to this integration. It is a choice when you add a station:
**Bluetooth** stays the default and nothing about your existing entries changes; **Local network
(TCP)** reads the same measurements over port 5555 instead.

Everything else works unchanged — same sensors, same units, same names. The values arrive keyed by
the same attribute numbers the Bluetooth protocol uses (battery %, AC output W, solar W, runtime,
temperature), which is why no entity had to be rewritten for this.

### Before you start

- The station must be reachable from your Home Assistant on **TCP port 5555**. Same network is
  easiest. Across your site-to-site VPN it will only work if that port is routed and allowed
  through — if it is not, the form will tell you plainly ("nothing answered on that address and
  port") rather than half-creating an entry.
- You need the station's **device id** and **device key**. They come from the vendor cloud API
  with your Cleanergy login — the same pair the other integration asks for, so you already have a
  working way to get them for each unit.
- Close the Cleanergy app while HA is connected. The station serves one client at a time.
- Give the station a fixed IP in your router (DHCP reservation). A changed IP later is just a
  re-edit of the entry, not a re-pair.

### Adding it

1. **Settings → Devices & Services → Add Integration → OUPES.** You get the new menu:

   <img src="tcp-1-menu.png" width="720">

2. Choose **Local network (TCP)**. The form asks for host, port, device id, device key, a name and,
   optionally, the product id:

   <img src="tcp-2-form.png" width="720">

   - **Host** — the station's IP, e.g. `192.168.2.50`
   - **Port** — `5555` (change only if yours differs)
   - **Device ID / Device key** — from the vendor API for this station
   - **Name** — becomes the entity id prefix, so pick the final name now; renaming later renames
     every entity id
   - **Product id** — optional but worth filling in for a Mega 1: `O44A5o`. Some model-specific
     sensors only appear when the product id is known.

3. Submit. It performs a real subscription before saving, and the two failures read differently:
   - refused credentials: *"The station rejected the subscription: the device id or device key
     does not match."*
   - wrong address, station asleep, app holding the connection, or the port not routed over the
     VPN: *"Nothing answered on that address and port. Check the station is powered, on the same
     network, and that the Cleanergy app is not connected to it."*

   Nothing is created in either case, so a failed attempt leaves no half-configured entry.

### After it connects

- You will have a **new set of entities** (they take their names from the name you typed). The old
  Bluetooth entry for that station is still there — disable or delete it so you are not looking at
  two sets of the same thing.
- Diagnostics now record which channel an entry uses, under `entry.data.transport`: `"tcp"` or
  `"ble"`. A report that does not say which one cannot be triaged, so it is always recorded.
- Expansion batteries: the Bluetooth stream says which pack a reading belongs to; the TCP replies
  we have seen do not, so External Battery rows will not appear on a TCP entry. If you do have an
  expansion pack on that unit, tell me and I will look at what the port reports for it.
- Treat the **control** entities (switches and numbers) as read-only for now on TCP entries. Reading
  has been verified against a working implementation; writing has not been tested on this channel.

### What I would like back

1. Whether the TCP entry connects on each Mega 1, and what the sensors show compared with the
   Cleanergy app at the same moment (battery %, AC output W, solar W).
2. A diagnostics download from the **TCP** entry once it has run for a few minutes.
3. If port 5555 is not reachable over your VPN, say so and we will go back to the Bluetooth side —
   that is the remaining open question, and knowing TCP is blocked is itself useful.

The Bluetooth problem is not abandoned: the untagged frames your units answer with are a separate
issue and I am still working that thread. This channel is so the stations' data is usable meanwhile.
