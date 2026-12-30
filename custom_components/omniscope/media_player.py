"""Media player platform for Omniscope."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from homeassistant.components.media_player import (
    BrowseMedia,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    RepeatMode,
)
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.device import async_entity_id_to_device
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import slugify

from . import OmniscopeConfigEntry
from .config import OmniscopeConfig, parse_config
from .const import (
    DOMAIN,
    ROLE_AUDIO,
    ROLE_DISPLAY,
    ROLE_PLAYBACK,
    ROLES,
)
from .model import (
    SourceOption,
    build_source_list,
    child_current_option,
    child_options,
    detect_source,
    provider_order,
    resolve_metadata,
)

_LOGGER = logging.getLogger(__name__)

# States that count as "the display is awake enough to accept input changes".
_AWAKE_STATES = {
    MediaPlayerState.ON,
    MediaPlayerState.PLAYING,
    MediaPlayerState.PAUSED,
    MediaPlayerState.BUFFERING,
    MediaPlayerState.IDLE,
}
_PLAYBACK_STATES = {
    MediaPlayerState.PLAYING,
    MediaPlayerState.PAUSED,
    MediaPlayerState.BUFFERING,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OmniscopeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the Omniscope media player from a config entry."""
    async_add_entities([OmniscopeMediaPlayer(hass, entry)])


class OmniscopeMediaPlayer(MediaPlayerEntity):
    """A media player merged from display/audio/playback child entities."""

    _attr_should_poll = False

    def __init__(self, hass: HomeAssistant, entry: OmniscopeConfigEntry) -> None:
        """Initialise the merged player."""
        self.hass = hass
        self._entry = entry
        self._config: OmniscopeConfig = parse_config(entry)
        # Suggest the entity ID from the entry title alone. Without this,
        # Home Assistant derives the initial ID from area + device +
        # entity name parts, producing e.g.
        # media_player.lounge_<tv model>_home_theatre.
        self.entity_id = f"media_player.{slugify(entry.title) or 'omniscope'}"
        self._attr_unique_id = entry.entry_id
        self._attr_device_class = MediaPlayerDeviceClass(self._config.device_class)
        self._pending_source: str | None = None
        self._selection_lock = asyncio.Lock()
        self._link_device()

    # -- device attachment -------------------------------------------------

    def _link_device(self) -> None:
        """Attach to a device and set the entity name accordingly.

        Display/selected attachment follows the core helper pattern (like
        Generic Thermostat): the entity is linked to the source entity's
        device via ``device_entry`` and Omniscope's config entry is never
        added to that device. Home Assistant prefixes the friendly name
        of a device-attached entity with the device name, so that mode
        reads "<device> <title>".

        The default is an own service-type device named after the entry
        title, with the entity as its primary (unnamed) entity, so the
        friendly name is exactly the entry title.
        """
        config = self._config
        if config.device_link == "none":
            self._attr_has_entity_name = False
            self._attr_name = self._entry.title
            return
        device_entry = None
        if config.device_link == "display":
            device_entry = async_entity_id_to_device(self.hass, config.display_entity)
        elif config.device_link == "selected" and config.device_id:
            device_entry = dr.async_get(self.hass).async_get(config.device_id)
        if device_entry is not None:
            self.device_entry = device_entry
            self._attr_has_entity_name = False
            self._attr_name = self._entry.title
            return
        # Own service-type device (default, or no device to link to).
        self._attr_has_entity_name = True
        self._attr_name = None
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=self._entry.title,
            manufacturer="Omniscope",
            entry_type=DeviceEntryType.SERVICE,
        )

    # -- lifecycle ---------------------------------------------------------

    async def async_added_to_hass(self) -> None:
        """Register state tracking and repair checks."""
        await super().async_added_to_hass()
        self._entry.runtime_data.entity = self
        self.async_on_remove(
            async_track_state_change_event(
                self.hass,
                self._config.tracked_entities,
                self._handle_child_change,
            )
        )
        self._check_missing_entities()

    @callback
    def _handle_child_change(self, event: Event) -> None:
        self._check_missing_entities()
        self.async_write_ha_state()

    def _check_missing_entities(self) -> None:
        """Raise/clear repair issues for child entities that vanished."""
        registry = er.async_get(self.hass)
        missing: list[str] = []
        for entity_id in self._config.tracked_entities:
            if (
                self.hass.states.get(entity_id) is None
                and registry.async_get(entity_id) is None
            ):
                missing.append(entity_id)
        self._entry.runtime_data.missing_entities = missing
        issue_id = f"missing_child_{self._entry.entry_id}"
        if missing:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="missing_child",
                translation_placeholders={
                    "name": self._entry.title,
                    "entities": ", ".join(missing),
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)

    # -- child state helpers ----------------------------------------------

    def _state(self, entity_id: str | None) -> State | None:
        if entity_id is None:
            return None
        return self.hass.states.get(entity_id)

    def _role_state(self, role: str) -> State | None:
        return self._state(self._config.role_entities.get(role))

    def _features(self, entity_id: str | None) -> MediaPlayerEntityFeature:
        state = self._state(entity_id)
        if state is None:
            return MediaPlayerEntityFeature(0)
        return MediaPlayerEntityFeature(
            int(state.attributes.get("supported_features") or 0)
        )

    @property
    def _audio_entity(self) -> str:
        return self._config.audio_entity or self._config.display_entity

    def _metadata(self) -> tuple[dict[str, Any], str | None]:
        states = {role: self._role_state(role) for role in ROLES}
        order = provider_order(
            self._config.metadata_order,
            states[ROLE_DISPLAY],
            self._config.sentinels,
        )
        return resolve_metadata(states, order, self._config.sentinels)

    def _active_provider(self) -> str | None:
        _, provider = self._metadata()
        return provider

    def _transport_target(self, feature: MediaPlayerEntityFeature) -> str | None:
        """Entity that should receive a transport command."""
        candidates: list[str | None] = []
        provider = self._active_provider()
        if provider is not None:
            candidates.append(self._config.role_entities.get(provider))
        candidates.extend(
            [
                self._config.playback_entity,
                self._config.display_entity,
                self._config.audio_entity,
            ]
        )
        for entity_id in dict.fromkeys(candidates):
            if entity_id and feature in self._features(entity_id):
                return entity_id
        # Nobody advertises it; fall back to the display so the user gets
        # the child's own error rather than silence.
        return self._config.display_entity

    # -- sources -----------------------------------------------------------

    def _source_options(self) -> list[SourceOption]:
        display_state = self._role_state(ROLE_DISPLAY)
        display_sources = child_options(display_state)
        expansion_options = {
            exp.child_entity: child_options(self._state(exp.child_entity))
            for exp in self._config.expansions
        }
        return build_source_list(
            display_sources,
            self._config.hidden_sources,
            self._config.source_renames,
            self._config.expansions,
            expansion_options,
        )

    @property
    def source_list(self) -> list[str]:
        """Flattened, renamed, pruned source list."""
        return list(dict.fromkeys(o.name for o in self._source_options()))

    @property
    def source(self) -> str | None:
        """Currently detected source."""
        display_state = self._role_state(ROLE_DISPLAY)
        display_source = (
            display_state.attributes.get("source") if display_state else None
        )
        child_current = {
            exp.child_entity: child_current_option(self._state(exp.child_entity))
            for exp in self._config.expansions
        }
        app_fallback = None
        playback_state = self._role_state(ROLE_PLAYBACK)
        if playback_state is not None:
            app_fallback = playback_state.attributes.get("app_name")
        # Texts that may corroborate which display input is showing when
        # the display itself reports no source (see detect_source).
        corroborating: list[str] = []
        for role in ROLES:
            role_state = self._role_state(role)
            if role_state is None:
                continue
            for attribute in ("media_title", "app_name"):
                value = role_state.attributes.get(attribute)
                if isinstance(value, str) and value:
                    corroborating.append(value)
        return detect_source(
            self._source_options(),
            str(display_source) if display_source is not None else None,
            child_current,
            str(app_fallback) if app_fallback else None,
            tuple(corroborating),
        )

    # -- state and attributes ---------------------------------------------

    @property
    def available(self) -> bool:
        """Unavailable only when every role entity is gone/unavailable."""
        for role in ROLES:
            entity_id = self._config.role_entities.get(role)
            if entity_id is None:
                continue
            state = self._state(entity_id)
            if state is not None and state.state not in (
                STATE_UNAVAILABLE,
                STATE_UNKNOWN,
            ):
                return True
        return False

    @property
    def state(self) -> MediaPlayerState | None:
        """Derived state."""
        # Playback state from the active provider wins.
        provider = self._active_provider()
        if provider is not None:
            provider_state = self._role_state(provider)
            if provider_state is not None:
                try:
                    state = MediaPlayerState(provider_state.state)
                except ValueError:
                    state = None
                if state in _PLAYBACK_STATES:
                    return state
        # Also honour a playing/paused playback entity even if it did not
        # supply the title (e.g. display title is not a sentinel).
        for role in (ROLE_PLAYBACK, ROLE_DISPLAY, ROLE_AUDIO):
            role_state = self._role_state(role)
            if role_state is None:
                continue
            try:
                state = MediaPlayerState(role_state.state)
            except ValueError:
                continue
            if state in _PLAYBACK_STATES:
                return state

        power_states = [
            self._role_state(role)
            for role in self._config.power_on_roles
            if self._config.role_entities.get(role)
        ]
        awake = [
            s is not None and s.state in {str(x) for x in _AWAKE_STATES}
            for s in power_states
        ]
        rule = self._config.state_rule
        if rule == "all":
            is_on = bool(awake) and all(awake)
        elif rule == "display":
            display_state = self._role_state(ROLE_DISPLAY)
            is_on = display_state is not None and display_state.state in {
                str(x) for x in _AWAKE_STATES
            }
        else:  # any
            is_on = any(awake)
        if is_on:
            display_state = self._role_state(ROLE_DISPLAY)
            if display_state is not None and display_state.state == "idle":
                # Display idle but something else awake: still "on" unless
                # literally everything awake is idle.
                others_awake = any(
                    s is not None and s.state == STATE_ON for s in power_states
                )
                if not others_awake:
                    return MediaPlayerState.IDLE
            return MediaPlayerState.ON
        display_state = self._role_state(ROLE_DISPLAY)
        if display_state is not None and display_state.state == "idle":
            return MediaPlayerState.IDLE
        return MediaPlayerState.OFF

    @property
    def volume_level(self) -> float | None:
        state = self._state(self._audio_entity)
        value = state.attributes.get("volume_level") if state else None
        return float(value) if value is not None else None

    @property
    def is_volume_muted(self) -> bool | None:
        state = self._state(self._audio_entity)
        value = state.attributes.get("is_volume_muted") if state else None
        return bool(value) if value is not None else None

    @property
    def sound_mode(self) -> str | None:
        state = self._state(self._audio_entity)
        value = state.attributes.get("sound_mode") if state else None
        return str(value) if value is not None else None

    @property
    def sound_mode_list(self) -> list[str] | None:
        state = self._state(self._audio_entity)
        value = state.attributes.get("sound_mode_list") if state else None
        return [str(v) for v in value] if value else None

    @property
    def media_title(self) -> str | None:
        return self._metadata()[0].get("media_title")

    @property
    def media_artist(self) -> str | None:
        return self._metadata()[0].get("media_artist")

    @property
    def media_album_name(self) -> str | None:
        return self._metadata()[0].get("media_album_name")

    @property
    def media_album_artist(self) -> str | None:
        return self._metadata()[0].get("media_album_artist")

    @property
    def media_content_type(self) -> str | None:
        return self._metadata()[0].get("media_content_type")

    @property
    def media_content_id(self) -> str | None:
        return self._metadata()[0].get("media_content_id")

    @property
    def media_image_url(self) -> str | None:
        return self._metadata()[0].get("media_image_url")

    @property
    def media_series_title(self) -> str | None:
        return self._metadata()[0].get("media_series_title")

    @property
    def media_season(self) -> int | None:
        return self._metadata()[0].get("media_season")

    @property
    def media_episode(self) -> int | None:
        return self._metadata()[0].get("media_episode")

    @property
    def media_channel(self) -> str | None:
        return self._metadata()[0].get("media_channel")

    @property
    def media_playlist(self) -> str | None:
        return self._metadata()[0].get("media_playlist")

    @property
    def media_track(self) -> int | None:
        return self._metadata()[0].get("media_track")

    @property
    def media_duration(self) -> int | None:
        return self._metadata()[0].get("media_duration")

    @property
    def media_position(self) -> int | None:
        return self._metadata()[0].get("media_position")

    @property
    def media_position_updated_at(self) -> Any:
        return self._metadata()[0].get("media_position_updated_at")

    @property
    def app_id(self) -> str | None:
        return self._metadata()[0].get("app_id")

    @property
    def app_name(self) -> str | None:
        return self._metadata()[0].get("app_name")

    @property
    def shuffle(self) -> bool | None:
        return self._metadata()[0].get("shuffle")

    @property
    def repeat(self) -> RepeatMode | None:
        value = self._metadata()[0].get("repeat")
        try:
            return RepeatMode(value) if value is not None else None
        except ValueError:
            return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Role wiring, for automations and debugging."""
        return {
            "display_entity": self._config.display_entity,
            "audio_entity": self._config.audio_entity,
            "playback_entity": self._config.playback_entity,
            "active_provider": self._active_provider(),
            "pending_source": self._pending_source,
        }

    @property
    def supported_features(self) -> MediaPlayerEntityFeature:
        """Only advertise what can actually be routed."""
        features = MediaPlayerEntityFeature(0)
        display = self._features(self._config.display_entity)
        audio = self._features(self._audio_entity)
        playback = self._features(self._config.playback_entity)

        power_entities = [
            self._config.role_entities.get(role) for role in self._config.power_on_roles
        ]
        if any(
            MediaPlayerEntityFeature.TURN_ON in self._features(e)
            for e in power_entities
            if e
        ):
            features |= MediaPlayerEntityFeature.TURN_ON
        if any(
            MediaPlayerEntityFeature.TURN_OFF in self._features(e)
            for e in self._config.role_entities.values()
            if e
        ):
            features |= MediaPlayerEntityFeature.TURN_OFF

        for feature in (
            MediaPlayerEntityFeature.VOLUME_SET,
            MediaPlayerEntityFeature.VOLUME_STEP,
            MediaPlayerEntityFeature.VOLUME_MUTE,
            MediaPlayerEntityFeature.SELECT_SOUND_MODE,
        ):
            if feature in audio:
                features |= feature

        if self.source_list and (
            MediaPlayerEntityFeature.SELECT_SOURCE in display or self._config.expansions
        ):
            features |= MediaPlayerEntityFeature.SELECT_SOURCE

        transport_union = display | playback | audio
        for feature in (
            MediaPlayerEntityFeature.PLAY,
            MediaPlayerEntityFeature.PAUSE,
            MediaPlayerEntityFeature.STOP,
            MediaPlayerEntityFeature.NEXT_TRACK,
            MediaPlayerEntityFeature.PREVIOUS_TRACK,
            MediaPlayerEntityFeature.SEEK,
            MediaPlayerEntityFeature.REPEAT_SET,
            MediaPlayerEntityFeature.SHUFFLE_SET,
            MediaPlayerEntityFeature.PLAY_MEDIA,
        ):
            if feature in transport_union:
                features |= feature

        browse_entity = self._config.browse_entity
        if browse_entity and MediaPlayerEntityFeature.BROWSE_MEDIA in self._features(
            browse_entity
        ):
            features |= MediaPlayerEntityFeature.BROWSE_MEDIA
        return features

    # -- service call plumbing --------------------------------------------

    async def _async_call(
        self,
        domain: str,
        service: str,
        entity_id: str,
        data: dict[str, Any] | None = None,
    ) -> None:
        await self.hass.services.async_call(
            domain,
            service,
            {"entity_id": entity_id, **(data or {})},
            blocking=True,
            context=self._context,
        )

    async def _async_call_media(
        self, service: str, entity_id: str, data: dict[str, Any] | None = None
    ) -> None:
        await self._async_call("media_player", service, entity_id, data)

    # -- power -------------------------------------------------------------

    async def async_turn_on(self) -> None:
        """Turn on the configured power targets (display + audio default)."""
        for role in self._config.power_on_roles:
            entity_id = self._config.role_entities.get(role)
            if not entity_id:
                continue
            state = self._state(entity_id)
            if state is not None and state.state in {str(x) for x in _AWAKE_STATES}:
                continue
            await self._async_call_media("turn_on", entity_id)

    async def async_turn_off(self) -> None:
        """Turn off all child entities, so nothing keeps playing/casting."""
        for entity_id in dict.fromkeys(
            e for e in self._config.role_entities.values() if e
        ):
            state = self._state(entity_id)
            if state is not None and state.state in (
                STATE_OFF,
                STATE_UNAVAILABLE,
                STATE_UNKNOWN,
            ):
                continue
            await self._async_call_media("turn_off", entity_id)

    # -- volume / sound mode ----------------------------------------------

    async def async_set_volume_level(self, volume: float) -> None:
        await self._async_call_media(
            "volume_set", self._audio_entity, {"volume_level": volume}
        )

    async def async_volume_up(self) -> None:
        await self._async_call_media("volume_up", self._audio_entity)

    async def async_volume_down(self) -> None:
        await self._async_call_media("volume_down", self._audio_entity)

    async def async_mute_volume(self, mute: bool) -> None:
        await self._async_call_media(
            "volume_mute", self._audio_entity, {"is_volume_muted": mute}
        )

    async def async_select_sound_mode(self, sound_mode: str) -> None:
        await self._async_call_media(
            "select_sound_mode", self._audio_entity, {"sound_mode": sound_mode}
        )

    # -- transport ----------------------------------------------------------

    async def _async_transport(
        self,
        service: str,
        feature: MediaPlayerEntityFeature,
        data: dict[str, Any] | None = None,
    ) -> None:
        target = self._transport_target(feature)
        if target is not None:
            await self._async_call_media(service, target, data)

    async def async_media_play(self) -> None:
        await self._async_transport("media_play", MediaPlayerEntityFeature.PLAY)

    async def async_media_pause(self) -> None:
        await self._async_transport("media_pause", MediaPlayerEntityFeature.PAUSE)

    async def async_media_stop(self) -> None:
        await self._async_transport("media_stop", MediaPlayerEntityFeature.STOP)

    async def async_media_next_track(self) -> None:
        await self._async_transport(
            "media_next_track", MediaPlayerEntityFeature.NEXT_TRACK
        )

    async def async_media_previous_track(self) -> None:
        await self._async_transport(
            "media_previous_track", MediaPlayerEntityFeature.PREVIOUS_TRACK
        )

    async def async_media_seek(self, position: float) -> None:
        await self._async_transport(
            "media_seek",
            MediaPlayerEntityFeature.SEEK,
            {"seek_position": position},
        )

    async def async_set_repeat(self, repeat: RepeatMode) -> None:
        await self._async_transport(
            "repeat_set", MediaPlayerEntityFeature.REPEAT_SET, {"repeat": repeat}
        )

    async def async_set_shuffle(self, shuffle: bool) -> None:
        await self._async_transport(
            "shuffle_set", MediaPlayerEntityFeature.SHUFFLE_SET, {"shuffle": shuffle}
        )

    async def async_play_media(
        self, media_type: str, media_id: str, **kwargs: Any
    ) -> None:
        target = self._config.browse_entity or self._transport_target(
            MediaPlayerEntityFeature.PLAY_MEDIA
        )
        if target is None:
            return
        data: dict[str, Any] = {
            "media_content_type": media_type,
            "media_content_id": media_id,
        }
        for key in ("enqueue", "announce", "extra"):
            if key in kwargs:
                data[key] = kwargs[key]
        await self._async_call_media("play_media", target, data)

    async def async_browse_media(
        self,
        media_content_type: str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        """Delegate browsing, unmerged, to the designated child."""
        target = self._config.browse_entity
        if target is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="no_browse_entity",
            )
        component = self.hass.data.get("media_player")
        entity = component.get_entity(target) if component else None
        if entity is None or not hasattr(entity, "async_browse_media"):
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="no_browse_entity",
            )
        return await entity.async_browse_media(media_content_type, media_content_id)

    # -- source selection ---------------------------------------------------

    async def _async_wait_for(
        self, predicate: Callable[[], bool], timeout: float
    ) -> bool:
        if predicate():
            return True
        if timeout <= 0:
            return False
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()

        @callback
        def _changed(event: Event) -> None:
            if predicate() and not future.done():
                future.set_result(True)

        remove = async_track_state_change_event(
            self.hass, self._config.tracked_entities, _changed
        )
        try:
            return await asyncio.wait_for(future, timeout)
        except TimeoutError:
            return predicate()
        finally:
            remove()

    async def async_select_source(self, source: str) -> None:
        """Select a flattened source, running the full sequence."""
        options = {option.name: option for option in self._source_options()}
        option = options.get(source)
        if option is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_source",
                translation_placeholders={
                    "source": source,
                    "options": ", ".join(sorted(options)) or "-",
                },
            )
        async with self._selection_lock:
            await self._async_select_source_locked(option)

    async def _async_select_source_locked(self, option: SourceOption) -> None:
        timeout = self._config.selection_timeout
        self._pending_source = option.name
        self.async_write_ha_state()
        errors: list[str] = []
        try:
            # 1. Power on first.
            await self.async_turn_on()
            # 2. Wait for the display to wake up enough for input changes.
            await self._async_wait_for(
                lambda: (
                    (state := self._role_state(ROLE_DISPLAY)) is not None
                    and state.state in {str(x) for x in _AWAKE_STATES}
                ),
                timeout,
            )
            # 3. Apply steps in order, best effort, errors surfaced.
            display_state = self._role_state(ROLE_DISPLAY)
            current_display_source = (
                display_state.attributes.get("source") if display_state else None
            )
            if current_display_source != option.display_source:
                try:
                    await self._async_call_media(
                        "select_source",
                        self._config.display_entity,
                        {"source": option.display_source},
                    )
                except HomeAssistantError as err:
                    errors.append(str(err))
            if option.child_entity and option.child_option:
                child_state = self._state(option.child_entity)
                if child_current_option(child_state) != option.child_option:
                    try:
                        if option.child_entity.startswith("select."):
                            await self._async_call(
                                "select",
                                "select_option",
                                option.child_entity,
                                {"option": option.child_option},
                            )
                        else:
                            await self._async_call_media(
                                "select_source",
                                option.child_entity,
                                {"source": option.child_option},
                            )
                    except HomeAssistantError as err:
                        errors.append(str(err))
            # 4. Wait for detection to catch up (or time out quietly).
            detected = await self._async_wait_for(
                lambda: self.source == option.name, timeout
            )
            self._entry.runtime_data.last_selection = {
                "source": option.name,
                "detected": detected,
                "errors": errors,
            }
            if errors:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="selection_failed",
                    translation_placeholders={
                        "source": option.name,
                        "errors": "; ".join(errors),
                    },
                )
        finally:
            self._pending_source = None
            self.async_write_ha_state()
