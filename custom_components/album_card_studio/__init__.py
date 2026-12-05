"""Album Card Studio."""
from pathlib import Path
from urllib.parse import urlsplit
import asyncio
import json
import os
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
from time import monotonic, time
from collections import deque
from datetime import datetime, timedelta, timezone
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store

from .catalogue_bridge import SERIES, CatalogueBridge
from .random_cards import (
    CUSTOM_NAME, DURATIONS, TRACK_ID, card_minutes, catalogue_units, story_mix,
    CACHE_LIMIT, CATALOGUE_TTL, IMPORT_INTERVAL, RETRY_INTERVAL,
    artist_pool_due, catalogue_batch, draw_story_card, merge_catalogue_units, random_source,
    story_intro, validated_custom_pool, wait_for_story_intro,
)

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


def studio_tag_metadata(hass, tag_id):
    collection = hass.data.get(getattr(ha_tag, "TAG_DATA", "tag"))
    tags = getattr(collection, "data", {})
    description = tags.get(tag_id, {}).get("description")
    if not isinstance(description, str) or not description.startswith(TAG_METADATA_PREFIX):
        return None
    try:
        metadata = json.loads(description[len(TAG_METADATA_PREFIX):])
    except ValueError:
        return None
    return metadata if isinstance(metadata, dict) else None


def album_playback_override(hass, tag_id, de):
    metadata = studio_tag_metadata(hass, tag_id)
    if not metadata:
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


@websocket_api.websocket_command({
    vol.Required("type"): "album_card_studio/routing",
    vol.Optional("routes"): {str: str},
    vol.Optional("start_volumes"): {str: vol.All(int, vol.Range(min=0, max=100))},
})
@websocket_api.require_admin
@callback
def routing(hass, connection, msg):
    entry = hass.data[DOMAIN].get("entry")
    if entry is None:
        connection.send_error(msg["id"], "not_loaded", "Configure Album Card Studio first")
        return
    devices = routing_devices(hass)
    players = [{"id": s.entity_id, "name": s.name} for s in hass.states.async_all("media_player")]
    settings = {**entry.data, **entry.options}
    if "routes" in msg or "start_volumes" in msg:
        previous = settings.get("reader_routes", {})
        routes = msg.get("routes", previous)
        known = {d["id"] for d in devices} | set(previous)
        targets = {p["id"] for p in players}
        if any(
            reader not in known
            or (player and player not in targets and previous.get(reader) != player)
            for reader, player in routes.items()
        ):
            connection.send_error(msg["id"], "invalid_route", "Unknown reader or media player")
            return
        volumes = msg.get("start_volumes")
        if volumes is None:
            volumes = {
                reader: volume
                for reader, volume in settings.get("reader_start_volumes", {}).items()
                if routes.get(reader) and routes[reader] == previous.get(reader)
            }
        if any(not routes.get(reader) or type(volume) is not int for reader, volume in volumes.items()):
            connection.send_error(msg["id"], "invalid_start_volume", "Start volume requires a playback destination and a whole percent")
            return
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "reader_routes": routes, "reader_start_volumes": volumes}
        )
    settings = {**entry.data, **entry.options}
    connection.send_result(msg["id"], {
        "devices": devices, "players": players, "routes": settings.get("reader_routes", {}),
        "start_volumes": settings.get("reader_start_volumes", {}),
        "configured": "reader_routes" in settings, "default_player": settings.get("player"),
    })


def random_card_destination(hass, player):
    """Resolve the native route and its unique Music Assistant counterpart."""
    registry = er.async_get(hass)
    if (entity := registry.async_get(player)) is not None and entity.platform == "music_assistant":
        return player
    state = hass.states.get(player)
    if state is None:
        return None
    matches = [
        item.entity_id
        for item in hass.states.async_all("media_player")
        if item.name.casefold() == state.name.casefold()
        and (candidate := registry.async_get(item.entity_id)) is not None
        and candidate.platform == "music_assistant"
    ]
    return matches[0] if len(matches) == 1 else None


@websocket_api.websocket_command({
    vol.Required("type"): "album_card_studio/random_card_preview",
    vol.Required("minutes"): vol.In(DURATIONS),
    vol.Required("reader"): str,
})
@websocket_api.require_admin
@callback
def random_card_preview(hass, connection, msg):
    """Check the same selection and routing used by a scan without starting playback."""
    entry = hass.data[DOMAIN].get("entry")
    settings = {**entry.data, **entry.options} if entry else {}
    player = settings.get("reader_routes", {}).get(msg["reader"])
    destination = random_card_destination(hass, player) if player else None
    if not destination:
        connection.send_error(msg["id"], "invalid_route", "No unique Music Assistant counterpart for this reader")
        return
    mix = story_mix(msg["minutes"])
    connection.send_result(msg["id"], {
        "destination": destination,
        "start_volume": settings.get("reader_start_volumes", {}).get(msg["reader"]),
        "duration": mix["duration"], "stories": mix["titles"], "track_count": len(mix["tracks"]),
    })


def configured_music_assistant(hass):
    clients = [
        runtime.mass for entry in hass.config_entries.async_entries("music_assistant")
        if (runtime := getattr(entry, "runtime_data", None)) and getattr(runtime, "mass", None)
    ]
    if len(clients) != 1:
        raise ValueError("A single connected Music Assistant server is required")
    return clients[0]


@websocket_api.websocket_command({
    vol.Required("type"): "album_card_studio/random_artists",
    vol.Required("query"): vol.All(str, vol.Length(min=2, max=120)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def random_artists(hass, connection, msg):
    try:
        mass = configured_music_assistant(hass)
        async with asyncio.timeout(15):
            result = await mass.music.search(msg["query"].strip(), ["artist"], limit=20)
        artists = {}
        for artist in result.artists:
            for mapping in artist.provider_mappings:
                if mapping.provider_domain == "apple_music" and mapping.available and TRACK_ID.fullmatch(mapping.item_id):
                    artists.setdefault(mapping.item_id, {"id": mapping.item_id, "name": artist.name})
    except Exception:
        connection.send_error(msg["id"], "random_catalogue_error", "Music Assistant could not load Apple Music artists")
        return
    connection.send_result(msg["id"], list(artists.values()))


def cached_pool(entry, *, catalogue=False):
    """Normalize on-disk JSON, treating old or incomplete entries as misses."""
    try:
        return validated_custom_pool(entry, catalogue=catalogue)
    except ValueError:
        return []


def cached_card_pools(state, metadata, minutes):
    source = random_source(metadata, minutes)
    if source:
        entry = state["artist_pool_cache"].get(":".join(source), {})
        units = cached_pool(entry, catalogue=True)
        if units:
            yield units
    legacy = cached_pool(metadata)
    if legacy:
        yield legacy


async def apple_catalogue_ids(hass, artist_id, country, token):
    """Discover releases via Apple's official paginated catalogue, if configured."""
    if not TRACK_ID.fullmatch(artist_id) or not re.fullmatch(r"[a-z]{2}", country):
        raise ValueError("Invalid Apple catalogue source")
    path = f"/v1/catalog/{country}/artists/{artist_id}/albums"
    page = f"{path}?limit=100"
    seen_pages, albums = set(), {}
    session = async_get_clientsession(hass)
    while page and len(albums) < CACHE_LIMIT:
        parts = urlsplit(page)
        if parts.scheme or parts.netloc or parts.path != path or page in seen_pages or len(seen_pages) >= 100:
            raise ValueError("Invalid Apple catalogue continuation")
        seen_pages.add(page)
        async with session.get("https://api.music.apple.com" + page,
                               headers={"Authorization": f"Bearer {token}"},
                               allow_redirects=False, timeout=ClientTimeout(total=12)) as response:
            response.raise_for_status()
            payload = await response.json()
        for album in payload["data"]:
            album_id = album.get("id", "")
            if isinstance(album_id, str) and TRACK_ID.fullmatch(album_id):
                published = album.get("attributes", {}).get("releaseDate") or ""
                albums.setdefault(album_id, published if isinstance(published, str) else "")
        page = payload.get("next")
    return sorted(albums, key=albums.get, reverse=True)[:CACHE_LIMIT]


async def discover_artist_catalogue(hass, music, artist_id, token):
    """Use Music Assistant by default, with optional full Apple catalogue paging."""
    artist = await music.get_artist(artist_id, "apple_music")
    if token:
        config_entry = hass.data[DOMAIN]["entry"]
        country = config_entry.options.get("country", config_entry.data.get("country", "DE")).lower()
        ids = await apple_catalogue_ids(hass, artist_id, country, token)
        if not ids:
            raise ValueError("Apple Music returned an empty discography")
        return artist.name, dict.fromkeys(ids, "apple_music")
    albums = await music.get_artist_albums(artist_id, "apple_music")
    mappings = {}
    for album in albums:
        for provider in album.provider_mappings:
            if (provider.provider_domain == "apple_music" and provider.available
                    and TRACK_ID.fullmatch(provider.item_id)):
                mappings.setdefault(provider.item_id, provider.provider_instance)
    if not mappings:
        raise ValueError("Music Assistant returned an empty discography")
    return artist.name, dict(list(mappings.items())[:CACHE_LIMIT])


async def refresh_artist_cache(hass, artist_id, mode, *, seed=None):
    """Index small batches, persist progress and keep playback independent of I/O."""
    state = hass.data[DOMAIN]
    cache = state["artist_pool_cache"]
    key = f"{artist_id}:{mode}"
    token = os.environ.get("ALBUM_CARD_STUDIO_APPLE_MUSIC_DEVELOPER_TOKEN")
    studio = state.get("entry")
    country = studio.options.get("country", studio.data.get("country", "DE")) if studio else "DE"
    use_bridge = not token and country.upper() == "DE" and mode == "chapters" and artist_id in SERIES
    origin = "apple" if token else ("ma+deezer" if use_bridge else "ma")
    async with state["artist_pool_lock"]:
        entry = cache.get(key, {})
        if entry.get("origin") != origin:
            entry = {**entry, "origin": origin, "discovered": None, "attempted": None,
                     "initial_complete": False, "import_pending": True}
        now = time()
        if not artist_pool_due(entry, now):
            return entry
        entry = {**entry, "attempted": now}
        previous = cached_pool(entry, catalogue=True)
        if not previous and seed:
            previous = cached_pool(seed)
            if previous:
                entry.update(artist=seed.get("artist"), randomUnits=previous)
        cache[key] = entry
        try:
            music = configured_music_assistant(hass).music
            mappings = entry.get("albums", {})
            discovered = entry.get("discovered")
            if not mappings or discovered is None or not 0 <= now - discovered < CATALOGUE_TTL:
                try:
                    async with asyncio.timeout(60):
                        name, mappings = await discover_artist_catalogue(hass, music, artist_id, token)
                    # JSON object keys may be sorted by storage; preserve release order separately.
                    entry.update(artist=name, albums=mappings, album_order=list(mappings), discovered=now)
                    entry.pop("retry_discovery", None)
                except Exception:
                    entry["retry_discovery"] = True
                    raise
            if entry.get("retry_discovery"):
                entry.pop("retry_discovery")
            album_ids = entry.get("album_order", list(mappings))
            bridge_pending = False
            if use_bridge:
                matches, bridge_pending = await state["catalogue_bridge"].supplement(entry, artist_id, now)
                # Retain exact native provider mappings when the release is already known.
                provider = next(iter(mappings.values()), "apple_music")
                album_ids = list(dict.fromkeys((*matches, *album_ids)))[:CACHE_LIMIT]
                mappings = {i: mappings.get(i, provider) for i in album_ids}
            indexed = {i: value for i, value in entry.get("indexed", {}).items() if i in mappings}
            failures = {i: value for i, value in entry.get("failures", {}).items() if i in mappings}
            initial = not entry.get("initial_complete") or bridge_pending
            selected = catalogue_batch(album_ids, indexed, failures, now, initial)
            semaphore = asyncio.Semaphore(2)

            async def tracks(album_id):
                try:
                    async with semaphore, asyncio.timeout(7):
                        result = await music.get_album_tracks(album_id, mappings[album_id])
                    return album_id, result if isinstance(result, list) else None
                except Exception:
                    return album_id, None

            groups = []
            for album_id, result in await asyncio.gather(*(tracks(i) for i in selected)):
                if result is None:
                    failures[album_id] = time() + RETRY_INTERVAL
                    continue
                indexed[album_id] = time()
                failures.pop(album_id, None)
                groups.append(result)
            entry.update(indexed=indexed, failures=failures)
            if initial:
                entry["initial_complete"] = all(i in indexed for i in album_ids)
            entry["import_pending"] = bridge_pending or not entry["initial_complete"]
            if groups:
                units = catalogue_units(groups, mode, entry["artist"])
                if units:
                    entry.update(randomUnits=merge_catalogue_units(previous, units), updated=time())
        except Exception:
            entry["retry_discovery"] = True
            _LOGGER.debug("Could not refresh Apple Music random-card catalogue; keeping cached data", exc_info=True)
        finally:
            state["artist_pool_store"].async_delay_save(lambda: cache, 2)
        return entry


async def refresh_registered_artist_cards(hass):
    """Only maintain catalogues that are referenced by registered cards."""
    collection = hass.data.get(getattr(ha_tag, "TAG_DATA", "tag"))
    tags = getattr(collection, "data", {})
    state = hass.data[DOMAIN]
    previews = state.setdefault("artist_pool_previews", {})
    now = time()
    for source, deadline in list(previews.items()):
        if deadline <= now:
            previews.pop(source)
    sources = dict.fromkeys(previews)
    for tag_id, tag in tags.items():
        raw = tag.get("description", "")
        if not isinstance(raw, str) or "random:" not in raw:
            continue
        meta = studio_tag_metadata(hass, tag_id) or {}
        source = random_source(meta)
        if source and (source not in sources or cached_pool(meta)):
            sources[source] = meta
    for (artist_id, mode), metadata in sources.items():
        await refresh_artist_cache(hass, artist_id, mode, seed=metadata)


@websocket_api.websocket_command({
    vol.Required("type"): "album_card_studio/random_artist_pool",
    vol.Required("artist"): vol.Match(r"^[0-9]{1,18}$"),
    vol.Required("mode"): vol.In(("songs", "chapters")),
    vol.Required("minutes"): vol.In(DURATIONS),
})
@websocket_api.require_admin
@websocket_api.async_response
async def random_artist_pool(hass, connection, msg):
    state = hass.data[DOMAIN]
    source = msg["artist"], msg["mode"]
    previews = state.setdefault("artist_pool_previews", {})
    previews[source] = time() + 2 * 60 * 60
    entry = state["artist_pool_cache"].get(":".join(source), {})
    units = cached_pool(entry, catalogue=True)
    if not units:
        entry = await refresh_artist_cache(hass, *source)
        units = cached_pool(entry, catalogue=True)
    if not units:
        connection.send_error(msg["id"], "random_catalogue_error", "Music Assistant could not load the artist catalogue")
        return
    try:
        mix = story_mix(msg["minutes"], pool=units)
    except ValueError:
        connection.send_error(msg["id"], "insufficient_audio", "Not enough suitable tracks or complete chapters for this duration")
        return
    connection.send_result(msg["id"], {
        "artist": entry["artist"], "artist_id": msg["artist"], "duration": mix["duration"],
    })

async def async_setup(hass, config):
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN].setdefault("activity", deque(maxlen=200))
    state = hass.data[DOMAIN]
    store = state["artist_pool_store"] = Store(hass, 1, f"{DOMAIN}.artist_pools")
    disk_cache = await store.async_load()
    state["artist_pool_cache"] = {
        key: value for key, value in (disk_cache.items() if isinstance(disk_cache, dict) else ())
        if isinstance(value, dict)
    }
    state["artist_pool_lock"] = asyncio.Lock()
    state["catalogue_bridge"] = CatalogueBridge(async_get_clientsession(hass))
    await hass.http.async_register_static_paths([StaticPathConfig("/album_card_studio_static", str(Path(__file__).parent / "www"), False)])
    websocket_api.async_register_command(hass, search)
    websocket_api.async_register_command(hass, artist_albums)
    websocket_api.async_register_command(hass, podcast_episodes)
    websocket_api.async_register_command(hass, runtime)
    websocket_api.async_register_command(hass, activity)
    websocket_api.async_register_command(hass, diagnostics)
    websocket_api.async_register_command(hass, programming_pause)
    websocket_api.async_register_command(hass, routing)
    websocket_api.async_register_command(hass, random_card_preview)
    websocket_api.async_register_command(hass, random_artists)
    websocket_api.async_register_command(hass, random_artist_pool)
    return True


async def stop_story_output(hass, player, destination, superseded, *, settle=2.5):
    """Stop the owner of the previous stream before speaking on this Echo."""
    active = ("playing", "paused", "buffering")
    if superseded.is_set():
        return False

    def player_state(entity):
        return getattr(hass.states.get(entity), "state", None)

    # These are two views of the same Echo; only stop the owner. Native
    # Alexa can play ordinary cards even when the MA queue is idle.
    target = next((entity for entity in (destination, player) if player_state(entity) in active), None)
    if target is None:
        return True
    async with asyncio.timeout(5):
        await hass.services.async_call(
            "media_player", "media_stop", {"entity_id": target}, blocking=True,
        )
    deadline = asyncio.get_running_loop().time() + settle
    while not superseded.is_set():
        if player_state(target) in ("idle", "off", "standby"):
            return True
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            break
        await asyncio.sleep(min(remaining, 0.1))
    return False


async def announce_story_mix(hass, player, destination, superseded, lock, speech):
    """Serialize stop and voice dispatch, not the listener's cancellable wait."""
    async with lock:
        if not await stop_story_output(hass, player, destination, superseded) or superseded.is_set():
            return False
        async with asyncio.timeout(6):
            await hass.services.async_call("notify", "alexa_media", {
                "target": [player], "message": speech, "data": {"type": "tts"},
            }, blocking=True)
        return True


async def prefetch_story_tracks(hass, tracks, superseded, slots, *, budget=10):
    """Warm the server-side Apple Music metadata cache without touching playback."""
    try:
        music = configured_music_assistant(hass).music
        # The earliest chapters matter most when the speech is short. Limit
        # both provider concurrency and the work requested by a single scan.
        prefix = tuple(dict.fromkeys(tracks[:18]))

        async def lookup(uri):
            async with slots:
                if not superseded.is_set():
                    try:
                        await music.get_item_by_uri(uri)
                    except Exception:
                        _LOGGER.debug("Could not prefetch story track metadata", exc_info=True)

        async with asyncio.timeout(budget):
            for start in range(0, len(prefix), 3):
                if superseded.is_set():
                    return
                await asyncio.gather(*(lookup(uri) for uri in prefix[start:start + 3]))
    except TimeoutError:
        pass
    except Exception:
        _LOGGER.debug("Story prefetch unavailable; normal playback remains enabled", exc_info=True)


async def wait_for_story_with_prefetch(hass, superseded, speech, tracks, slots):
    """Only the announcement sets the delay; a slow warm-up never extends it."""
    warmup = asyncio.create_task(prefetch_story_tracks(hass, tracks, superseded, slots))
    try:
        return await wait_for_story_intro(superseded, speech)
    finally:
        warmup.cancel()
        await asyncio.gather(warmup, return_exceptions=True)


async def submit_card_playback(hass, lock, superseded, domain, data):
    """A superseded scan must not start audio after another scan stops it."""
    async with lock:
        if superseded.is_set():
            return False
        await hass.services.async_call(domain, "play_media", data, blocking=True)
        return True

async def async_setup_entry(hass, entry):
    state = hass.data[DOMAIN]
    state["entry"] = entry
    await panel_custom.async_register_panel(hass, frontend_url_path="album-card-studio", webcomponent_name="album-card-studio-panel", sidebar_title="Album Studio", sidebar_icon="mdi:contactless-payment-circle-outline", module_url="/album_card_studio_static/panel.js?v=0.11.0", require_admin=True)

    latest_scan_by_player = {}
    output_locks = {}
    story_prefetch_slots = asyncio.Semaphore(3)

    async def refresh_cards(_now):
        if state.get("artist_pool_sweep_running"):
            return
        state["artist_pool_sweep_running"] = True
        try:
            await refresh_registered_artist_cards(hass)
        finally:
            state["artist_pool_sweep_running"] = False

    entry.async_on_unload(async_call_later(hass, 60, refresh_cards))
    entry.async_on_unload(async_track_time_interval(hass, refresh_cards, timedelta(seconds=IMPORT_INTERVAL / 2)))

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
        minutes = card_minutes(name)
        custom = CUSTOM_NAME.fullmatch(name)
        if custom:
            minutes = int(custom[1])
        if minutes:
            destination = random_card_destination(hass, player)
            destination_state = hass.states.get(destination) if destination else None
            if (destination_state is None or destination_state.state in ("unknown", "unavailable")
                or not hass.services.has_service("music_assistant", "play_media")):
                record(hass, "error", "Random card: Music Assistant player unavailable", name=name, player=player, device_id=device_id)
                return
            recent = state.setdefault("last_random_card_stories", {})
            mix_key = (device_id, event.data.get("tag_id") if custom else minutes)
            try:
                previous = recent.get(mix_key, frozenset())
                if custom:
                    metadata = studio_tag_metadata(hass, event.data.get("tag_id")) or {}
                    for pool in cached_card_pools(state, metadata, minutes):
                        try:
                            mix = (draw_story_card(minutes, previous, pool) if title.endswith(" (Geschichten)")
                                   else story_mix(minutes, previous, pool=pool))
                            break
                        except ValueError:
                            continue
                    else:
                        raise ValueError("No compatible cached catalogue for this card")
                else:
                    mix = draw_story_card(minutes, previous)
            except ValueError:
                record(hass, "error", "Random card: not enough verified audio", name=name, player=destination, device_id=device_id)
                return
        elif prefix == "Album":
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
        # A newer playable card takes precedence on this Echo, even during speech.
        if (old_scan := latest_scan_by_player.get(player)) is not None:
            old_scan.set()
        superseded = latest_scan_by_player[player] = asyncio.Event()
        output_lock = output_locks.setdefault(player, asyncio.Lock())
        if minutes:
            # Remember what was drawn before speech so an immediate rescan can avoid it.
            recent[mix_key] = frozenset(mix["titles"])
            if len(recent) > 200:
                recent.pop(next(iter(recent)))
        volume = settings.get("reader_start_volumes", {}).get(device_id) if routes is not None else None
        if volume is not None:
            player_state = hass.states.get(player)
            if player_state is None or player_state.state in ("unknown", "unavailable"):
                record(hass, "error", "Playback skipped: volume target unavailable", name=name, player=player, device_id=device_id)
                return
            try:
                await hass.services.async_call(
                    "media_player", "volume_set", {"entity_id": player, "volume_level": volume / 100},
                    blocking=True,
                )
            except Exception:
                record(hass, "error", "Playback skipped: could not set start volume", name=name, player=player, device_id=device_id)
                _LOGGER.exception("Could not set playback start volume for %s", player)
                return
        if superseded.is_set():
            return
        if minutes:
            is_story = not custom or title.endswith(" (Geschichten)")
            alexa = er.async_get(hass).async_get(player) if is_story else None
            if alexa and alexa.platform == "alexa_media" and hass.services.has_service("notify", "alexa_media"):
                speech = story_intro(mix["titles"], de)
                try:
                    announced = await announce_story_mix(
                        hass, player, destination, superseded, output_lock, speech,
                    )
                except Exception:
                    record(hass, "warning", "Could not stop previous audio or speak; replacing without announcement",
                           name=name, player=player, device_id=device_id)
                else:
                    if announced:
                        if not await wait_for_story_with_prefetch(
                            hass, superseded, speech, mix["tracks"], story_prefetch_slots,
                        ):
                            return
                    elif not superseded.is_set():
                        record(hass, "warning", "Previous audio not idle; replacing without announcement",
                               name=name, player=player, device_id=device_id)
            if superseded.is_set():
                return
            try:
                if not await submit_card_playback(hass, output_lock, superseded, "music_assistant", {
                    "entity_id": destination, "media_id": mix["tracks"], "media_type": "track",
                    "enqueue": "replace", "shuffle": False, "radio_mode": False,
                }):
                    return
                record(hass, "playback", f"Random card: {len(mix['titles'])} complete items, {mix['duration']} s", name=name, player=destination, device_id=device_id)
            except Exception:
                record(hass, "error", "Random card playback failed", name=name, player=destination, device_id=device_id)
                _LOGGER.exception("Music Assistant random card playback failed")
            return
        try:
            if not await submit_card_playback(hass, output_lock, superseded, "media_player", {
                "entity_id": player,
                "media": {"media_content_id": command, "media_content_type": "custom", "metadata": {}},
            }):
                return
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
