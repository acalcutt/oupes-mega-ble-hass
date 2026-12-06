Thanks - that log was exactly what I needed.

Your station is now clearly telling us who it is: every cycle it sends its address and the product
id `O44A5o` back to us. What it still will not do is send the actual readings. So the claim works
partway.

The app keeps the connection open and keeps nudging the station, and that is probably why the app
gets readings and we do not. Two quick things to try, both just checkboxes:

**Test A** - tick box 1 (claim) and turn **Continuous BLE connection** on. Leave raw logging on.

**Test B** - turn continuous back off, tick box 1 and box 3 (pokes) together. Raw logging on.

Run each for 5-10 minutes, then untick everything, download diagnostics and send it with the CSV, same
as last time.

Remember to clear the Cleanergy email and password fields before every Submit - they auto-fill and
make the save silently fail.

No rush, whenever is convenient.
