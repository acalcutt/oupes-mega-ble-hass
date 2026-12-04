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

import urllib.parse

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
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
from .sensor import _device_info

ISSUE_URL = "https://github.com/bandit8623/oupes-mega-ble-hass/issues/new"
REPO = "bandit8623/oupes-mega-ble-hass"


def _mac_hint(address: str) -> str:
    """Last two octets only: distinguishes stations in a thread without naming a network."""
    parts = [p for p in str(address or "").split(":") if p]
    return "xx:xx:xx:xx:" + ":".join(parts[-2:]) if len(parts) >= 2 else "unknown"


def _state_counts(hass: HomeAssistant, entry: ConfigEntry) -> list[str]:
    """Entity ids that are unknown/unavailable right now, capped so the URL stays usable."""
    registry = er.async_get(hass)
    bad: list[str] = []
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        state = hass.states.get(entity.entity_id)
        if state is None or state.state in ("unknown", "unavailable"):
            bad.append(f"{entity.entity_id}={state.state if state else 'missing'}")
    return sorted(bad)[:25]


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add the report button for this entry."""
    coordinator: OUPESMegaCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([OUPESReportProblemButton(coordinator, entry)])


class OUPESReportProblemButton(ButtonEntity):
    """Compose a GitHub issue for this station; posts nothing by itself."""

    _attr_has_entity_name = True
    _attr_name = "Report a problem"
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

        body = [
            "### What is wrong?",
            "",
            "<!-- One or two lines: what did you expect, what happened instead? -->",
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
        body += [
            "### Diagnostics",
            "",
            "Please attach the diagnostics file: **Settings -> Devices & services -> OUPES -> "
            "the entry -> Download diagnostics**. It is already redacted (no user id, no device "
            "key, no openId) and makes most questions answerable in one round trip.",
            "",
        ]
        url = (
            f"{ISSUE_URL}?title={urllib.parse.quote(f'[{model}] ')}"
            f"&labels={urllib.parse.quote('bug')}"
            f"&body={urllib.parse.quote(chr(10).join(body))}"
        )
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "title": "Report an OUPES problem",
                "notification_id": f"oupes_report_{self._entry.entry_id}",
                "message": (
                    "Nothing has been sent anywhere.\n\n"
                    f"[Open a GitHub issue with this station's details filled in]({url})\n\n"
                    "Attach the diagnostics file from **Settings -> Devices & services -> OUPES -> "
                    "Download diagnostics** so the report can be answered without a round trip."
                ),
            },
        )
