"""The Omniscope integration.

One media player for a whole home theatre: display, audio and playback
entities merged by role, with a flattened virtual source list.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

PLATFORMS = [Platform.MEDIA_PLAYER]


@dataclass
class OmniscopeRuntimeData:
    """Runtime data for an Omniscope config entry."""

    entity: Any = None
    last_selection: dict[str, Any] | None = None
    missing_entities: list[str] = field(default_factory=list)


type OmniscopeConfigEntry = ConfigEntry[OmniscopeRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: OmniscopeConfigEntry) -> bool:
    """Set up Omniscope from a config entry."""
    entry.runtime_data = OmniscopeRuntimeData()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OmniscopeConfigEntry) -> bool:
    """Unload an Omniscope config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(
    hass: HomeAssistant, entry: OmniscopeConfigEntry
) -> None:
    """Reload the entry when options or subentries change."""
    await hass.config_entries.async_reload(entry.entry_id)
