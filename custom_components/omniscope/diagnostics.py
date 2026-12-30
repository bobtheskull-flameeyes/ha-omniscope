"""Diagnostics support for Omniscope."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import OmniscopeConfigEntry
from .config import parse_config


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: OmniscopeConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry.

    Entity IDs are included deliberately: for a helper that merges other
    entities, they are the useful part. There are no credentials to redact.
    """
    config = parse_config(entry)
    children: dict[str, Any] = {}
    for entity_id in config.tracked_entities:
        state = hass.states.get(entity_id)
        children[entity_id] = (
            {"state": state.state, "attributes": dict(state.attributes)}
            if state is not None
            else None
        )
    return {
        "title": entry.title,
        "data": dict(entry.data),
        "options": dict(entry.options),
        "subentries": [
            {
                "type": subentry.subentry_type,
                "title": subentry.title,
                "data": dict(subentry.data),
            }
            for subentry in entry.subentries.values()
        ],
        "children": children,
        "missing_entities": entry.runtime_data.missing_entities,
        "last_selection": entry.runtime_data.last_selection,
    }
