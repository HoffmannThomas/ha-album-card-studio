"""Album Card Studio."""
from pathlib import Path
import json
import re
import voluptuous as vol
from aiohttp import ClientTimeout
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.components import frontend
from homeassistant.components import tag as ha_tag
from homeassistant.core import callback
import logging
from time import monotonic
from collections import deque
from datetime import datetime, timezone
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)

DOMAIN = "album_card_studio"
TAG_METADATA_PREFIX = "AlbumCardStudio:"
APPLE_MUSIC_ALBUM_LINK = re.compile(
    r"https://music\.apple\.com/[a-z]{2}/album/(?:[^/?#\s]+/)?"
    r"(?P<id>[1-9][0-9]{0,17})/?(?:[?#][^\s]*)?\Z",
    re.IGNORECASE | re.ASCII,
)
JSON_LD_SCRIPT = re.compile(
    r"""<script\b[^>]*\s+type=["']application/ld\+json["'][^>]*>(.*?)</script\s*>""",
    re.IGNORECASE | re.DOTALL,
)
TRACK_DURATION = re.compile(r"PT(?:(\d{1,3})H)?(?:(\d{1,3})M)?(?:(\d{1,3})S)?", re.ASCII)


def album_playback_override(hass, tag_id, de):
    collection = hass.data.get(getattr(ha_tag, "TAG_DATA", "tag"))
    tags = getattr(collection, "data", {})
    description = tags.get(tag_id, {}).get("description")
    if not isinstance(description, str) or not description.startswith(TAG_METADATA_PREFIX):
        return None
    try:
        metadata = json.loads(description[len(TAG_METADATA_PREFIX):])
    except ValueError:
        return None
    if not isinstance(metadata, dict):
        return None
    command = metadata.get("playbackCommand")
    if isinstance(command, str) and command.strip():
        return command.strip()
    title = metadata.get("playbackAlbum")
    artist = metadata.get("playbackArtist")
    if not isinstance(title, str) or not title.strip() or not isinstance(artist, str):
        return None
    credit = f" {'von' if de else 'by'} {artist.strip()}" if artist.strip() else ""
    if de:
        return f"Spiele das Album {title.strip()}{credit} auf Apple Music"
    return f"Play the album {title.strip()}{credit} on Apple Music"


def apple_music_page_runtime(html, album_id, track_count):
    """Sum the published track durations for the requested album."""
    for script in JSON_LD_SCRIPT.finditer(html):
        try:
            album = json.loads(script[1])
        except ValueError:
            continue
        if not isinstance(album, dict) or album.get("@type") != "MusicAlbum":
            continue
        url = album.get("url")
        link = APPLE_MUSIC_ALBUM_LINK.fullmatch(url) if isinstance(url, str) else None
        if not link or int(link["id"]) != album_id:
            continue
        tracks = album.get("tracks")
        if not isinstance(tracks, list) or len(tracks) != track_count:
            continue
        duration_ms = 0
        track_urls = set()
        for track in tracks:
            if not isinstance(track, dict) or track.get("@type") != "MusicRecording":
                break
            track_url = track.get("url")
            duration = track.get("duration")
            match = TRACK_DURATION.fullmatch(duration) if isinstance(duration, str) else None
            if not isinstance(track_url, str) or not track_url or track_url in track_urls or not match:
                break
            hours, minutes, seconds = (int(value or 0) for value in match.groups())
            total_seconds = hours * 3600 + minutes * 60 + seconds
            if not total_seconds:
                break
            duration_ms += total_seconds * 1000
            track_urls.add(track_url)
        else:
            return duration_ms
    return None


@websocket_api.websocket_command({
    vol.Required("type"): "album_card_studio/search",
    vol.Required("query"): vol.All(str, vol.Any(
        vol.Length(min=1, max=200),
        vol.All(vol.Length(max=2048), vol.Match(APPLE_MUSIC_ALBUM_LINK)),
    )),
    vol.Optional("kind", default="album"): vol.In(["album", "podcast", "episode"]),
})
@websocket_api.require_admin
@websocket_api.async_response
async def search(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Configure Album Card Studio first")
        return
    settings = {**entry.data, **entry.options}
    kind = msg["kind"]
    query = msg["query"].strip()
    album_link = APPLE_MUSIC_ALBUM_LINK.fullmatch(query) if kind == "album" else None
    params = {"country": settings["country"]}
    if album_link:
        endpoint = "lookup"
        album_id = int(album_link["id"])
        params["id"] = album_id
    else:
        endpoint = "search"
        params.update(
            term=query,
            media="music" if kind == "album" else "podcast",
            entity={"album": "album", "podcast": "podcast", "episode": "podcastEpisode"}[kind],
            limit=200,
        )
    try:
        async with async_get_clientsession(hass).get(
            f"https://itunes.apple.com/{endpoint}",
            params=params,
            timeout=ClientTimeout(total=20),
        ) as response:
            response.raise_for_status()
            data = await response.json(content_type=None)
        results = data.get("results", [])
        if album_link:
            results = [
                item for item in results
                if item.get("wrapperType") == "collection"
                and item.get("collectionId") == album_id
                and item.get("collectionType") == "Album"
            ]
            if not results:
                connection.send_error(msg["id"], "album_not_found", "Album unavailable in the configured catalogue")
                return
        connection.send_result(msg["id"], results)
    except Exception:
        connection.send_error(msg["id"], "search_failed", "Apple catalogue unavailable")

@websocket_api.websocket_command({
    vol.Required("type"): "album_card_studio/artist_albums",
    vol.Required("artist_id"): vol.All(int, vol.Range(min=1)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def artist_albums(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Configure Album Card Studio first")
        return
    settings = {**entry.data, **entry.options}
    try:
        async with async_get_clientsession(hass).get(
            "https://itunes.apple.com/lookup",
            params={
                "id": msg["artist_id"],
                "country": settings["country"],
                "entity": "album",
                "limit": 200,
            },
            timeout=ClientTimeout(total=20),
        ) as response:
            response.raise_for_status()
            data = await response.json(content_type=None)
        albums = [
            item for item in data.get("results", [])
            if item.get("wrapperType") == "collection" and item.get("collectionType") == "Album"
        ]
        connection.send_result(msg["id"], albums)
    except Exception:
        connection.send_error(msg["id"], "search_failed", "Apple catalogue unavailable")


@websocket_api.websocket_command({
    vol.Required("type"): "album_card_studio/podcast_episodes",
    vol.Required("show_id"): vol.All(int, vol.Range(min=1)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def podcast_episodes(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Configure Album Card Studio first")
        return
    settings = {**entry.data, **entry.options}
    show_id = msg["show_id"]
    try:
        async with async_get_clientsession(hass).get(
            "https://itunes.apple.com/lookup",
            params={
                "id": show_id,
                "country": settings["country"],
                "media": "podcast",
                "entity": "podcastEpisode",
                "limit": 200,
            },
            timeout=ClientTimeout(total=20),
        ) as response:
            response.raise_for_status()
            data = await response.json(content_type=None)
        episodes = [
            item for item in data.get("results", [])
            if item.get("kind") == "podcast-episode" and item.get("collectionId") == show_id
        ]
        connection.send_result(msg["id"], episodes)
    except Exception:
        connection.send_error(msg["id"], "episodes_failed", "Apple Podcasts episodes unavailable")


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
        duration = sum(tracks.values()) if complete else None
        if duration is None and type(expected) is int and expected > 0:
            try:
                async with async_get_clientsession(hass).get(
                    f"https://music.apple.com/{settings['country'].lower()}/album/{apple_id}",
                    timeout=ClientTimeout(total=10),
                ) as response:
                    response.raise_for_status()
                    duration = apple_music_page_runtime(await response.text(), apple_id, expected)
            except Exception:
                _LOGGER.debug("Apple Music page duration unavailable for album %s", apple_id, exc_info=True)
        connection.send_result(msg["id"], {"runtime_ms": duration})
    except Exception:
        connection.send_error(msg["id"], "runtime_failed", "Album duration unavailable")


def record(hass, kind, message, **details):
    hass.data[DOMAIN]["activity"].appendleft({"time": datetime.now(timezone.utc).isoformat(), "kind": kind, "message": message, **details})


@websocket_api.websocket_command({vol.Required("type"): "album_card_studio/activity"})
@websocket_api.require_admin
@callback
def activity(hass, connection, msg):
    connection.send_result(msg["id"], list(hass.data[DOMAIN]["activity"]))


def automation_triggers(value):
    """Yield individual triggers, including merged trigger lists."""
    if isinstance(value, list):
        for item in value:
            yield from automation_triggers(item)
    elif isinstance(value, dict):
        if "triggers" in value:
            yield from automation_triggers(value["triggers"])
        else:
            yield value


def tag_automation_references(hass):
    """Find tag references in the automation configuration exposed by Home Assistant."""
    candidates = []
    component = hass.data.get("automation")
    for entity in getattr(component, "entities", []):
        config = getattr(entity, "raw_config", None)
        if not isinstance(config, dict):
            continue
        tag_ids, enabled_tag_ids = set(), set()
        any_tag = any_tag_enabled = detected = False
        for trigger in automation_triggers(config.get("triggers", config.get("trigger", []))):
            platform = trigger.get("trigger", trigger.get("platform"))
            event_type = trigger.get("event_type")
            enabled = trigger.get("enabled") is not False
            ids = []
            if platform == "tag":
                detected = True
                tags = trigger.get("tag_id")
                ids = tags if isinstance(tags, list) else [tags]
            elif event_type == "tag_scanned" or (
                isinstance(event_type, list) and "tag_scanned" in event_type
            ):
                detected = True
                event_data = trigger.get("event_data", {})
                if isinstance(event_data, dict):
                    if "tag_id" in event_data:
                        ids = [event_data["tag_id"]]
                    else:
                        any_tag = True
                        any_tag_enabled = any_tag_enabled or enabled
            explicit = {
                tag_id for tag_id in ids
                if isinstance(tag_id, str) and tag_id
                and not any(marker in tag_id for marker in ("{{", "{%", "{#"))
            }
            tag_ids.update(explicit)
            if enabled:
                enabled_tag_ids.update(explicit)
        if detected:
            state = hass.states.get(entity.entity_id)
            candidates.append({
                "entity_id": entity.entity_id,
                "name": entity.name,
                "state": state.state if state else "unknown",
                "tag_ids": sorted(tag_ids),
                "enabled_tag_ids": sorted(enabled_tag_ids),
                "any_tag": any_tag,
                "any_tag_enabled": any_tag_enabled,
            })
    return candidates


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
    connection.send_result(msg["id"], {"automatic_playback": settings.get("automatic_playback", True) if entry else False, "player": player, "player_state": state.state if state else "missing", "language": settings.get("language"), "play_service": hass.services.has_service("media_player", "play_media"), "writers": writers, "readers": readers, "automations": tag_automation_references(hass), "tag_references_available": True, "automation_inspection": "best effort; indirect triggers and inaccessible configuration may be missed"})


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
        previous = ({**entry.data, **entry.options}).get("reader_routes", {})
        known = {d["id"] for d in devices} | set(previous)
        targets = {p["id"] for p in players}
        if any(
            reader not in known
            or (player and player not in targets and previous.get(reader) != player)
            for reader, player in routes.items()
        ):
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
    websocket_api.async_register_command(hass, artist_albums)
    websocket_api.async_register_command(hass, podcast_episodes)
    websocket_api.async_register_command(hass, runtime)
    websocket_api.async_register_command(hass, activity)
    websocket_api.async_register_command(hass, diagnostics)
    websocket_api.async_register_command(hass, programming_pause)
    websocket_api.async_register_command(hass, routing)
    return True

async def async_setup_entry(hass, entry):
    state = hass.data[DOMAIN]
    state["entry"] = entry
    await panel_custom.async_register_panel(hass, frontend_url_path="album-card-studio", webcomponent_name="album-card-studio-panel", sidebar_title="Album Studio", sidebar_icon="mdi:contactless-payment-circle-outline", module_url="/album_card_studio_static/panel.js?v=0.10.0", require_admin=True)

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
            command = album_playback_override(hass, event.data.get("tag_id"), de)
            if command is None:
                command = f"Spiele das Album {title} auf Apple Music" if de else f"Play the album {title} on Apple Music"
        elif prefix == "Playlist":
            command = f"Spiele die Playlist {title} auf Apple Music" if de else f"Play the playlist {title} on Apple Music"
        elif prefix == "Podcast":
            command = f"Spiele den Podcast {title} auf Apple Podcasts" if de else f"Play the podcast {title} on Apple Podcasts"
        elif prefix == "Latest podcast":
            command = (
                f"Spiele die neueste Folge von {title} auf Apple Podcasts"
                if de else f"Play the latest episode of {title} on Apple Podcasts"
            )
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
