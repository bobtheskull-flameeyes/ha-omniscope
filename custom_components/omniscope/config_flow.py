"""Config flow for Omniscope."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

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
    CONF_NAME,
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
    DEVICE_CLASSES,
    DEVICE_LINKS,
    DOMAIN,
    ROLES,
    STATE_RULES,
    SUBENTRY_EXPANSION,
)
from .model import child_options

_MEDIA_PLAYER_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(domain="media_player")
)
_CHILD_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(domain=["media_player", "select"])
)


def _parse_renames(text: str | dict[str, str] | None) -> dict[str, str]:
    """Parse 'Old name=New name' lines into a dict."""
    if isinstance(text, dict):
        return {str(k): str(v) for k, v in text.items() if k and v}
    renames: dict[str, str] = {}
    for line in (text or "").splitlines():
        if "=" in line:
            old, new = line.split("=", 1)
            if old.strip() and new.strip():
                renames[old.strip()] = new.strip()
    return renames


def _format_renames(renames: dict[str, str] | str | None) -> str:
    return "\n".join(f"{old}={new}" for old, new in _parse_renames(renames).items())


def _options_suggested_values(options: dict[str, Any]) -> dict[str, Any]:
    """Stored options -> form suggested values.

    Stored types differ from form types for the text fields (renames are
    a dict, sentinels/metadata order are lists); passing the stored
    values straight to add_suggested_values_to_schema put objects in
    text fields, which the frontend rendered as [object Object] and
    validation rejected with "expected str". Convert every field to
    its form type here, and drop None values so optional entity/device
    selectors render empty instead of suggesting null.
    """
    suggested: dict[str, Any] = {}
    for key, value in options.items():
        if value is None:
            continue
        if key == CONF_SOURCE_RENAMES:
            suggested[key] = _format_renames(value)
        elif key in (CONF_SENTINELS, CONF_METADATA_ORDER):
            suggested[key] = _format_csv(value)
        else:
            # hidden_sources / power_on_roles: list (multiple select);
            # state_rule / device_link / browse_entity / device_id: str;
            # selection_timeout: number. Stored type == form type.
            suggested[key] = value
    return suggested


def _without_none(values: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in values.items() if v is not None}


def _parse_csv(text: str | list[str] | None) -> list[str]:
    if isinstance(text, list):
        return [str(part).strip() for part in text if str(part).strip()]
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def _format_csv(values: list[str] | str | None) -> str:
    return ", ".join(_parse_csv(values))


class OmniscopeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Omniscope."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return OmniscopeOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return supported subentry types."""
        return {SUBENTRY_EXPANSION: ExpansionSubentryFlow}

    def _role_schema(self, defaults: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(
                    CONF_NAME, default=defaults.get(CONF_NAME, "Home Theatre")
                ): selector.TextSelector(),
                vol.Required(
                    CONF_DISPLAY_ENTITY, default=defaults.get(CONF_DISPLAY_ENTITY)
                ): _MEDIA_PLAYER_SELECTOR,
                vol.Optional(CONF_AUDIO_ENTITY): _MEDIA_PLAYER_SELECTOR,
                vol.Optional(CONF_PLAYBACK_ENTITY): _MEDIA_PLAYER_SELECTOR,
                vol.Required(
                    CONF_DEVICE_CLASS,
                    default=defaults.get(CONF_DEVICE_CLASS, DEFAULT_DEVICE_CLASS),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(DEVICE_CLASSES),
                        translation_key="device_class",
                    )
                ),
            }
        )

    def _validate_roles(
        self, user_input: dict[str, Any], own_entity_id: str | None = None
    ) -> dict[str, str]:
        errors: dict[str, str] = {}
        display = user_input.get(CONF_DISPLAY_ENTITY)
        if not display or self.hass.states.get(display) is None:
            # The entity may exist in the registry but be unavailable;
            # only block when it is entirely unknown to the state machine
            # and the registry.
            from homeassistant.helpers import entity_registry as er

            if not display or er.async_get(self.hass).async_get(display) is None:
                errors[CONF_DISPLAY_ENTITY] = "entity_not_found"
        if own_entity_id and own_entity_id in (
            display,
            user_input.get(CONF_AUDIO_ENTITY),
            user_input.get(CONF_PLAYBACK_ENTITY),
        ):
            errors["base"] = "recursive_entity"
        return errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_roles(user_input)
            if not errors:
                return self.async_create_entry(
                    title=user_input[CONF_NAME],
                    data={
                        CONF_DISPLAY_ENTITY: user_input[CONF_DISPLAY_ENTITY],
                        CONF_AUDIO_ENTITY: user_input.get(CONF_AUDIO_ENTITY),
                        CONF_PLAYBACK_ENTITY: user_input.get(CONF_PLAYBACK_ENTITY),
                        CONF_DEVICE_CLASS: user_input.get(
                            CONF_DEVICE_CLASS, DEFAULT_DEVICE_CLASS
                        ),
                    },
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                self._role_schema(user_input or {}), user_input or {}
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of role assignments."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            own_entity_id = getattr(
                getattr(entry, "runtime_data", None), "entity", None
            )
            own_id = own_entity_id.entity_id if own_entity_id else None
            errors = self._validate_roles(user_input, own_id)
            if not errors:
                return self.async_update_and_abort(
                    entry,
                    title=user_input[CONF_NAME],
                    data_updates={
                        CONF_DISPLAY_ENTITY: user_input[CONF_DISPLAY_ENTITY],
                        CONF_AUDIO_ENTITY: user_input.get(CONF_AUDIO_ENTITY),
                        CONF_PLAYBACK_ENTITY: user_input.get(CONF_PLAYBACK_ENTITY),
                        CONF_DEVICE_CLASS: user_input.get(
                            CONF_DEVICE_CLASS, DEFAULT_DEVICE_CLASS
                        ),
                    },
                )
        defaults = {CONF_NAME: entry.title, **entry.data}
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                self._role_schema(defaults), _without_none(defaults)
            ),
            errors=errors,
        )


class OmniscopeOptionsFlow(OptionsFlow):
    """Handle Omniscope options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        entry = self.config_entry
        options = entry.options
        errors: dict[str, str] = {}
        if user_input is not None:
            metadata_order = _parse_csv(user_input.get(CONF_METADATA_ORDER))
            if not metadata_order or any(role not in ROLES for role in metadata_order):
                errors[CONF_METADATA_ORDER] = "invalid_metadata_order"
            else:
                return self.async_create_entry(
                    title="",
                    data={
                        CONF_HIDDEN_SOURCES: user_input.get(CONF_HIDDEN_SOURCES) or [],
                        CONF_SOURCE_RENAMES: _parse_renames(
                            user_input.get(CONF_SOURCE_RENAMES)
                        ),
                        CONF_SENTINELS: _parse_csv(user_input.get(CONF_SENTINELS)),
                        CONF_METADATA_ORDER: metadata_order,
                        CONF_POWER_ON_ROLES: user_input.get(CONF_POWER_ON_ROLES)
                        or list(DEFAULT_POWER_ON_ROLES),
                        CONF_STATE_RULE: user_input.get(
                            CONF_STATE_RULE, DEFAULT_STATE_RULE
                        ),
                        CONF_SELECTION_TIMEOUT: user_input.get(
                            CONF_SELECTION_TIMEOUT, DEFAULT_SELECTION_TIMEOUT
                        ),
                        CONF_BROWSE_ENTITY: user_input.get(CONF_BROWSE_ENTITY),
                        CONF_DEVICE_LINK: user_input.get(
                            CONF_DEVICE_LINK, DEFAULT_DEVICE_LINK
                        ),
                        CONF_DEVICE_ID: user_input.get(CONF_DEVICE_ID),
                    },
                )

        display_state = self.hass.states.get(entry.data[CONF_DISPLAY_ENTITY])
        display_sources = child_options(display_state)
        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_HIDDEN_SOURCES,
                    default=options.get(CONF_HIDDEN_SOURCES) or [],
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=display_sources, multiple=True, custom_value=True
                    )
                ),
                vol.Optional(
                    CONF_SOURCE_RENAMES,
                    default=_format_renames(options.get(CONF_SOURCE_RENAMES)),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
                vol.Optional(
                    CONF_SENTINELS,
                    default=_format_csv(
                        options.get(CONF_SENTINELS) or DEFAULT_SENTINELS
                    ),
                ): selector.TextSelector(),
                vol.Optional(
                    CONF_METADATA_ORDER,
                    default=_format_csv(
                        options.get(CONF_METADATA_ORDER) or DEFAULT_METADATA_ORDER
                    ),
                ): selector.TextSelector(),
                vol.Optional(
                    CONF_POWER_ON_ROLES,
                    default=options.get(CONF_POWER_ON_ROLES)
                    or list(DEFAULT_POWER_ON_ROLES),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(ROLES),
                        multiple=True,
                        translation_key="role",
                    )
                ),
                vol.Optional(
                    CONF_STATE_RULE,
                    default=options.get(CONF_STATE_RULE, DEFAULT_STATE_RULE),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(STATE_RULES),
                        translation_key="state_rule",
                    )
                ),
                vol.Optional(
                    CONF_SELECTION_TIMEOUT,
                    default=options.get(
                        CONF_SELECTION_TIMEOUT, DEFAULT_SELECTION_TIMEOUT
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0, max=60, step=1, unit_of_measurement="s"
                    )
                ),
                vol.Optional(CONF_BROWSE_ENTITY): _MEDIA_PLAYER_SELECTOR,
                vol.Optional(
                    CONF_DEVICE_LINK,
                    default=options.get(CONF_DEVICE_LINK, DEFAULT_DEVICE_LINK),
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(DEVICE_LINKS),
                        translation_key="device_link",
                    )
                ),
                vol.Optional(CONF_DEVICE_ID): selector.DeviceSelector(),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, _options_suggested_values(dict(options))
            ),
            errors=errors,
        )


class ExpansionSubentryFlow(ConfigSubentryFlow):
    """Add or edit a source expansion."""

    def _schema(self, defaults: dict[str, Any]) -> vol.Schema:
        entry = self._get_entry()
        display_state = self.hass.states.get(entry.data[CONF_DISPLAY_ENTITY])
        display_sources = child_options(display_state)
        child_state = self.hass.states.get(defaults.get(CONF_CHILD_ENTITY) or "")
        child_opts = child_options(child_state)
        return vol.Schema(
            {
                vol.Required(
                    CONF_PARENT_SOURCE, default=defaults.get(CONF_PARENT_SOURCE)
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=display_sources, custom_value=True
                    )
                ),
                vol.Required(
                    CONF_CHILD_ENTITY, default=defaults.get(CONF_CHILD_ENTITY)
                ): _CHILD_SELECTOR,
                vol.Optional(
                    CONF_HIDDEN_OPTIONS,
                    default=defaults.get(CONF_HIDDEN_OPTIONS) or [],
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=child_opts, multiple=True, custom_value=True
                    )
                ),
                vol.Optional(
                    CONF_OPTION_RENAMES,
                    default=_format_renames(defaults.get(CONF_OPTION_RENAMES)),
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            }
        )

    def _data(self, user_input: dict[str, Any]) -> dict[str, Any]:
        return {
            CONF_PARENT_SOURCE: user_input[CONF_PARENT_SOURCE],
            CONF_CHILD_ENTITY: user_input[CONF_CHILD_ENTITY],
            CONF_HIDDEN_OPTIONS: user_input.get(CONF_HIDDEN_OPTIONS) or [],
            CONF_OPTION_RENAMES: _parse_renames(user_input.get(CONF_OPTION_RENAMES)),
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Add a new expansion."""
        if user_input is not None:
            return self.async_create_entry(
                title=f"{user_input[CONF_PARENT_SOURCE]} expansion",
                data=self._data(user_input),
                unique_id=user_input[CONF_PARENT_SOURCE],
            )
        return self.async_show_form(step_id="user", data_schema=self._schema({}))

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Edit an existing expansion."""
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            return self.async_update_and_abort(
                self._get_entry(),
                subentry,
                title=f"{user_input[CONF_PARENT_SOURCE]} expansion",
                data_updates=self._data(user_input),
            )
        return self.async_show_form(
            step_id="reconfigure", data_schema=self._schema(dict(subentry.data))
        )
