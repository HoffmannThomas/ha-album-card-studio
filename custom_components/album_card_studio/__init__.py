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


@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/search", vol.Required("query"): vol.All(str, vol.Length(min=1, max=200)), vol.Optional("kind", default="album"): vol.In(["album", "podcast", "episode"])})
@websocket_api.require_admin
@websocket_api.async_response
async def search(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Configure Album Card Studio first")
        return
    settings = {**entry.data, **entry.options}
    kind = msg["kind"]
    try:
        async with async_get_clientsession(hass).get("https://itunes.apple.com/search", params={"term": msg["query"], "country": settings["country"], "media": "music" if kind == "album" else "podcast", "entity": {"album": "album", "podcast": "podcast", "episode": "podcastEpisode"}[kind], "limit": 200}, timeout=ClientTimeout(total=20)) as response:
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


@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/programming_pause", vol.Required("token"): vol.All(str, vol.Length(min=1, max=100)), vol.Required("active"): bool, vol.Optional("reader"): str, vol.Optional("writer"): str})
@websocket_api.require_admin
@callback
def programming_pause(hass, connection, msg):
    pauses = hass.data[DOMAIN].setdefault("programming_pauses", {})
    now = monotonic()
    for token, (deadline, reader) in list(pauses.items()):
        if deadline <= now:
            pauses.pop(token, None)
    if msg["active"]:
        reader = msg.get("reader")
        if not reader and msg.get("writer"):
            matches = []
            for config_entry in hass.config_entries.async_entries("esphome"):
                if config_entry.title.lower().replace("-", "_") + "_write_tag_id" == msg["writer"]:
                    matches.extend(dr.async_entries_for_config_entry(dr.async_get(hass), config_entry.entry_id))
            if len(matches) == 1:
                reader = matches[0].id
        pauses[msg["token"]] = (now + 120, reader)
    else:
        pauses.pop(msg["token"], None)
    connection.send_result(msg["id"], True)


def routing_devices(hass):
    registry = dr.async_get(hass)
    writers = hass.services.async_services().get("esphome", {})
    readers = {}
    for entry in hass.config_entries.async_entries("esphome"):
        node = entry.title.lower().replace("-", "_")
        if node + "_write_tag_id" not in writers:
            continue
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
            readers[device.id] = {"id": device.id, "name": device.name_by_user or device.name or entry.title}
    return sorted(readers.values(), key=lambda reader: reader["name"].casefold())


@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/routing", vol.Optional("routes"): {str: str}})
@websocket_api.require_admin
@callback
def routing(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Configure Album Card Studio first")
        return
    devices = routing_devices(hass)
    players = [{"id": s.entity_id, "name": s.name} for s in hass.states.async_all("media_player")]
    if "routes" in msg:
        routes = msg["routes"]
        known = {d["id"] for d in devices} | set(({**entry.data, **entry.options}).get("reader_routes", {}))
        targets = {p["id"] for p in players}
        if any(d not in known or (p and p not in targets) for d, p in routes.items()):
            connection.send_error(msg["id"], "invalid_route", "Unknown reader or media player")
            return
        hass.config_entries.async_update_entry(entry, options={**entry.options, "reader_routes": routes})
    settings = {**entry.data, **entry.options}
    connection.send_result(msg["id"], {"devices": devices, "players": players, "routes": settings.get("reader_routes", {}), "configured": "reader_routes" in settings, "default_player": settings.get("player")})


async def async_setup(hass, config):
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN].setdefault("activity", deque(maxlen=200))
    await hass.http.async_register_static_paths([StaticPathConfig("/album_card_studio_static", str(Path(__file__).parent / "www"), False)])
    websocket_api.async_register_command(hass, search)
    websocket_api.async_register_command(hass, runtime)
    websocket_api.async_register_command(hass, activity)
    websocket_api.async_register_command(hass, diagnostics)
    websocket_api.async_register_command(hass, programming_pause)
    websocket_api.async_register_command(hass, routing)
    return True

async def async_setup_entry(hass, entry):
    state = hass.data[DOMAIN]
    state["entry"] = entry
    await panel_custom.async_register_panel(hass, frontend_url_path="album-card-studio", webcomponent_name="album-card-studio-panel", sidebar_title="Album Studio", sidebar_icon="mdi:contactless-payment-circle-outline", module_url="/album_card_studio_static/panel.js?v=0.8.0", require_admin=True)

    async def scanned(event):
        settings = {**entry.data, **entry.options}
        record(hass, "scan", "Tag scanned", tag_id=event.data.get("tag_id"), name=event.data.get("name"), device_id=event.data.get("device_id"))
        device_id = event.data.get("device_id")
        routes = settings.get("reader_routes")
        player = settings.get("player") if routes is None else routes.get(device_id)
        if not player:
            return
        if any(deadline > monotonic() and (reader is None or reader == device_id) for deadline, reader in state.get("programming_pauses", {}).values()):
            record(hass, "scan", "Playback suppressed during programming", tag_id=event.data.get("tag_id"), name=event.data.get("name"))
            return
        if not settings.get("automatic_playback", True):
            return
        name = event.data.get("name")
        if not isinstance(name, str):
            return
        prefix, sep, title = name.partition(": ")
        if not sep or not title.strip():
            return
        de = settings["language"] == "de"
        if prefix == "Album":
            command = f"Spiele das Album {title} auf Apple Music" if de else f"Play the album {title} on Apple Music"
        elif prefix == "Playlist":
            command = f"Spiele die Playlist {title} auf Apple Music" if de else f"Play the playlist {title} on Apple Music"
        elif prefix == "Podcast":
            command = f"Spiele den Podcast {title} auf Apple Podcasts" if de else f"Play the podcast {title} on Apple Podcasts"
        elif prefix == "Episode":
            show, separator, date = title.rpartition(" | ")
            if not separator:
                return
            try:
                dt = datetime.strptime(date, "%Y-%m-%d")
            except ValueError:
                return
            months = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")
            day = f"{dt.day}. {months[dt.month-1]} {dt.year}" if de else dt.strftime("%B %d, %Y")
            command = f"Spiele die Folge vom {day} von {show} auf Apple Podcasts" if de else f"Play the episode of {show} from {day} on Apple Podcasts"
        elif prefix == "Audio command":
            command = title
        else:
            return
        try:
            await hass.services.async_call("media_player", "play_media", {"entity_id": player, "media": {"media_content_id": command, "media_content_type": "custom", "metadata": {}}}, blocking=True)
            record(hass, "playback", "Playback command accepted", name=name, player=player, device_id=device_id)
        except Exception as exc:
            record(hass, "error", "Playback command failed", name=name, player=player, device_id=device_id, error=type(exc).__name__)
            _LOGGER.exception("Album playback failed")

    entry.async_on_unload(hass.bus.async_listen("tag_scanned", scanned))
    return True

async def async_unload_entry(hass, entry):
    frontend.async_remove_panel(hass, "album-card-studio")
    hass.data[DOMAIN].pop("entry", None)
    return True
