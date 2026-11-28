"""Album Card Studio."""
from pathlib import Path
import voluptuous as vol
from aiohttp import ClientTimeout
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.components import frontend
from homeassistant.core import callback
import logging

_LOGGER = logging.getLogger(__name__)

DOMAIN = "album_card_studio"


@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/search", vol.Required("query"): vol.All(str, vol.Length(min=1, max=200))})
@websocket_api.require_admin
@websocket_api.async_response
async def search(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Configure Album Card Studio first")
        return
    settings = {**entry.data, **entry.options}
    try:
        async with async_get_clientsession(hass).get("https://itunes.apple.com/search", params={"term": msg["query"], "country": settings["country"], "media": "music", "entity": "album", "limit": 200}, timeout=ClientTimeout(total=20)) as response:
            response.raise_for_status()
            data = await response.json(content_type=None)
        connection.send_result(msg["id"], data.get("results", []))
    except Exception:
        connection.send_error(msg["id"], "search_failed", "Apple catalogue unavailable")

async def async_setup(hass, config):
    hass.data.setdefault(DOMAIN, {})
    await hass.http.async_register_static_paths([StaticPathConfig("/album_card_studio_static", str(Path(__file__).parent / "www"), False)])
    websocket_api.async_register_command(hass, search)
    return True

async def async_setup_entry(hass, entry):
    state = hass.data[DOMAIN]
    state["entry"] = entry
    await panel_custom.async_register_panel(hass, frontend_url_path="album-card-studio", webcomponent_name="album-card-studio-panel", sidebar_title="Album Studio", sidebar_icon="mdi:contactless-payment-circle-outline", module_url="/album_card_studio_static/panel.js?v=0.5.0", require_admin=True)

    async def scanned(event):
        settings = {**entry.data, **entry.options}
        if not settings.get("automatic_playback", True):
            return
        name = event.data.get("name")
        if not isinstance(name, str) or not name.startswith("Album: "):
            return
        album = name[7:].strip()
        if not album:
            return
        command = f"Spiele das Album {album} auf Apple Music" if settings["language"] == "de" else f"Play the album {album} on Apple Music"
        try:
            await hass.services.async_call("media_player", "play_media", {"entity_id": settings["player"], "media": {"media_content_id": command, "media_content_type": "custom", "metadata": {}}}, blocking=True)
        except Exception:
            _LOGGER.exception("Album playback failed")

    entry.async_on_unload(hass.bus.async_listen("tag_scanned", scanned))
    return True

async def async_unload_entry(hass, entry):
    frontend.async_remove_panel(hass, "album-card-studio")
    hass.data[DOMAIN].pop("entry", None)
    return True
