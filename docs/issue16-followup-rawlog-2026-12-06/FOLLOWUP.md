Good news from your three runs - one of them actually changed what the station says.

**Box 1 (replay app claim)**: the station answered us for the first time. Instead of only the
status block we cannot read, it replied with two new message types, and one of them contains your
product id in plain text (`O44A5o`):

```
01 81 | 00 10 | 02 01 00 | de dd a9 b2 d0 8c | 4f 34 34 41 35 6f
              length 16                 id        "O44A5o"
```

Both Mega 1s did this - the one at the main location and the River unit - so it is the model, not
a fluke. That is real progress: the claim gets a substantive reply.

**Box 2 (identity frames)**: the station went completely silent (0 bytes). That confirms an old
finding: identity frames are wrong for this family.

**Box 3 (pokes)**: nothing changed.

What I need now is the whole conversation, not the last six frames. The diagnostics file only keeps
six, which is why I cannot see what leads to those replies.

So, on the **main location Mega 1** (the easy-to-reach one), please:

1. Configure (the gear ⚙ on the entry) → clear the Cleanergy email and password fields first, they
   get auto-filled and block the save → tick **Debug: log raw BLE packets to CSV** and **box 1
   only** ("replay app claim on connect") → Submit.
2. Leave it running 5-10 minutes.
3. Untick both, Submit, then download diagnostics and send it.
4. Also send the CSV: it is in your Home Assistant config folder, named
   `oupes_mega_ble_<your station address>_raw.csv`. Getting it out is whichever way you already
   use - the File editor add-on, Samba, the SSH add-on, or WinSCP over SFTP if you have one of
   those enabled.

Then, if you are willing, the same procedure twice more - box 2 alone with raw logging, then box 3
alone - so those two negatives are confirmed over a longer window than 25 seconds.

One note on the CSV: it contains every Bluetooth frame exchanged with the station, including the
init frames that carry the device key. If you would rather not post it publicly, say so - I can tell
you which lines to delete before attaching it.
