"""Use Deezer release metadata to resolve known German series in Apple Music."""

import asyncio
import re
import unicodedata
from time import monotonic

from aiohttp import ClientTimeout

from .random_cards import CACHE_LIMIT, CATALOGUE_TTL, RETRY_INTERVAL, TRACK_ID

# Explicit artist IDs avoid conflating the German adaptations with other casts.
SERIES = {"1398609389": "15167501", "1489717131": "79801582"}
DEEZER = "https://api.deezer.com"
ITUNES = "https://itunes.apple.com"
EPISODE = re.compile(r"(?<!\w)folge\s*(\d{1,5})(?![\d\w])", re.I)
PRODUCT_CODE = re.compile(r"[0-9]{12,14}", re.ASCII)
BATCH_SIZE = 8
MISS_TTL = 30 * CATALOGUE_TTL


def episode_number(title):
    """Match the whole number, not a prefix such as 46 in 461."""
    match = EPISODE.search(title)
    return int(match[1]) if match else None


def title_key(title):
    """Normalize punctuation and edition labels, without fuzzy-title matching."""
    title = re.sub(r"\s*\((?:das )?original.hörspiel[^()]*\)\s*$", "", title, flags=re.I)
    title = unicodedata.normalize("NFKC", title).casefold()
    return tuple(re.findall(r"[^\W_]+", title))


def apple_match(rows, artist_id, title, *, exact_product):
    number = episode_number(title)
    matches = set()
    for row in rows:
        apple_id = str(row.get("collectionId", ""))
        apple_title = row.get("collectionName")
        if (row.get("wrapperType") != "collection" or str(row.get("artistId", "")) != artist_id
                or not TRACK_ID.fullmatch(apple_id) or not isinstance(apple_title, str)
                or episode_number(apple_title) != number):
            continue
        if exact_product or title_key(apple_title) == title_key(title):
            matches.add(apple_id)
    return next(iter(matches)) if len(matches) == 1 else None


class CatalogueBridge:
    """Bound requests and preserve the queue across HA restarts."""

    def __init__(self, session, *, apple_gap=3.5):
        self.session = session
        self.apple_gap = apple_gap
        self._apple_lock = asyncio.Lock()
        self._apple_next = 0.0

    async def _json(self, host, path, **params):
        async with self.session.get(host + path, params=params, allow_redirects=False,
                                    timeout=ClientTimeout(total=7)) as response:
            response.raise_for_status()
            payload = await response.json(content_type=None)
        if not isinstance(payload, dict) or payload.get("error"):
            raise ValueError("Catalogue source did not return valid metadata")
        return payload

    async def _apple(self, path, **params):
        async with self._apple_lock:
            await asyncio.sleep(max(0, self._apple_next - monotonic()))
            self._apple_next = monotonic() + self.apple_gap
            return await self._json(ITUNES, path, country="DE", media="music",
                                    entity="album", **params)

    async def releases(self, deezer_artist):
        """Page by offset on the known API route, never fetch a supplied URL."""
        releases = {}
        index = 0
        while index < CACHE_LIMIT:
            page = await self._json(DEEZER, f"/artist/{deezer_artist}/albums", limit=100, index=index)
            rows = page["data"]
            if not isinstance(rows, list) or not rows:
                break
            before = len(releases)
            for row in rows:
                release_id = str(row.get("id", ""))
                title = row.get("title")
                artist = row.get("artist")
                if (TRACK_ID.fullmatch(release_id) and isinstance(title, str) and 0 < len(title) <= 300
                        and (artist is None or str(artist.get("id", "")) == deezer_artist)):
                    releases.setdefault(release_id, title)
            if not page.get("next") or len(releases) == before:
                break
            index += len(rows)
        if not releases:
            raise ValueError("Deezer returned an empty discography")
        return releases

    async def resolve(self, apple_artist, deezer_id, title):
        detail = await self._json(DEEZER, f"/album/{deezer_id}")
        if (str(detail.get("id", "")) != deezer_id
                or str((detail.get("artist") or {}).get("id", "")) != SERIES[apple_artist]):
            return None
        upc = str(detail.get("upc", ""))
        if PRODUCT_CODE.fullmatch(upc):
            rows = (await self._apple("/lookup", upc=upc))["results"]
            if apple_id := apple_match(rows, apple_artist, title, exact_product=True):
                return apple_id
        rows = (await self._apple("/search", term=title, attribute="albumTerm", limit=25))["results"]
        return apple_match(rows, apple_artist, title, exact_product=False)

    async def supplement(self, entry, apple_artist, now):
        """Return confirmed Apple IDs and whether the initial bridge pass is unfinished."""
        next_refresh = entry.get("deezer_next_discovery", 0)
        releases = entry.get("deezer_releases", {})
        if now >= next_refresh:
            try:
                releases = await self.releases(SERIES[apple_artist])
                entry.update(deezer_releases=releases, deezer_order=list(releases),
                             deezer_next_discovery=now + CATALOGUE_TTL)
            except Exception:
                entry["deezer_next_discovery"] = now + RETRY_INTERVAL
        order = entry.get("deezer_order", list(releases))
        checked = dict(entry.get("deezer_checked", {}))
        failures = dict(entry.get("deezer_failures", {}))
        # Films and other unnumbered titles are included in the same discography.
        # Put explicit film releases near the front so users can try them sooner.
        order = sorted(order, key=lambda i: not bool(re.search(
            r"\b(?:kinofilm|hörspiel zum film|dino.film)\b", releases[i], re.I)))
        pending = [i for i in order if i not in checked]
        retries = [i for i in order if i in checked and not checked[i][1]
                   and now - checked[i][0] >= MISS_TTL]
        for release_id in [i for i in pending + retries if failures.get(i, 0) <= now][:BATCH_SIZE]:
            try:
                apple_id = await self.resolve(apple_artist, release_id, releases[release_id])
            except Exception:
                failures[release_id] = now + RETRY_INTERVAL
                break  # Don't send a burst when a catalogue service is rate limiting.
            else:
                failures.pop(release_id, None)
                checked[release_id] = (now, apple_id)
        entry.update(deezer_checked=checked, deezer_failures=failures)
        initial_pending = not entry.get("deezer_initial_complete") and (
            not order or any(i not in checked for i in order)
        )
        entry["deezer_initial_complete"] = not initial_pending
        return dict.fromkeys(checked[i][1] for i in order if i in checked and checked[i][1]), initial_pending
