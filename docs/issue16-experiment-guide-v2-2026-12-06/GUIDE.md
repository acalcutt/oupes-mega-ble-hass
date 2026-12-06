## Four experiment switches - corrected instructions

The build adds four checkboxes, all off by default. They are not settings; they are ways to poke the
Bluetooth behaviour from your side, one at a time.

**Where:** Settings -> Devices & Services -> OUPES Battery Systems -> the entry -> **Configure**
(the gear / cog button at the right-hand end of the entry row). The checkboxes are at the bottom of
that form.

### Every run is the same five steps

1. Tick the box (or boxes) for that test, **and** tick **Debug: log raw BLE packets to CSV**.
   Leave the other Debug box (attribute values) off.
2. Leave it running 5-10 minutes.
3. **Download diagnostics first** - before unticking anything - so the file shows what was on.
4. Send me the diagnostics and the CSV.
5. Then untick everything and save.

The only thing that changes between tests is which boxes you tick in step 1.

### Before every Submit

Clear the **Cleanergy email** and **Cleanergy password** fields. Your browser fills them in, and
while they are filled the form tries a cloud login first; if that fails, the whole form refuses to
save and your changes silently do nothing.

### The four switches

1. **Replay app claim on connect** - sends the vendor app's own "claim this station" sequence once
   per connection.
2. **Send identity frames on this family** - sends the account-identity frames even on families that
   normally do not use them. On a Mega this makes the station go silent, so it is here for
   completeness, not as a fix.
3. **Send app keepalive pokes** - sends the two small "still there?" frames the app sends.
4. **Send app token AUTH (0xA3)** - sends the authentication frame the app uses, which differs from
   ours by carrying a token.

### Tests to run, in this order

- **Test 4** - box 4 only (1, 2 and 3 off).
- **Test A** - box 1 ticked, and **Continuous BLE connection** turned on.
- **Test B** - continuous back off, boxes 1 and 3 ticked together.

Running box 4 with continuous on is fine - it does not change the frame that is sent, so there is
no need to redo it.

### About the files

Neither file needs editing before you send it. The raw log only records the attribute queries going
out and everything coming back; the frames that carry the station key are not written to it at all.
Earlier advice about trimming lines out was unnecessary - sorry for the run-around.

### If nothing changes

The next step is a capture of what the vendor app itself sends over Bluetooth (Android's Bluetooth
HCI snoop log). I will send that separately if we get there.
