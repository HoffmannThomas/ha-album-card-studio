"""UI configuration for Album Card Studio."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

DOMAIN = "album_card_studio"

def schema(values):
    return vol.Schema({
        vol.Required("player", default=values.get("player", "media_player.ava")): selector.EntitySelector(selector.EntitySelectorConfig(domain="media_player")),
        vol.Required("country", default=values.get("country", "DE")): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=["DE", "AT", "CH", "GB", "US", "FR", "NL", "IT", "ES", "CA", "AU"],
                translation_key="catalogue_country",
            )
        ),
        vol.Required("language", default=values.get("language", "de")): selector.SelectSelector(
            selector.SelectSelectorConfig(options=["de", "en"], translation_key="command_language")
        ),
        vol.Required("automatic_playback", default=values.get("automatic_playback", True)): bool,
    })

class AlbumCardStudioConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Album Card Studio", data=user_input)
        return self.async_show_form(step_id="user", data_schema=schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return AlbumCardStudioOptionsFlow()

class AlbumCardStudioOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data={**self.config_entry.options, **user_input})
        return self.async_show_form(step_id="init", data_schema=schema({**self.config_entry.data, **self.config_entry.options}))
