# Omniscope

**One media player for the whole home theatre.**

In Discworld, an omniscope can in theory see everything, anywhere; the hard
part is steering it to show the specific thing you want. A TV, a soundbar, a
Cast target and an HDMI switch can collectively show anything — Omniscope
steers them, so you don't have to.

Omniscope is a Home Assistant custom integration that merges the media
player entities of a home theatre into a single `media_player`, configured
entirely in the UI. No YAML, no Jinja templates, no helper sensors.

## Why not the Universal media player?

Core's Universal media player imitates one "active child" at a time. A home
theatre isn't one-or-the-other: display, inputs and apps come from the TV,
volume and sound mode from the soundbar, playback metadata from Cast — all
simultaneously. The usual workaround is a universal player plus template
selects, switches and sensors, which fail silently when a piece goes
missing. Omniscope assigns capabilities by **role** instead, and raises a
repair issue when a child entity disappears.

## Features

- **Roles:** display (power, inputs, apps), audio (volume, mute, sound
  mode), playback (transport, metadata while casting). Only the display is
  required; one entity may fill several roles.
- **Flattened source list:** display inputs with hiding and renaming, plus
  **source expansions** — one display input replaced by the inputs behind
  it, such as an HDMI switch behind HDMI 2 or a soundbar's HDMI inputs
  behind eARC, each option renamable/hideable. Selecting a source runs the
  whole sequence: power on, wait for the display, set inputs in order.
- **Metadata merging:** title/artist/album/artwork resolved through an
  ordered provider chain with sentinel titles (for example, while the TV
  reports "App", Cast metadata wins; while the TV is off, soundbar music
  metadata shows).
- **Transport follows playback:** pause/seek/next go to whichever entity is
  actually playing.
- **Power:** turn on goes to display + audio (configurable); turn off goes
  to all child entities, so nothing keeps casting to a dark screen.
- **Honest features:** `supported_features` only advertises what can
  actually be routed to a child.
- **Graceful degradation:** one child unavailable reduces capabilities and
  raises a repair issue; the merged player only goes unavailable when
  everything does.
- Diagnostics, reconfigure and options flows, translated strings. No
  external dependencies, no polling.

## Installation

### HACS / Marketplace

Add this repository as a custom repository (category: Integration), install
**Omniscope**, and restart Home Assistant.

### Manual

Copy `custom_components/omniscope` into your Home Assistant
`custom_components` directory and restart.

Requires Home Assistant 2026.11 or newer.

## Configuration

Settings → Devices & services → Add integration → **Omniscope**.

1. Name the player and pick the display entity, plus audio and playback
   entities if you have them.
2. On the integration page, add **source expansions** for inputs hiding
   behind other inputs (HDMI switch, soundbar HDMI inputs). Each expansion
   can hide or rename the child options — for example, rename the
   soundbar's `HDMI2` to the console plugged into it.
3. In **Configure** (options), hide display sources you never use, rename
   sources (one per line, `Old name=New name`), and adjust metadata
   sentinels/order, power targets, selection timeout, an optional
   browse/play entity, and device attachment.

By default the merged player gets its own service device named after the
player, so its friendly name and entity ID come from the name you gave it
alone. In options it can instead be attached to the display's device (the
core helper pattern, as Generic Thermostat does) or another selected
device; Home Assistant then prefixes the friendly name with that device's
name.

Some displays report no source at all while showing an HDMI input. When
that happens, Omniscope still detects an expanded source if the child
entity reports one of its options and a title or app name from a role
entity contains the exact parent input name (for example a Cast title
like "Soundbar HDMI 3 (eARC/ARC)"). Without that corroboration it does
not guess.

### Extra attributes

For automations and debugging, the entity exposes `display_entity`,
`audio_entity`, `playback_entity`, `active_provider` (which role supplied
the current metadata/transport) and `pending_source` (set while a source
selection sequence is running).

## Limitations

- Not a generic template player: no arbitrary templates or scripts.
- Media browsing delegates to one designated child, unmerged.
- No multiroom grouping or speaker sync.
- Fixed virtual sources (arbitrary multi-device sequences) are planned for
  a later release; expansions cover the common cases.

## Development

```sh
uv sync
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

Tests run against Home Assistant's own `pytest-homeassistant` package,
pinned to the current HA release.

## Licence and credits

Apache-2.0. Developed with AI assistance (Muse, by Meta), directed and
reviewed by a human; the Discworld reference is Terry Pratchett's, used
with admiration and no affiliation.
