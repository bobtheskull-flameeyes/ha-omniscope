"""Pure source-list and metadata logic for Omniscope.

Kept free of Home Assistant imports where practical so the tricky parts
(source flattening, detection, metadata precedence) are easy to reason
about and test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .const import ROLE_AUDIO, ROLE_DISPLAY, ROLE_PLAYBACK


@dataclass(frozen=True)
class Expansion:
    """One display input expanded into a child entity's options."""

    parent_source: str
    child_entity: str
    hidden_options: tuple[str, ...] = ()
    option_renames: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SourceOption:
    """One entry in the flattened source list."""

    name: str
    display_source: str
    child_entity: str | None = None
    child_option: str | None = None

    @property
    def is_expansion(self) -> bool:
        """Return True if this source lives behind a child entity."""
        return self.child_entity is not None


def child_options(state: Any) -> list[str]:
    """Return the selectable options of a select or media_player state."""
    if state is None:
        return []
    attrs = state.attributes
    options = attrs.get("options") or attrs.get("source_list") or []
    return [str(option) for option in options]


def child_current_option(state: Any) -> str | None:
    """Return the currently selected option of a child entity state."""
    if state is None:
        return None
    if state.domain == "select":
        return None if state.state in ("unknown", "unavailable") else state.state
    source = state.attributes.get("source")
    return str(source) if source is not None else None


def build_source_list(
    display_sources: list[str],
    hidden_sources: list[str],
    source_renames: dict[str, str],
    expansions: list[Expansion],
    expansion_options: dict[str, list[str]],
) -> list[SourceOption]:
    """Flatten display sources plus expansions into one ordered list.

    Display order is preserved; an expanded input is replaced in place by
    the child options. Duplicates (after renaming) are collapsed, keeping
    the first occurrence.
    """
    expansion_by_parent = {exp.parent_source: exp for exp in expansions}
    result: list[SourceOption] = []

    def add(option: SourceOption) -> None:
        # Duplicate names are kept: the same label can legitimately be
        # reached via two paths (e.g. "Portal" on an HDMI switch and a
        # renamed TV input), and detection needs both. The exposed
        # source_list de-duplicates names.
        result.append(option)

    for source in display_sources:
        if source in hidden_sources:
            continue
        expansion = expansion_by_parent.get(source)
        if expansion is None:
            add(
                SourceOption(
                    name=source_renames.get(source, source),
                    display_source=source,
                )
            )
            continue
        for child_option in expansion_options.get(expansion.child_entity, []):
            if child_option in expansion.hidden_options:
                continue
            add(
                SourceOption(
                    name=expansion.option_renames.get(child_option, child_option),
                    display_source=source,
                    child_entity=expansion.child_entity,
                    child_option=child_option,
                )
            )
    return result


def detect_source(
    options: list[SourceOption],
    display_source: str | None,
    child_current: dict[str, str | None],
    app_fallback: str | None,
) -> str | None:
    """Work out which flattened source is currently active.

    Expansions are more specific than pass-through sources, so they win.
    """
    if display_source is not None:
        for option in options:
            if not option.is_expansion:
                continue
            if option.display_source != display_source:
                continue
            if child_current.get(option.child_entity or "") == option.child_option:
                return option.name
        for option in options:
            if option.is_expansion:
                continue
            if option.display_source == display_source:
                return option.name
        # Display is on an input we do not expose (hidden or expanded with
        # an unknown child option): report nothing rather than guessing.
        return None
    return app_fallback


# Attributes resolved through the metadata provider chain. Position and
# duration are handled separately so they always come from the provider
# that supplied the title.
METADATA_ATTRIBUTES = (
    "media_title",
    "media_artist",
    "media_album_name",
    "media_album_artist",
    "media_content_type",
    "media_content_id",
    "media_image_url",
    "media_series_title",
    "media_season",
    "media_episode",
    "media_channel",
    "media_playlist",
    "media_track",
    "app_id",
    "app_name",
)

_EMPTY = (None, "", "unknown", "unavailable")


def _usable(value: Any, sentinels: list[str]) -> bool:
    return value not in _EMPTY and value not in sentinels


def provider_order(
    configured_order: list[str],
    display_state: Any,
    sentinels: list[str],
) -> list[str]:
    """Return the effective metadata provider order for the current state.

    The configured order is filtered by role conditions matching the
    reference behaviour: playback leads only while the display shows a
    sentinel (or no) title, and audio only contributes while the display
    is off. Display always contributes.
    """
    display_title = (
        display_state.attributes.get("media_title") if display_state else None
    )
    display_off = display_state is None or display_state.state in (
        "off",
        "unavailable",
        "unknown",
    )
    playback_leads = display_title in _EMPTY or display_title in sentinels

    order: list[str] = []
    for role in configured_order:
        if role == ROLE_PLAYBACK and not playback_leads:
            continue
        if role == ROLE_AUDIO and not display_off:
            continue
        order.append(role)
    # Display is always a provider, even if the user removed it.
    if ROLE_DISPLAY not in order:
        order.append(ROLE_DISPLAY)
    # When the display is off, audio metadata (music through the soundbar)
    # should win over a stale display title.
    if display_off and ROLE_AUDIO in order:
        order.remove(ROLE_AUDIO)
        order.insert(0, ROLE_AUDIO)
    return order


def resolve_metadata(
    states_by_role: dict[str, Any],
    order: list[str],
    sentinels: list[str],
) -> tuple[dict[str, Any], str | None]:
    """Resolve metadata attributes through the provider chain.

    Returns the attribute dict and the role that supplied the title
    (the active provider), or None if no provider had a title.
    """
    resolved: dict[str, Any] = {}
    title_provider: str | None = None
    for attribute in METADATA_ATTRIBUTES:
        for role in order:
            state = states_by_role.get(role)
            if state is None:
                continue
            value = state.attributes.get(attribute)
            if _usable(value, sentinels):
                resolved[attribute] = value
                if attribute == "media_title":
                    title_provider = role
                break
    # Position/duration/shuffle/repeat follow the title provider.
    if title_provider is not None:
        state = states_by_role.get(title_provider)
        if state is not None:
            for attribute in (
                "media_duration",
                "media_position",
                "media_position_updated_at",
                "shuffle",
                "repeat",
            ):
                value = state.attributes.get(attribute)
                if value is not None:
                    resolved[attribute] = value
    return resolved, title_provider
