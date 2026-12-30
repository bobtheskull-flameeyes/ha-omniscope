"""Fixtures for Omniscope tests."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import HomeAssistant, ServiceCall
from pytest_homeassistant.common import MockConfigEntry

DOMAIN = "omniscope"
TV = "media_player.tv"
SOUNDBAR = "media_player.soundbar"
CAST = "media_player.cast"
SWITCH = "select.hdmi_switch"
OMNI = "media_player.home_theatre"

TV_FEATURES = (
    MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.STOP
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_MUTE
)
SOUNDBAR_FEATURES = (
    MediaPlayerEntityFeature.TURN_ON
    | MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.SELECT_SOUND_MODE
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.VOLUME_MUTE
    | MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
)
CAST_FEATURES = (
    MediaPlayerEntityFeature.TURN_OFF
    | MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.STOP
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
    | MediaPlayerEntityFeature.SEEK
    | MediaPlayerEntityFeature.PLAY_MEDIA
    | MediaPlayerEntityFeature.BROWSE_MEDIA
)

TV_SOURCES = [
    "Game Console",
    "HDMI 1",
    "HDMI 2",
    "HDMI 3 (eARC/ARC)",
    "HDMI 4",
    "PortalBox",
    "AV",
    "Help",
]
SWITCH_OPTIONS = ["Retro Console", "Portal", "Old Console", "Media Box"]
SOUNDBAR_SOURCES = ["TV", "HDMI1", "HDMI2", "Analog", "Bluetooth Audio"]


def set_children(
    hass: HomeAssistant,
    *,
    tv_state: str = "on",
    tv_source: str | None = "HDMI 1",
    tv_title: str | None = "Smart TV",
    soundbar_state: str = "idle",
    soundbar_source: str | None = "HDMI1",
    cast_state: str = "idle",
    cast_title: str | None = "Cast Movie",
    cast_app: str | None = "Video App",
    cast_duration: int | None = 3600,
    cast_position: int | None = 120,
    switch_option: str = "Media Box",
) -> None:
    """Create the generic reference-setup child entities."""
    hass.states.async_set(
        TV,
        tv_state,
        {
            "friendly_name": "TV",
            "source": tv_source,
            "source_list": TV_SOURCES,
            "volume_level": 0.5,
            "is_volume_muted": False,
            "media_title": tv_title,
            "media_content_type": "app",
            "app_name": "Smart TV",
            "supported_features": int(TV_FEATURES),
        },
    )
    hass.states.async_set(
        SOUNDBAR,
        soundbar_state,
        {
            "friendly_name": "Soundbar",
            "source": soundbar_source,
            "source_list": SOUNDBAR_SOURCES,
            "volume_level": 0.22,
            "is_volume_muted": False,
            "sound_mode": "Music",
            "sound_mode_list": ["Auto Sound", "Cinema", "Music"],
            "media_title": "Soundbar Track",
            "media_artist": "Soundbar Artist",
            "supported_features": int(SOUNDBAR_FEATURES),
        },
    )
    hass.states.async_set(
        CAST,
        cast_state,
        {
            "friendly_name": "Cast",
            "media_title": cast_title,
            "media_artist": "Cast Artist",
            "media_album_name": "Cast Album",
            "media_content_type": "video",
            "media_duration": cast_duration,
            "media_position": cast_position,
            "app_name": cast_app,
            "supported_features": int(CAST_FEATURES),
        },
    )
    hass.states.async_set(
        SWITCH,
        switch_option,
        {"friendly_name": "HDMI Switch", "options": SWITCH_OPTIONS},
    )


def make_entry(
    hass: HomeAssistant,
    *,
    options: dict[str, Any] | None = None,
    subentries: list[dict[str, Any]] | None = None,
    data: dict[str, Any] | None = None,
) -> MockConfigEntry:
    """Create (but do not set up) an Omniscope config entry."""
    if subentries is None:
        subentries = [
            {
                "subentry_type": "expansion",
                "data": {
                    "parent_source": "HDMI 2",
                    "child_entity": SWITCH,
                    "hidden_options": [],
                    "option_renames": {},
                },
                "title": "HDMI 2 expansion",
                "unique_id": "HDMI 2",
            },
            {
                "subentry_type": "expansion",
                "data": {
                    "parent_source": "HDMI 3 (eARC/ARC)",
                    "child_entity": SOUNDBAR,
                    "hidden_options": ["TV", "Analog", "Bluetooth Audio"],
                    "option_renames": {
                        "HDMI1": "Media Server",
                        "HDMI2": "Games Console",
                    },
                },
                "title": "HDMI 3 (eARC/ARC) expansion",
                "unique_id": "HDMI 3 (eARC/ARC)",
            },
        ]
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Home Theatre",
        data=data
        or {
            "display_entity": TV,
            "audio_entity": SOUNDBAR,
            "playback_entity": CAST,
            "device_class": "tv",
        },
        options=options
        if options is not None
        else {
            "hidden_sources": ["AV", "Help"],
            "source_renames": {"PortalBox": "Portal"},
            "selection_timeout": 1,
        },
        subentries_data=subentries,
    )
    entry.add_to_hass(hass)
    return entry


class ServiceRecorder:
    """Records child service calls; delegates Omniscope's own to the entity.

    Registering mock ``media_player`` services replaces the entity-service
    handlers, so calls targeting the Omniscope entity itself are routed to
    the entity object directly.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.fail_for: set[tuple[str, str]] = set()

    def register(self) -> None:
        for service in (
            "turn_on",
            "turn_off",
            "volume_set",
            "volume_up",
            "volume_down",
            "volume_mute",
            "select_source",
            "select_sound_mode",
            "media_play",
            "media_pause",
            "media_stop",
            "media_next_track",
            "media_previous_track",
            "media_seek",
            "repeat_set",
            "shuffle_set",
            "play_media",
        ):
            self.hass.services.async_register(
                "media_player", service, self._make_handler(service)
            )
        self.hass.services.async_register(
            "select", "select_option", self._make_handler("select_option")
        )

    def _make_handler(self, service: str) -> Callable:
        async def handler(call: ServiceCall) -> None:
            entity_id = call.data.get("entity_id")
            if entity_id == OMNI:
                await self._delegate(service, call.data)
                return
            self.calls.append((service, entity_id, dict(call.data)))
            if (service, entity_id) in self.fail_for:
                from homeassistant.exceptions import HomeAssistantError

                raise HomeAssistantError(f"{service} failed for {entity_id}")
            self._apply(service, entity_id, call.data)

        return handler

    async def _delegate(self, service: str, data: dict[str, Any]) -> None:
        entry = self.hass.config_entries.async_entries(DOMAIN)[0]
        entity = entry.runtime_data.entity
        methods = {
            "turn_on": lambda: entity.async_turn_on(),
            "turn_off": lambda: entity.async_turn_off(),
            "volume_set": lambda: entity.async_set_volume_level(data["volume_level"]),
            "volume_up": lambda: entity.async_volume_up(),
            "volume_down": lambda: entity.async_volume_down(),
            "volume_mute": lambda: entity.async_mute_volume(data["is_volume_muted"]),
            "select_source": lambda: entity.async_select_source(data["source"]),
            "select_sound_mode": lambda: entity.async_select_sound_mode(
                data["sound_mode"]
            ),
            "media_play": lambda: entity.async_media_play(),
            "media_pause": lambda: entity.async_media_pause(),
            "media_stop": lambda: entity.async_media_stop(),
            "media_next_track": lambda: entity.async_media_next_track(),
            "media_previous_track": lambda: entity.async_media_previous_track(),
            "media_seek": lambda: entity.async_media_seek(data["seek_position"]),
            "repeat_set": lambda: entity.async_set_repeat(data["repeat"]),
            "shuffle_set": lambda: entity.async_set_shuffle(data["shuffle"]),
            "play_media": lambda: entity.async_play_media(
                data["media_content_type"], data["media_content_id"]
            ),
        }
        await methods[service]()

    def _apply(self, service: str, entity_id: str, data: dict[str, Any]) -> None:
        """Reflect child service calls into child states, like real devices."""
        state = self.hass.states.get(entity_id)
        if state is None:
            return
        attrs = dict(state.attributes)
        new_state = state.state
        if service == "turn_on":
            new_state = "on"
        elif service == "turn_off":
            new_state = "off"
        elif service == "select_source":
            attrs["source"] = data["source"]
        elif service == "select_option":
            new_state = data["option"]
        elif service == "volume_set":
            attrs["volume_level"] = data["volume_level"]
        elif service == "volume_mute":
            attrs["is_volume_muted"] = data["is_volume_muted"]
        elif service == "select_sound_mode":
            attrs["sound_mode"] = data["sound_mode"]
        self.hass.states.async_set(entity_id, new_state, attrs)


@pytest.fixture
def recorder(hass: HomeAssistant) -> ServiceRecorder:
    """Service recorder fixture."""
    rec = ServiceRecorder(hass)
    rec.register()
    return rec


async def setup_omniscope(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    recorder: ServiceRecorder | None = None,
) -> MockConfigEntry:
    """Set up an Omniscope entry and wait for it to settle."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    if recorder is not None:
        # The media_player component registers its entity services during
        # setup, replacing the mocks; register them again so child calls
        # are recorded (calls to Omniscope itself are delegated).
        recorder.register()
    return entry
