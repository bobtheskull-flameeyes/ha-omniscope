"""Tests for Omniscope diagnostics."""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from custom_components.omniscope.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import TV, make_entry, set_children, setup_omniscope


async def test_diagnostics(hass: HomeAssistant) -> None:
    set_children(hass)
    entry = make_entry(hass)
    await setup_omniscope(hass, entry)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["title"] == "Home Theatre"
    assert diagnostics["children"][TV]["state"] == "on"
    assert len(diagnostics["subentries"]) == 2
    assert diagnostics["missing_entities"] == []
