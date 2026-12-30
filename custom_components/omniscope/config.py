"""Parsed configuration for an Omniscope config entry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry

from .const import (
    CONF_AUDIO_ENTITY,
    CONF_BROWSE_ENTITY,
    CONF_CHILD_ENTITY,
    CONF_DEVICE_CLASS,
    CONF_DEVICE_ID,
    CONF_DEVICE_LINK,
    CONF_DISPLAY_ENTITY,
    CONF_HIDDEN_OPTIONS,
    CONF_HIDDEN_SOURCES,
    CONF_METADATA_ORDER,
    CONF_OPTION_RENAMES,
    CONF_PARENT_SOURCE,
    CONF_PLAYBACK_ENTITY,
    CONF_POWER_ON_ROLES,
    CONF_SELECTION_TIMEOUT,
    CONF_SENTINELS,
    CONF_SOURCE_RENAMES,
    CONF_STATE_RULE,
    DEFAULT_DEVICE_CLASS,
    DEFAULT_DEVICE_LINK,
    DEFAULT_METADATA_ORDER,
    DEFAULT_POWER_ON_ROLES,
    DEFAULT_SELECTION_TIMEOUT,
    DEFAULT_SENTINELS,
    DEFAULT_STATE_RULE,
    ROLE_AUDIO,
    ROLE_DISPLAY,
    ROLE_PLAYBACK,
    SUBENTRY_EXPANSION,
)
from .model import Expansion


@dataclass
class OmniscopeConfig:
    """Everything the entity needs, parsed from entry data/options."""

    name: str
    display_entity: str
    audio_entity: str | None = None
    playback_entity: str | None = None
    browse_entity: str | None = None
    device_class: str = DEFAULT_DEVICE_CLASS
    hidden_sources: list[str] = field(default_factory=list)
    source_renames: dict[str, str] = field(default_factory=dict)
    sentinels: list[str] = field(default_factory=lambda: list(DEFAULT_SENTINELS))
    metadata_order: list[str] = field(
        default_factory=lambda: list(DEFAULT_METADATA_ORDER)
    )
    power_on_roles: list[str] = field(
        default_factory=lambda: list(DEFAULT_POWER_ON_ROLES)
    )
    state_rule: str = DEFAULT_STATE_RULE
    selection_timeout: float = DEFAULT_SELECTION_TIMEOUT
    device_link: str = DEFAULT_DEVICE_LINK
    device_id: str | None = None
    expansions: list[Expansion] = field(default_factory=list)

    @property
    def role_entities(self) -> dict[str, str | None]:
        """Map role name to entity ID (or None if unassigned)."""
        return {
            ROLE_DISPLAY: self.display_entity,
            ROLE_AUDIO: self.audio_entity,
            ROLE_PLAYBACK: self.playback_entity,
        }

    @property
    def tracked_entities(self) -> list[str]:
        """All child entity IDs whose state changes matter."""
        entities = [e for e in self.role_entities.values() if e]
        entities.extend(exp.child_entity for exp in self.expansions)
        if self.browse_entity:
            entities.append(self.browse_entity)
        # Preserve order, drop duplicates (same entity in several roles).
        return list(dict.fromkeys(entities))


def _renames(value: Any) -> dict[str, str]:
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items()}
    return {}


def parse_config(entry: ConfigEntry) -> OmniscopeConfig:
    """Build an OmniscopeConfig from a config entry."""
    data = entry.data
    options = entry.options
    expansions = [
        Expansion(
            parent_source=str(subentry.data[CONF_PARENT_SOURCE]),
            child_entity=str(subentry.data[CONF_CHILD_ENTITY]),
            hidden_options=tuple(subentry.data.get(CONF_HIDDEN_OPTIONS) or ()),
            option_renames=_renames(subentry.data.get(CONF_OPTION_RENAMES)),
        )
        for subentry in entry.subentries.values()
        if subentry.subentry_type == SUBENTRY_EXPANSION
    ]
    return OmniscopeConfig(
        name=entry.title,
        display_entity=data[CONF_DISPLAY_ENTITY],
        audio_entity=data.get(CONF_AUDIO_ENTITY) or None,
        playback_entity=data.get(CONF_PLAYBACK_ENTITY) or None,
        browse_entity=options.get(CONF_BROWSE_ENTITY) or None,
        device_class=data.get(CONF_DEVICE_CLASS, DEFAULT_DEVICE_CLASS),
        hidden_sources=list(options.get(CONF_HIDDEN_SOURCES) or []),
        source_renames=_renames(options.get(CONF_SOURCE_RENAMES)),
        sentinels=list(options.get(CONF_SENTINELS) or DEFAULT_SENTINELS),
        metadata_order=list(options.get(CONF_METADATA_ORDER) or DEFAULT_METADATA_ORDER),
        power_on_roles=list(options.get(CONF_POWER_ON_ROLES) or DEFAULT_POWER_ON_ROLES),
        state_rule=options.get(CONF_STATE_RULE, DEFAULT_STATE_RULE),
        selection_timeout=float(
            options.get(CONF_SELECTION_TIMEOUT, DEFAULT_SELECTION_TIMEOUT)
        ),
        device_link=options.get(CONF_DEVICE_LINK, DEFAULT_DEVICE_LINK),
        device_id=options.get(CONF_DEVICE_ID) or None,
        expansions=expansions,
    )
