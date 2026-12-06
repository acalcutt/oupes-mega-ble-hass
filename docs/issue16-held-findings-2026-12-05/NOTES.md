# Held findings — do not post yet (owner, 2026-12-05)

Material gathered while waiting on akessel56's switch results. Owner's instruction: keep it for
reveal once his data arrives, rather than sending it now.

## From upstream issue #1 ("aiobmsble driver?", April 2026)

The thread is about porting the BLE protocol into patman15/aiobmsble. Three statements matter:

1. **The device key is per-account, not per-station.** acalcutt, 2026-04-09:
   `device_key = hashlib.md5(str(user_uid).encode()).hexdigest()[:10]`, set on the station during
   the app's Bluetooth pairing step.
2. **HA can install its own key on a Mega 1.** acalcutt, same day: *"I think I have got it so my home
   assistant plugin can generate its own device key and set it on the oupes device as part of the
   process. I was able to generate my own key and connect both mega 1 devices i have with their own
   key. This method does require a reset of the iot settings though."*
   Two units, same model as the reporter's, is the strongest evidence we have for any BLE remedy.
3. **Continuous mode was more stable** for the original author, and holding the link blocks the app.

## Frame comparison (measured here, 2026-12-05)

csuich2 posted a Mega 1 handshake RX while testing (with the author's own key installed):

    01 80 01 01 03 00 01 00 00 00 c0 00 00 00 37 bf c9 3f  c0 25

akessel56's untagged block, same 20 bytes:

    01 80 01 01 01 00 01 00 00 00 fd 01 00 00 33 bf c9 3f  03 40   (and variants)

Same layout; differences are byte 4 (0x03 vs 0x01), the value at bytes 10-13, and one float
(1.5766 vs 1.5761). A station that is reportedly working answers in *this same block format*, which
argues that the block format is not the defect - the pairing state is.

## What this changes if it holds

The BLE remedy for the reporter is most likely: reset the IoT settings, then pair from HA so HA's
generated key is what the station stores (the integration already has that pairing path). Post it as
the primary suggestion only if the switch results point the same way; the token-AUTH gate
(`token_auth`, built and held uncommitted) stays a fallback hypothesis.
