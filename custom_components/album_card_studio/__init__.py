"""Album Card Studio."""
from pathlib import Path
import voluptuous as vol
from aiohttp import ClientTimeout
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import config_validation as cv

DOMAIN = "album_card_studio"
CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/search", vol.Required("query"): vol.All(str, vol.Length(min=1, max=200))})
@websocket_api.require_admin
@websocket_api.async_response
async def search(hass, connection, msg):
    try:
        async with async_get_clientsession(hass).get("https://itunes.apple.com/search", params={"term": msg["query"], "country": "DE", "media": "music", "entity": "album", "limit": 30}, timeout=ClientTimeout(total=20)) as response:
            response.raise_for_status()
            data = await response.json(content_type=None)
        connection.send_result(msg["id"], data.get("results", []))
    except Exception:
        connection.send_error(msg["id"], "search_failed", "Apple catalogue unavailable")

async def async_setup(hass, config):
    await hass.http.async_register_static_paths([StaticPathConfig("/album_card_studio_static", str(Path(__file__).parent / "www"), False)])
    websocket_api.async_register_command(hass, search)
    await panel_custom.async_register_panel(hass, frontend_url_path="album-card-studio", webcomponent_name="album-card-studio-panel", sidebar_title="Album Studio", sidebar_icon="mdi:album", module_url="/album_card_studio_static/panel.js?v=0.1.0", require_admin=True)
    return True
