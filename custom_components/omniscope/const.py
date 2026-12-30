"""Constants for the Omniscope integration."""

from __future__ import annotations

DOMAIN = "omniscope"

CONF_NAME = "name"
CONF_DISPLAY_ENTITY = "display_entity"
CONF_AUDIO_ENTITY = "audio_entity"
CONF_PLAYBACK_ENTITY = "playback_entity"
CONF_DEVICE_CLASS = "device_class"
CONF_BROWSE_ENTITY = "browse_entity"
CONF_HIDDEN_SOURCES = "hidden_sources"
CONF_SOURCE_RENAMES = "source_renames"
CONF_SENTINELS = "sentinels"
CONF_METADATA_ORDER = "metadata_order"
CONF_POWER_ON_ROLES = "power_on_roles"
CONF_STATE_RULE = "state_rule"
CONF_SELECTION_TIMEOUT = "selection_timeout"
CONF_DEVICE_LINK = "device_link"
CONF_DEVICE_ID = "device_id"

# Expansion subentry fields.
CONF_PARENT_SOURCE = "parent_source"
CONF_CHILD_ENTITY = "child_entity"
CONF_HIDDEN_OPTIONS = "hidden_options"
CONF_OPTION_RENAMES = "option_renames"

SUBENTRY_EXPANSION = "expansion"

ROLE_DISPLAY = "display"
ROLE_AUDIO = "audio"
ROLE_PLAYBACK = "playback"
ROLES = (ROLE_DISPLAY, ROLE_AUDIO, ROLE_PLAYBACK)

ROLE_CONF = {
    ROLE_DISPLAY: CONF_DISPLAY_ENTITY,
    ROLE_AUDIO: CONF_AUDIO_ENTITY,
    ROLE_PLAYBACK: CONF_PLAYBACK_ENTITY,
}

DEFAULT_DEVICE_CLASS = "tv"
DEFAULT_SENTINELS = ["App", "Smart TV"]
DEFAULT_METADATA_ORDER = [ROLE_PLAYBACK, ROLE_DISPLAY, ROLE_AUDIO]
DEFAULT_POWER_ON_ROLES = [ROLE_DISPLAY, ROLE_AUDIO]
DEFAULT_STATE_RULE = "any"
DEFAULT_SELECTION_TIMEOUT = 10
# Own service device by default: attaching to the display's device makes
# Home Assistant prefix the friendly name and initial entity ID with the
# area/device name, doubling the entry title. Display/selected attachment
# remains available in options for those who prefer it.
DEFAULT_DEVICE_LINK = "own"

STATE_RULES = ("any", "all", "display")
DEVICE_LINKS = ("display", "selected", "own", "none")
DEVICE_CLASSES = ("tv", "receiver", "speaker")
