"""A "Report a problem" button: opens a GitHub issue with the context already filled in.

Design note (2026-11-30, owner): the integration must not phone home. This button therefore sends
nothing anywhere. It reads the local state, builds a GitHub *new issue* URL with a redacted summary
in the body, and drops that URL into a persistent notification the user can click. The user still
chooses to post it, still attaches the diagnostics file themselves, and nothing leaves the house
unless they press that link.

What the summary must never contain: the numeric user id, the device key, the openId. They are the
station's BLE credentials (the key is md5(user id)[:10]) and this text ends up in a public issue.
The MAC is replaced by its last two octets - enough for a maintainer to tell two stations apart in a
thread, not enough to identify a network.
"""
from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.loader import async_get_integration

from .const import (
    CONF_ADDRESS,
    CONF_CONTINUOUS,
    CONF_DEVICE_ID,
    CONF_IDENTITY_SOURCE,
    CONF_NAME,
    CONF_POLL_INTERVAL,
    CONF_PRODUCT_ID,
    DOMAIN,
    series_from_product_id,    entity_uid,
)
from .coordinator import OUPESMegaCoordinator
from .diagnostics import async_get_config_entry_diagnostics
from .sensor import _device_info

ISSUE_URL = "https://github.com/acalcutt/oupes-mega-ble-hass/issues/new"
REPO = "acalcutt/oupes-mega-ble-hass"


def _mac_hint(address: str) -> str:
    """Last two octets only: distinguishes stations in a thread without naming a network."""
    parts = [p for p in str(address or "").split(":") if p]
    return "xx:xx:xx:xx:" + ":".join(parts[-2:]) if len(parts) >= 2 else "unknown"


def _search_url(address: str) -> str:
    """Open-issue search for this station's fingerprint, so a repeat report lands as
    a comment on the existing issue instead of a new duplicate (owner, 2026-12-05)."""
    q = urllib.parse.quote(
        "is:issue is:open " + _mac_hint(str(address or "")).replace("xx:xx:xx:xx:", ""),
        safe="",
    )
    return f"https://github.com/{REPO}/issues?q={q}"


def _issue_url(model: str, body: list[str]) -> str:
    """The GitHub new-issue URL for a report body."""
    return (
        f"{ISSUE_URL}?title={urllib.parse.quote(f'[{model}] ')}"
        f"&labels={urllib.parse.quote('bug')}"
        f"&body={urllib.parse.quote(chr(10).join(body))}"
    )


def _snapshot_block(lines: list[str]) -> list[str]:
    """The entity-state section of the issue body, as body lines."""
    return [
        "### Entity states at the time of this report",
        "",
        "Filled in automatically from Home Assistant - the entity screen in text form.",
        "Delete any line you'd rather not make public.",
        "",
        "```",
        *lines,
        "```",
        "",
    ]


def _state_counts(hass: HomeAssistant, entry: ConfigEntry) -> list[str]:
    """Entity ids that are unknown/unavailable right now, capped so the URL stays usable."""
    registry = er.async_get(hass)
    bad: list[str] = []
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        state = hass.states.get(entity.entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            bad.append(f"{entity.entity_id}={state.state if state else 'missing'}")
    return sorted(bad)[:25]


STATE_SNAPSHOT_CAP = 60
# GitHub rejects "new issue" URLs over ~8 KB with "Your request URL is too long",
# but the binding limit is the *browser*: a ~7 KB URL made clicking the notification
# do nothing at all (measured 2026-12-05 on a 73-entity station). Stay well under
# what any browser will navigate to.
URL_BUDGET = 4000


def _state_snapshot(hass: HomeAssistant, entry: ConfigEntry) -> list[str]:
    """One line per entity: id, current state, last-changed. Capped so the URL stays usable.

    This is the entity screen in text form: ids and states only, never attributes - attributes can
carry anything a platform decided to put there, and this text is public the moment the user clicks.
    """
    registry = er.async_get(hass)
    lines: list[str] = []
    for entity in sorted(
        er.async_entries_for_config_entry(registry, entry.entry_id),
        key=lambda e: e.entity_id,
    ):
        state = hass.states.get(entity.entity_id)
        if state is None:
            lines.append(f"{entity.entity_id} = missing")
        else:
            lines.append(f"{entity.entity_id} = {state.state} (last changed {state.last_changed})")
        if len(lines) >= STATE_SNAPSHOT_CAP:
            break
    return lines


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the report button for this entry."""
    coordinator: OUPESMegaCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([OUPESReportProblemButton(coordinator, entry)])


class OUPESReportProblemButton(ButtonEntity):
    """Compose a GitHub issue for this station; posts nothing by itself."""

    _attr_has_entity_name = True
    # The "0 - " prefix is not decoration: the device page sorts entity rows by name,
    # and a button buried two-thirds down a 30-row Controls column is a button nobody
    # finds (owner, 2026-12-05, after failing to find it three times). Sorting first
    # puts it at the top of the column, next to where people look.
    _attr_name = "0 - Report a problem"
    _attr_icon = "mdi:bug-outline"
    _attr_entity_category = None

    def __init__(self, coordinator: OUPESMegaCoordinator, entry: ConfigEntry) -> None:
        self.coordinator = coordinator
        self._entry = entry
        self._attr_unique_id = entity_uid(entry, "report_problem")
        self._attr_device_info = _device_info(coordinator)

    async def async_press(self) -> None:
        integration = await async_get_integration(self.hass, DOMAIN)
        version = str(getattr(integration, "version", "") or "unknown")
        product_id = str(self._entry.data.get(CONF_PRODUCT_ID) or "")
        series = series_from_product_id(product_id)
        model = self.coordinator.device_name

        # Write the same redacted diagnostics the UI would give them, so one press
        # produces one file. Best-effort: a read-only config dir must not break the
        # report, and the notification says exactly where the file is (or that it
        # could not be written) - owner, 2026-12-10.
        diag_path: Path | None = None
        diag_error = ""
        try:
            payload = await async_get_config_entry_diagnostics(self.hass, self._entry)
            text = json.dumps(payload, indent=2, default=str)
            target = Path(self.hass.config.config_dir) / (
                f"oupes_diagnostics_{self._entry.entry_id}.json"
            )
            await self.hass.async_add_executor_job(
                lambda: target.write_text(text, encoding="utf-8")
            )
            diag_path = target
        except Exception as exc:  # noqa: BLE001 - never fail a report over the file
            diag_error = str(exc)


        body = [
            "### Before you submit",
            "",
            f"Search the existing issues for this station (`{_mac_hint(self._entry.data.get(CONF_ADDRESS, ''))}`): "
            f"{_search_url(self._entry.data.get(CONF_ADDRESS, ''))} - if your problem is already "
            "reported there, add a comment to that issue instead of creating a new one.",
            "",
            "### What is wrong?",
            "",
            "<!-- One or two lines: what did you expect, what happened instead? -->",
            "",
            "### What to attach (two files)",
            "",
            (
                "- **The diagnostics file**: this button just wrote it to "
                f"`{diag_path}`. If you cannot reach that path, use **Settings -> Devices & "
                "services -> OUPES -> the entry -> the three-dot menu -> Download diagnostics** "
                "instead; it downloads the identical file to your browser. It is redacted - no "
                "user id, no device key, no openId - so it is safe to publish."
                if diag_path is not None
                else "- **The diagnostics file**: **Settings -> Devices & services -> OUPES -> "
                "the entry -> the three-dot menu -> Download diagnostics**. It is redacted - no "
                "user id, no device key, no openId - so it is safe to publish."
                + (f" (This button could not write one here: {diag_error})" if diag_error else "")
            ),
            "- **A screenshot of the vendor app's device page** when readings are wrong or "
            "missing: the states the app shows (charge %, watts, voltages). It is read-only - it "
            "changes nothing on the station - and stays private until you attach it yourself.",
            "",
            "### Quick checks (they explain most silent stations)",
            "",
            "- Turn the phone's Bluetooth off, or force-stop the Cleanergy app, while Home "
            "Assistant connects. The station talks to one Bluetooth client at a time.",
            "- Press the IoT button once if the station looks asleep. An idle station stops "
            "answering.",
            "- Make sure the station was added in the Cleanergy app on the account you signed in "
            "with here.",
            "",
            "### Context (filled in automatically - please leave it)",
            "",
            f"- Integration: **{version}**",
            f"- Model: **{model}** (product id `{product_id or 'unknown'}`, series `{series}`)",
            f"- Station address: `{_mac_hint(self._entry.data.get(CONF_ADDRESS, ''))}` "
            "(last two octets only)",
            f"- Device id: `{str(self._entry.data.get(CONF_DEVICE_ID) or 'unknown')[:8]}`",
            f"- Identity source: {self._entry.options.get(CONF_IDENTITY_SOURCE) or 'unknown'}",
            f"- Poll interval: {self._entry.options.get(CONF_POLL_INTERVAL, 'default')} s, "
            f"continuous connection: {'on' if self._entry.options.get(CONF_CONTINUOUS) else 'off'}",
            "",
        ]
        if series == "unknown":
            body += [
                "### This model is not in our records yet",
                "",
                f"The product id `{product_id or 'none advertised'}` is not in the integration's "
                "model catalog, so it is handled as an unknown family: only the settings and "
                "readings every station is known to share. That is the safe default, not a fault.",
                "",
                "If you include this line in your report, we can add the model properly. Nothing "
                "else is needed for that - the diagnostics below already carry the product id.",
                "",
            ]
        bad = _state_counts(self.hass, self._entry)
        if bad:
            body += [
                f"### Entities not reporting right now ({len(bad)})",
                "",
                "```",
                *bad,
                "```",
                "",
            ]
        snapshot = _state_snapshot(self.hass, self._entry)
        body += [
            "### If this is a device family we don't know yet",
            "",
            "The **vendor app screenshot** asked for above is what maps a new family: it is "
            "read-only and nothing is uploaded by the integration - you choose what to post.",
            "",
        ]
        body += [
            "### Diagnostics",
            "",
            (
                f"Written by this button, already on this machine: `{diag_path}`. It is "
                "redacted (no user id, no device key, no openId). Attach that file if you are "
                "happy to make it public."
                if diag_path is not None
                else "Please attach the diagnostics file: **Settings -> Devices & services -> "
                "OUPES -> the entry -> Download diagnostics**. It is already redacted (no user "
                "id, no device key, no openId) and makes most questions answerable in one round "
                "trip."
                + (f" (The button could not write one here: {diag_error})" if diag_error else "")
            ),
            "",
        ]
        # The snapshot is the only unbounded part of the report, and GitHub rejects
        # "new issue" URLs over ~8 KB ("Your request URL is too long", measured
        # 2026-12-05 on a 73-entity station). Insert as many snapshot lines as fit,
        # and say how many were left out so nobody thinks the list is complete.
        # The trim loop must measure the body it will actually ship - omission note
        # included - or the note itself pushes the URL back over the budget (measured
        # 2026-12-05: loop without the note landed 144 chars over).
        def _fits(kept_lines: list[str]) -> bool:
            probe = body.copy()
            if kept_lines:
                at = probe.index("### If this is a device family we don't know yet")
                probe[at:at] = _snapshot_block(kept_lines)
                if len(kept_lines) < len(snapshot):
                    probe[at : at + 1] = [
                        f"({len(snapshot) - len(kept_lines)} of {len(snapshot)} entity lines "
                        "omitted - the report URL has a length limit; the full list is in the "
                        "diagnostics file.)",
                        "",
                        *probe[at : at + 1],
                    ]
            return len(_issue_url(model, probe)) <= URL_BUDGET

        kept = list(snapshot)
        while kept and not _fits(kept):
            kept.pop()
        if kept:
            at = body.index("### If this is a device family we don't know yet")
            body[at:at] = _snapshot_block(kept)
            if len(kept) < len(snapshot):
                body[at : at + 1] = [
                    f"({len(snapshot) - len(kept)} of {len(snapshot)} entity lines omitted - "
                    "the report URL has a length limit; the full list is in the diagnostics "
                    "file.)",
                    "",
                    *body[at : at + 1],
                ]
        url = _issue_url(model, body)
        # Pressing the button is the user saying "I have something to report": make it
        # unmissable. The repair issue pops as a banner on the integration page and in
        # Settings -> Repairs, next to the pairing-code issue, instead of hiding in a
        # 30-row controls list. It carries the same pre-filled GitHub URL as the
        # notification, so both paths lead to the same place.
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"report_problem_{self._entry.entry_id}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="report_problem",
            translation_placeholders={"name": model, "url": url},
            data={"entry_id": self._entry.entry_id},
        )
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": "Report an OUPES problem",
                "notification_id": f"oupes_report_{self._entry.entry_id}",
                "message": (
                    f"Nothing has been sent anywhere. Three steps:\n\n"
                    f"1. [Open the GitHub issue]({url}) - this station's details are already "
                    "filled in.\n"
                    "2. Describe what is wrong in one or two lines.\n"
                    + (
                        f"3. Attach the diagnostics file this button just wrote: `{diag_path}`"
                        " (or the three-dot menu's Download diagnostics, same file)\n"
                        if diag_path is not None else
                        "3. Attach the diagnostics file: **Settings -> Devices & services -> "
                        "OUPES -> the entry -> Download diagnostics**\n"
                        + (f"   (the button could not write one here: {diag_error})\n"
                           if diag_error else "")
                    )
                    + "   It is already redacted - no user id, no device key, no openId - and "
                    "makes most questions answerable in one round trip.\n\n"
                    "The issue text also lists the quick checks worth doing first (phone "
                    "Bluetooth, IoT button, account).\n\n"
                    "A banner with the same link is now on the integration page, under "
                    "**Settings -> Repairs**, so you can find this again.\n\n"
                    f"Already reported this station? Search first: "
                    f"{_search_url(self._entry.data.get(CONF_ADDRESS, ''))} - comment on the "
                    f"existing issue instead of creating a duplicate.\n\n"
                    f"Plain link, copy-paste if the above does not open: {url}"
                ),
            },
        )
