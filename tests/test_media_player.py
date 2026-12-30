"""Tests for the Omniscope media player entity."""

from __future__ import annotations

import pytest
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import issue_registry as ir

from .conftest import (
    CAST,
    DOMAIN,
    OMNI,
    SOUNDBAR,
    SWITCH,
    TV,
    ServiceRecorder,
    make_entry,
    set_children,
    setup_omniscope,
)


async def test_source_list_flattening(hass: HomeAssistant) -> None:
    set_children(hass)
    await setup_omniscope(hass, make_entry(hass))
    state = hass.states.get(OMNI)
    assert state is not None
    assert state.attributes["source_list"] == [
        "Game Console",
        "HDMI 1",
        "Retro Console",
        "Portal",
        "Old Console",
        "Media Box",
        "Media Server",
        "Games Console",
        "HDMI 4",
        # PortalBox renamed to Portal, already present via the switch, so
        # the duplicate is collapsed.
    ]


@pytest.mark.parametrize(
    ("tv_source", "switch_option", "soundbar_source", "expected"),
    [
        ("HDMI 1", "Media Box", "HDMI1", "HDMI 1"),
        ("HDMI 2", "Retro Console", "HDMI1", "Retro Console"),
        ("HDMI 2", "Portal", "HDMI2", "Portal"),
        ("HDMI 2", "Old Console", "TV", "Old Console"),
        ("HDMI 2", "Media Box", "Analog", "Media Box"),
        ("HDMI 3 (eARC/ARC)", "Media Box", "HDMI1", "Media Server"),
        ("HDMI 3 (eARC/ARC)", "Retro Console", "HDMI2", "Games Console"),
        ("HDMI 3 (eARC/ARC)", "Media Box", "TV", None),  # hidden child option
        ("PortalBox", "Media Box", "HDMI1", "Portal"),
        ("AV", "Media Box", "HDMI1", None),  # hidden display source
        ("HDMI 4", "Media Box", "HDMI1", "HDMI 4"),
        (None, "Media Box", "HDMI1", "Video App"),  # Cast app fallback
    ],
)
async def test_source_detection_matrix(
    hass: HomeAssistant,
    tv_source: str | None,
    switch_option: str,
    soundbar_source: str,
    expected: str | None,
) -> None:
    set_children(
        hass,
        tv_source=tv_source,
        switch_option=switch_option,
        soundbar_source=soundbar_source,
    )
    await setup_omniscope(hass, make_entry(hass))
    state = hass.states.get(OMNI)
    assert state is not None
    assert state.attributes.get("source") == expected


async def test_metadata_cast_wins_on_sentinel_title(hass: HomeAssistant) -> None:
    set_children(hass, tv_title="App", cast_state="playing")
    await setup_omniscope(hass, make_entry(hass))
    state = hass.states.get(OMNI)
    assert state.state == "playing"
    assert state.attributes["media_title"] == "Cast Movie"
    assert state.attributes["media_artist"] == "Cast Artist"
    assert state.attributes["media_duration"] == 3600
    assert state.attributes["media_position"] == 120
    assert state.attributes["active_provider"] == "playback"


async def test_metadata_display_title_wins(hass: HomeAssistant) -> None:
    set_children(hass, tv_title="Evening News", cast_state="playing")
    await setup_omniscope(hass, make_entry(hass))
    state = hass.states.get(OMNI)
    assert state.attributes["media_title"] == "Evening News"
    assert state.attributes["active_provider"] == "display"


async def test_metadata_audio_when_display_off(hass: HomeAssistant) -> None:
    set_children(
        hass,
        tv_state="off",
        tv_title=None,
        soundbar_state="playing",
    )
    await setup_omniscope(hass, make_entry(hass))
    state = hass.states.get(OMNI)
    assert state.state == "playing"
    assert state.attributes["media_title"] == "Soundbar Track"
    assert state.attributes["active_provider"] == "audio"


async def test_volume_and_sound_mode_from_audio(hass: HomeAssistant) -> None:
    set_children(hass)
    await setup_omniscope(hass, make_entry(hass))
    state = hass.states.get(OMNI)
    assert state.attributes["volume_level"] == 0.22
    assert state.attributes["sound_mode"] == "Music"
    assert state.attributes["sound_mode_list"] == ["Auto Sound", "Cinema", "Music"]


async def test_supported_features_honest(hass: HomeAssistant) -> None:
    set_children(hass)
    await setup_omniscope(hass, make_entry(hass))
    features = MediaPlayerEntityFeature(
        hass.states.get(OMNI).attributes["supported_features"]
    )
    assert MediaPlayerEntityFeature.TURN_ON in features
    assert MediaPlayerEntityFeature.TURN_OFF in features
    assert MediaPlayerEntityFeature.SELECT_SOURCE in features
    assert MediaPlayerEntityFeature.SELECT_SOUND_MODE in features
    assert MediaPlayerEntityFeature.VOLUME_STEP in features
    assert MediaPlayerEntityFeature.SEEK in features  # from Cast
    # Browse only when a browse entity is designated.
    assert MediaPlayerEntityFeature.BROWSE_MEDIA not in features


async def test_supported_features_browse_designated(hass: HomeAssistant) -> None:
    set_children(hass)
    entry = make_entry(
        hass,
        options={
            "hidden_sources": ["AV", "Help"],
            "source_renames": {"PortalBox": "Portal"},
            "selection_timeout": 1,
            "browse_entity": CAST,
        },
    )
    await setup_omniscope(hass, entry)
    features = MediaPlayerEntityFeature(
        hass.states.get(OMNI).attributes["supported_features"]
    )
    assert MediaPlayerEntityFeature.BROWSE_MEDIA in features


async def test_state_derivation_and_unavailable(hass: HomeAssistant) -> None:
    set_children(hass, tv_state="off", soundbar_state="off", cast_state="off")
    entry = make_entry(hass)
    await setup_omniscope(hass, entry)
    assert hass.states.get(OMNI).state == "off"

    # One child unavailable: entity stays available.
    set_children(hass, tv_state="on")
    hass.states.async_set(CAST, "unavailable", {})
    await hass.async_block_till_done()
    assert hass.states.get(OMNI).state == "on"

    # Everything unavailable: entity unavailable.
    hass.states.async_set(TV, "unavailable", {})
    hass.states.async_set(SOUNDBAR, "unavailable", {})
    await hass.async_block_till_done()
    assert hass.states.get(OMNI).state == "unavailable"


async def test_turn_on_and_off_routing(
    hass: HomeAssistant, recorder: ServiceRecorder
) -> None:
    set_children(hass, tv_state="off", soundbar_state="off", cast_state="playing")
    await setup_omniscope(hass, make_entry(hass), recorder)

    await hass.services.async_call(
        "media_player", "turn_on", {"entity_id": OMNI}, blocking=True
    )
    turned_on = [c[1] for c in recorder.calls if c[0] == "turn_on"]
    assert turned_on == [TV, SOUNDBAR]

    recorder.calls.clear()
    await hass.services.async_call(
        "media_player", "turn_off", {"entity_id": OMNI}, blocking=True
    )
    turned_off = [c[1] for c in recorder.calls if c[0] == "turn_off"]
    # All child entities, including Cast.
    assert turned_off == [TV, SOUNDBAR, CAST]


async def test_volume_routing(hass: HomeAssistant, recorder: ServiceRecorder) -> None:
    set_children(hass)
    await setup_omniscope(hass, make_entry(hass), recorder)
    await hass.services.async_call(
        "media_player",
        "volume_set",
        {"entity_id": OMNI, "volume_level": 0.4},
        blocking=True,
    )
    await hass.services.async_call(
        "media_player",
        "select_sound_mode",
        {"entity_id": OMNI, "sound_mode": "Cinema"},
        blocking=True,
    )
    assert ("volume_set", SOUNDBAR) in [(c[0], c[1]) for c in recorder.calls]
    assert ("select_sound_mode", SOUNDBAR) in [(c[0], c[1]) for c in recorder.calls]


async def test_transport_routes_to_cast_when_playing(
    hass: HomeAssistant, recorder: ServiceRecorder
) -> None:
    set_children(hass, tv_title="App", cast_state="playing")
    await setup_omniscope(hass, make_entry(hass), recorder)
    await hass.services.async_call(
        "media_player", "media_pause", {"entity_id": OMNI}, blocking=True
    )
    assert [(c[0], c[1]) for c in recorder.calls] == [("media_pause", CAST)]


async def test_transport_routes_to_display_otherwise(
    hass: HomeAssistant, recorder: ServiceRecorder
) -> None:
    set_children(hass, tv_title="Evening News", cast_state="idle")
    await setup_omniscope(hass, make_entry(hass), recorder)
    await hass.services.async_call(
        "media_player", "media_pause", {"entity_id": OMNI}, blocking=True
    )
    assert [(c[0], c[1]) for c in recorder.calls] == [("media_pause", TV)]


async def test_select_expanded_source_sequence(
    hass: HomeAssistant, recorder: ServiceRecorder
) -> None:
    set_children(
        hass,
        tv_state="off",
        tv_source="HDMI 1",
        soundbar_state="off",
        switch_option="Portal",
    )
    await setup_omniscope(hass, make_entry(hass), recorder)
    await hass.services.async_call(
        "media_player",
        "select_source",
        {"entity_id": OMNI, "source": "Media Box"},
        blocking=True,
    )
    sequence = [(c[0], c[1]) for c in recorder.calls]
    assert sequence == [
        ("turn_on", TV),
        ("turn_on", SOUNDBAR),
        ("select_source", TV),
        ("select_option", SWITCH),
    ]
    assert recorder.calls[2][2]["source"] == "HDMI 2"
    assert recorder.calls[3][2]["option"] == "Media Box"
    state = hass.states.get(OMNI)
    assert state.attributes["source"] == "Media Box"
    assert state.attributes["pending_source"] is None


async def test_select_soundbar_source_sequence(
    hass: HomeAssistant, recorder: ServiceRecorder
) -> None:
    set_children(hass, tv_source="HDMI 1", soundbar_source="HDMI1")
    await setup_omniscope(hass, make_entry(hass), recorder)
    await hass.services.async_call(
        "media_player",
        "select_source",
        {"entity_id": OMNI, "source": "Games Console"},
        blocking=True,
    )
    sequence = [(c[0], c[1], c[2].get("source")) for c in recorder.calls]
    assert sequence == [
        ("select_source", TV, "HDMI 3 (eARC/ARC)"),
        ("select_source", SOUNDBAR, "HDMI2"),
    ]
    assert hass.states.get(OMNI).attributes["source"] == "Games Console"


async def test_select_unknown_source(hass: HomeAssistant) -> None:
    set_children(hass)
    await setup_omniscope(hass, make_entry(hass))
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "media_player",
            "select_source",
            {"entity_id": OMNI, "source": "Nope"},
            blocking=True,
        )


async def test_select_partial_failure_surfaces(
    hass: HomeAssistant, recorder: ServiceRecorder
) -> None:
    set_children(hass, tv_source="HDMI 1", switch_option="Portal")
    recorder.fail_for.add(("select_option", SWITCH))
    entry = make_entry(
        hass,
        options={
            "hidden_sources": ["AV", "Help"],
            "source_renames": {"PortalBox": "Portal"},
            "selection_timeout": 0,
        },
    )
    await setup_omniscope(hass, entry, recorder)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "media_player",
            "select_source",
            {"entity_id": OMNI, "source": "Media Box"},
            blocking=True,
        )
    # Display step still happened; pending cleared; failure recorded.
    assert ("select_source", TV) in [(c[0], c[1]) for c in recorder.calls]
    assert hass.states.get(OMNI).attributes["pending_source"] is None
    assert entry.runtime_data.last_selection["errors"]


async def test_missing_child_repair_issue(hass: HomeAssistant) -> None:
    set_children(hass)
    hass.states.async_remove(CAST)
    entry = make_entry(hass)
    await setup_omniscope(hass, entry)
    registry = ir.async_get(hass)
    issue = registry.async_get_issue(DOMAIN, f"missing_child_{entry.entry_id}")
    assert issue is not None
    # Entity still works without the playback child.
    assert hass.states.get(OMNI).state == "on"

    # Issue clears itself when the entity returns.
    set_children(hass)
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, f"missing_child_{entry.entry_id}") is None


async def test_extra_attributes(hass: HomeAssistant) -> None:
    set_children(hass)
    await setup_omniscope(hass, make_entry(hass))
    attrs = hass.states.get(OMNI).attributes
    assert attrs["display_entity"] == TV
    assert attrs["audio_entity"] == SOUNDBAR
    assert attrs["playback_entity"] == CAST
    assert "active_provider" in attrs
    assert attrs["pending_source"] is None
    assert attrs["friendly_name"] == "Home Theatre"


async def test_source_detection_corroborated_expansion(
    hass: HomeAssistant,
) -> None:
    """Display reports no source; playback title encodes the input.

    Live-hardware shape: TV on its eARC input reports state on, a
    sentinel title and no source attribute; the soundbar reports its
    HDMI1; Cast reports playing with app "TV" and a title containing
    the parent input name. The expanded source must win over the app
    fallback.
    """
    set_children(
        hass,
        tv_source=None,
        tv_title="Smart TV",
        soundbar_source="HDMI1",
        cast_state="playing",
        cast_title="Soundbar HDMI 3 (eARC/ARC)",
        cast_app="TV",
    )
    await setup_omniscope(hass, make_entry(hass))
    assert hass.states.get(OMNI).attributes["source"] == "Media Server"


async def test_source_detection_no_corroboration_no_guess(
    hass: HomeAssistant,
) -> None:
    """Child option matches but nothing corroborates the parent input."""
    set_children(
        hass,
        tv_source=None,
        soundbar_source="HDMI1",
        cast_state="playing",
        cast_title="Cast Movie",
        cast_app="TV",
    )
    await setup_omniscope(hass, make_entry(hass))
    # No expansion guess; the app fallback still applies.
    assert hass.states.get(OMNI).attributes["source"] == "TV"


async def test_source_detection_display_source_wins_over_title(
    hass: HomeAssistant,
) -> None:
    """A present display source that differs blocks the expansion."""
    set_children(
        hass,
        tv_source="HDMI 1",
        soundbar_source="HDMI1",
        cast_state="playing",
        cast_title="Soundbar HDMI 3 (eARC/ARC)",
        cast_app="TV",
    )
    await setup_omniscope(hass, make_entry(hass))
    assert hass.states.get(OMNI).attributes["source"] == "HDMI 1"


async def test_source_detection_ambiguous_corroboration(
    hass: HomeAssistant,
) -> None:
    """Two corroborated expansions: fall through rather than guess."""
    set_children(
        hass,
        tv_source=None,
        soundbar_source="HDMI1",
        switch_option="Media Box",
        cast_state="playing",
        cast_title="HDMI 2 and HDMI 3 (eARC/ARC)",
        cast_app="TV",
    )
    await setup_omniscope(hass, make_entry(hass))
    assert hass.states.get(OMNI).attributes["source"] == "TV"


async def test_metadata_zero_duration_omits_position(
    hass: HomeAssistant,
) -> None:
    """Duration 0 with a huge position is not meaningful progress."""
    set_children(
        hass,
        tv_title="App",
        cast_state="playing",
        cast_duration=0,
        cast_position=60992,
    )
    await setup_omniscope(hass, make_entry(hass))
    attrs = hass.states.get(OMNI).attributes
    assert attrs["media_title"] == "Cast Movie"
    assert "media_duration" not in attrs
    assert "media_position" not in attrs


def _register_tv_device(hass: HomeAssistant) -> None:
    """Give the TV entity a device in an area, like a real install."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant.common import MockConfigEntry

    tv_entry = MockConfigEntry(domain="tv_integration", title="Living Room TV")
    tv_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=tv_entry.entry_id,
        identifiers={("tv_integration", "tv-1")},
        name="Living Room TV",
        suggested_area="Lounge",
    )
    registry = er.async_get(hass)
    tv_entity = registry.async_get_or_create(
        "media_player",
        "tv_integration",
        "tv-1",
        config_entry=tv_entry,
        device_id=device.id,
        suggested_object_id="tv",
    )
    if tv_entity.entity_id != TV:
        registry.async_update_entity(tv_entity.entity_id, new_entity_id=TV)


async def test_naming_default_own_device(hass: HomeAssistant) -> None:
    """Default: friendly name and entity ID come from the title alone."""
    _register_tv_device(hass)
    set_children(hass)
    await setup_omniscope(hass, make_entry(hass))
    state = hass.states.get(OMNI)
    assert state is not None
    assert state.attributes["friendly_name"] == "Home Theatre"


async def test_naming_display_device_link(hass: HomeAssistant) -> None:
    """Display-device attachment: ID from title, HA prefixes the name."""
    _register_tv_device(hass)
    set_children(hass)
    entry = make_entry(
        hass,
        options={
            "hidden_sources": ["AV", "Help"],
            "source_renames": {"PortalBox": "Portal"},
            "selection_timeout": 1,
            "device_link": "display",
        },
    )
    await setup_omniscope(hass, entry)
    state = hass.states.get(OMNI)
    assert state is not None
    # Home Assistant composes "<device> <entity>" for device-attached
    # entities; the suggested entity ID is still title-only.
    assert state.attributes["friendly_name"] == "Living Room TV Home Theatre"
