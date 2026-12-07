## If none of them makes a difference

There is one more thing that would help, and it is more useful than another round of switches: a
capture of what the vendor app itself sends over Bluetooth.

On Android:

1. Settings → About phone → tap **Build number** seven times to unlock Developer options
   (if it is not already on).
2. Settings → System → Developer options → turn on **Enable Bluetooth HCI snoop log**.
3. Force-stop the Cleanergy app, then open it, go into this station's device page, leave it open
   for ~30 seconds, and close the app.
4. The log is written to `/sdcard/btsnoop_hci.log` — share that file (email it to yourself, or
   attach it to the issue). It is a Bluetooth capture, not a screen recording: it contains the
   frames exchanged with the station.
5. Turn the developer option back off afterwards.

That log is the difference between guessing what the app does and reading it. From it I can list the
exact frames the app sends when it opens the device page, compare them with what this integration
sends, and aim the next build at the real difference.

Fair warning about privacy: the capture contains Bluetooth traffic with all devices that were
active while it was on, and app traffic can include the station's key. If you would rather not post
it publicly, say so and we will find another way - I can tell you which sections to trim.
