"""Tests for Omniscope config, options and subentry flows."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import (
    CAST,
    DOMAIN,
    OMNI,
    SOUNDBAR,
    SWITCH,
    TV,
    make_entry,
    set_children,
    setup_omniscope,
)


async def test_user_flow(hass: HomeAssistant) -> None:
    set_children(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "name": "Home Theatre",
            "display_entity": TV,
            "audio_entity": SOUNDBAR,
            "playback_entity": CAST,
            "device_class": "tv",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Home Theatre"
    await hass.async_block_till_done()
    assert hass.states.get(OMNI) is not None


async def test_user_flow_unknown_display(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "name": "Home Theatre",
            "display_entity": "media_player.does_not_exist",
            "device_class": "tv",
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"display_entity": "entity_not_found"}


async def test_reconfigure_flow(hass: HomeAssistant) -> None:
    set_children(hass)
    entry = make_entry(hass, subentries=[])
    await setup_omniscope(hass, entry)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "name": "Lounge Theatre",
            "display_entity": TV,
            "audio_entity": SOUNDBAR,
            "device_class": "receiver",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    await hass.async_block_till_done()
    assert entry.title == "Lounge Theatre"
    assert entry.data["playback_entity"] is None


async def test_options_flow(hass: HomeAssistant) -> None:
    set_children(hass)
    entry = make_entry(hass, subentries=[])
    await setup_omniscope(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "hidden_sources": ["AV"],
            "source_renames": "PortalBox=Portal",
            "sentinels": "App, Smart TV",
            "metadata_order": "playback, display, audio",
            "power_on_roles": ["display", "audio"],
            "state_rule": "any",
            "selection_timeout": 5,
            "device_link": "display",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["source_renames"] == {"PortalBox": "Portal"}
    assert entry.options["hidden_sources"] == ["AV"]


async def test_options_flow_invalid_metadata_order(hass: HomeAssistant) -> None:
    set_children(hass)
    entry = make_entry(hass, subentries=[])
    await setup_omniscope(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"metadata_order": "banana"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"metadata_order": "invalid_metadata_order"}


async def test_expansion_subentry_flow(hass: HomeAssistant) -> None:
    set_children(hass)
    entry = make_entry(hass, subentries=[])
    await setup_omniscope(hass, entry)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "expansion"),
        context={"source": config_entries.SOURCE_USER},
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "parent_source": "HDMI 2",
            "child_entity": SWITCH,
            "hidden_options": [],
            "option_renames": "",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert len(entry.subentries) == 1
    # Reloaded entity now exposes the expanded sources.
    assert "Media Box" in hass.states.get(OMNI).attributes["source_list"]


async def test_expansion_subentry_reconfigure_flow(hass: HomeAssistant) -> None:
    """Editing an expansion must succeed, not "Unknown error occurred".

    Regression: the flow used async_update_reload_and_abort while the
    entry has an update listener, which raises ValueError after the
    update has already been applied.
    """
    set_children(hass)
    entry = make_entry(hass)
    await setup_omniscope(hass, entry)
    subentry = next(
        s for s in entry.subentries.values() if s.unique_id == "HDMI 3 (eARC/ARC)"
    )
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "expansion"),
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "subentry_id": subentry.subentry_id,
        },
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "parent_source": "HDMI 3 (eARC/ARC)",
            "child_entity": SOUNDBAR,
            "hidden_options": ["TV", "Analog", "Bluetooth Audio"],
            "option_renames": "HDMI1=Streamer\nHDMI2=Console",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    await hass.async_block_till_done()
    assert subentry.data["option_renames"] == {
        "HDMI1": "Streamer",
        "HDMI2": "Console",
    }
    # The update listener reloaded the entry with the new names.
    source_list = hass.states.get(OMNI).attributes["source_list"]
    assert "Streamer" in source_list
    assert "Console" in source_list


def _suggested_values(result) -> dict:
    """Extract {field: suggested_value} from a flow form result."""
    suggested = {}
    for key in result["data_schema"].schema:
        description = getattr(key, "description", None) or {}
        if "suggested_value" in description:
            suggested[str(key)] = description["suggested_value"]
    return suggested


async def test_options_flow_round_trip(hass: HomeAssistant) -> None:
    """Reopening Configure and submitting unchanged must succeed.

    Regression: stored options (renames dict, sentinels/order lists)
    were passed raw as suggested values for text fields, rendering as
    [object Object] and failing validation with "expected str".
    """
    set_children(hass)
    stored = {
        "hidden_sources": ["AV", "Help"],
        "source_renames": {"PortalBox": "Portal"},
        "sentinels": ["App", "Smart TV"],
        "metadata_order": ["playback", "audio", "display"],
        "power_on_roles": ["display", "audio"],
        "state_rule": "any",
        "selection_timeout": 5,
        "browse_entity": None,
        "device_link": "own",
        "device_id": None,
    }
    entry = make_entry(hass, subentries=[], options=dict(stored))
    await setup_omniscope(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    suggested = _suggested_values(result)
    assert suggested["source_renames"] == "PortalBox=Portal"
    assert suggested["sentinels"] == "App, Smart TV"
    assert suggested["metadata_order"] == "playback, audio, display"
    assert suggested["hidden_sources"] == ["AV", "Help"]
    assert suggested["power_on_roles"] == ["display", "audio"]
    assert "browse_entity" not in suggested
    assert "device_id" not in suggested
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], suggested
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert dict(entry.options) == stored


async def test_reconfigure_flow_round_trip(hass: HomeAssistant) -> None:
    set_children(hass)
    entry = make_entry(hass, subentries=[])
    await setup_omniscope(hass, entry)
    original_data = dict(entry.data)
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    suggested = _suggested_values(result)
    assert suggested["display_entity"] == TV
    assert suggested["audio_entity"] == SOUNDBAR
    assert suggested["playback_entity"] == CAST
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], suggested
    )
    assert result["type"] is FlowResultType.ABORT
    await hass.async_block_till_done()
    assert entry.title == "Home Theatre"
    assert dict(entry.data) == original_data


async def test_expansion_subentry_reconfigure_round_trip(
    hass: HomeAssistant,
) -> None:
    set_children(hass)
    entry = make_entry(hass)
    await setup_omniscope(hass, entry)
    subentry = next(
        s for s in entry.subentries.values() if s.unique_id == "HDMI 3 (eARC/ARC)"
    )
    original_data = dict(subentry.data)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "expansion"),
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "subentry_id": subentry.subentry_id,
        },
    )
    assert result["type"] is FlowResultType.FORM
    # Subentry schema carries formatted defaults, not suggested values;
    # submitting the form-type equivalents must round-trip.
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"],
        {
            "parent_source": original_data["parent_source"],
            "child_entity": original_data["child_entity"],
            "hidden_options": list(original_data["hidden_options"]),
            "option_renames": "HDMI1=Media Server\nHDMI2=Games Console",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    await hass.async_block_till_done()
    assert dict(subentry.data) == original_data
