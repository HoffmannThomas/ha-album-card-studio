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
from time import monotonic
from collections import deque
from datetime import datetime, timezone
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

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

@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/runtime", vol.Required("apple_id"): vol.All(int, vol.Range(min=1))})
@websocket_api.require_admin
@websocket_api.async_response
async def runtime(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Configure Album Card Studio first")
        return
    settings = {**entry.data, **entry.options}
    apple_id = msg["apple_id"]
    try:
        async with async_get_clientsession(hass).get("https://itunes.apple.com/lookup", params={"id": apple_id, "country": settings["country"], "entity": "song", "limit": 200}, timeout=ClientTimeout(total=20)) as response:
            response.raise_for_status()
            data = await response.json(content_type=None)
        results = data.get("results", [])
        album = next((r for r in results if r.get("wrapperType") == "collection" and r.get("collectionId") == apple_id), {})
        tracks = {r["trackId"]: r.get("trackTimeMillis") for r in results if r.get("wrapperType") == "track" and r.get("collectionId") == apple_id and r.get("trackId")}
        expected = album.get("trackCount")
        complete = isinstance(expected, int) and expected > 0 and len(tracks) == expected and all(isinstance(t, int) and t > 0 for t in tracks.values())
        connection.send_result(msg["id"], {"runtime_ms": sum(tracks.values()) if complete else None})
    except Exception:
        connection.send_error(msg["id"], "runtime_failed", "Album duration unavailable")


def record(hass, kind, message, **details):
    hass.data[DOMAIN]["activity"].appendleft({"time": datetime.now(timezone.utc).isoformat(), "kind": kind, "message": message, **details})


@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/activity"})
@websocket_api.require_admin
@callback
def activity(hass, connection, msg):
    connection.send_result(msg["id"], list(hass.data[DOMAIN]["activity"]))


@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/diagnostics"})
@websocket_api.require_admin
@callback
def diagnostics(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    settings = {**entry.data, **entry.options} if entry else {}
    player = settings.get("player")
    state = hass.states.get(player) if player else None
    writers = sorted(s for s in hass.services.async_services().get("esphome", {}) if s.endswith("_write_tag_id"))
    devices = dr.async_get(hass)
    readers = []
    for config_entry in hass.config_entries.async_entries("esphome"):
        node = config_entry.title.lower().replace("-", "_")
        if node + "_write_tag_id" in writers:
            for device in dr.async_entries_for_config_entry(devices, config_entry.entry_id):
                readers.append(device.name_by_user or device.name or config_entry.title)
    candidates = []
    # Inspect loaded automation configuration where exposed by the automation entity.
    component = hass.data.get("automation")
    for entity in getattr(component, "entities", []):
        config = getattr(entity, "raw_config", None)
        if not isinstance(config, dict):
            continue
        triggers = config.get("triggers", config.get("trigger", []))
        if isinstance(triggers, dict):
            triggers = [triggers]
        if not isinstance(triggers, list):
            continue
        if any(isinstance(t, dict) and (t.get("trigger", t.get("platform")) == "tag" or t.get("event_type") == "tag_scanned") for t in triggers):
            s = hass.states.get(entity.entity_id)
            candidates.append({"entity_id": entity.entity_id, "name": entity.name, "state": s.state if s else "unknown"})
    connection.send_result(msg["id"], {"automatic_playback": settings.get("automatic_playback", True) if entry else False, "player": player, "player_state": state.state if state else "missing", "language": settings.get("language"), "play_service": hass.services.has_service("media_player", "play_media"), "writers": writers, "readers": readers, "automations": candidates, "automation_inspection": "best effort; indirect triggers and inaccessible configuration may be missed"})


@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/programming_pause", vol.Required("token"): vol.All(str, vol.Length(min=1, max=100)), vol.Required("active"): bool})
@websocket_api.require_admin
@callback
def programming_pause(hass, connection, msg):
    pauses = hass.data[DOMAIN].setdefault("programming_pauses", {})
    now = monotonic()
    for token, deadline in list(pauses.items()):
        if deadline <= now:
            pauses.pop(token, None)
    if msg["active"]:
        pauses[msg["token"]] = now + 120
    else:
        pauses.pop(msg["token"], None)
    connection.send_result(msg["id"], True)


async def async_setup(hass, config):
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN].setdefault("activity", deque(maxlen=200))
    await hass.http.async_register_static_paths([StaticPathConfig("/album_card_studio_static", str(Path(__file__).parent / "www"), False)])
    websocket_api.async_register_command(hass, search)
    websocket_api.async_register_command(hass, runtime)
    websocket_api.async_register_command(hass, activity)
    websocket_api.async_register_command(hass, diagnostics)
    websocket_api.async_register_command(hass, programming_pause)
    return True

async def async_setup_entry(hass, entry):
    state = hass.data[DOMAIN]
    state["entry"] = entry
    await panel_custom.async_register_panel(hass, frontend_url_path="album-card-studio", webcomponent_name="album-card-studio-panel", sidebar_title="Album Studio", sidebar_icon="mdi:contactless-payment-circle-outline", module_url="/album_card_studio_static/panel.js?v=0.5.7", require_admin=True)

    async def scanned(event):
        settings = {**entry.data, **entry.options}
        record(hass, "scan", "Tag scanned", tag_id=event.data.get("tag_id"), name=event.data.get("name"), device_id=event.data.get("device_id"))
        if any(deadline > monotonic() for deadline in state.get("programming_pauses", {}).values()):
            record(hass, "scan", "Playback suppressed during programming", tag_id=event.data.get("tag_id"), name=event.data.get("name"))
            return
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
            record(hass, "playback", "Playback command accepted", name=name, player=settings["player"])
        except Exception as exc:
            record(hass, "error", "Playback command failed", name=name, player=settings.get("player"), error=type(exc).__name__)
            _LOGGER.exception("Album playback failed")

    entry.async_on_unload(hass.bus.async_listen("tag_scanned", scanned))
    return True

async def async_unload_entry(hass, entry):
    frontend.async_remove_panel(hass, "album-card-studio")
    hass.data[DOMAIN].pop("entry", None)
    return True
