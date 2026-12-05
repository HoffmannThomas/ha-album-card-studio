"""Verify whole-story selection with no Home Assistant runtime needed."""
import importlib.util
from pathlib import Path
import asyncio
import ast
import json
from urllib.parse import urlsplit
import re
import random
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

SOURCE = Path(__file__).resolve().parents[1] / "custom_components" / "album_card_studio" / "random_cards.py"
SPEC = importlib.util.spec_from_file_location("studio_random_cards", SOURCE)
assert SPEC and SPEC.loader
cards = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cards)


class ArtistCatalogueCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_first_import_resumes_then_checks_new_releases_and_old_samples(self):
        tree = ast.parse(SOURCE.with_name("__init__.py").read_text(encoding="utf-8"))
        names = {"cached_pool", "cached_card_pools", "refresh_artist_cache"}
        tree.body = [node for node in tree.body if getattr(node, "name", None) in names]
        saved, requests, discoveries = [], [], []
        now, known, offline = [1000], list(range(1, 466)), [False]
        throttle_once = {2}

        async def discover(*_):
            discoveries.append(now[0])
            if offline[0]:
                raise RuntimeError("offline")
            return "Example", dict.fromkeys(map(str, known), "apple_music")

        class FakeMusic:
            async def get_album_tracks(self, item_id, provider):
                self.assert_provider(provider)
                i = int(item_id)
                requests.append(i)
                if i in throttle_once:
                    throttle_once.remove(i)
                    raise TimeoutError("transient rate limit")
                return [SimpleNamespace(name=f"Kapitel {n}: Story {i}", duration=450,
                                        provider_mappings=[SimpleNamespace(provider_domain="apple_music",
                                            available=True, item_id=str(i * 2 + n))])
                        for n in (1, 2)]

            @staticmethod
            def assert_provider(provider):
                if provider != "apple_music":
                    raise AssertionError(provider)

        scope = {"asyncio": asyncio, "DOMAIN": "studio", "time": lambda: now[0],
                 "_LOGGER": SimpleNamespace(debug=lambda *a, **k: None),
                 "configured_music_assistant": lambda _: SimpleNamespace(music=FakeMusic()),
                 "discover_artist_catalogue": discover, "os": SimpleNamespace(environ={}), "SERIES": {}}
        scope.update({name: getattr(cards, name) for name in (
            "validated_custom_pool", "random_source", "artist_pool_due", "catalogue_batch",
            "CATALOGUE_TTL", "RETRY_INTERVAL", "catalogue_units", "merge_catalogue_units")})
        exec(compile(tree, "cache test", "exec"), scope)
        cache = {}
        state = {"artist_pool_cache": cache, "artist_pool_lock": asyncio.Lock(),
                 "artist_pool_store": SimpleNamespace(async_delay_save=lambda fn, _: saved.append(fn))}
        hass = SimpleNamespace(data={"studio": state})
        refresh = scope["refresh_artist_cache"]
        initial = await refresh(hass, "123", "chapters")
        self.assertEqual(len(requests), 16)
        self.assertEqual(len(initial["randomUnits"]), 15)
        self.assertEqual(initial["randomUnits"][0], ("Story 1", 900, ("3", "4")))
        self.assertIn("2", initial["failures"])
        await refresh(hass, "123", "chapters")
        self.assertEqual(len(saved), 1)
        # Reconstruct the cache from JSON as after a restart.
        state["artist_pool_cache"] = json.loads(json.dumps(saved[-1](), sort_keys=True))
        for _ in range(32):
            now[0] += cards.IMPORT_INTERVAL
            entry = await refresh(hass, "123", "chapters")
        self.assertEqual(discoveries, [1000])
        self.assertEqual(len(entry["randomUnits"]), 465)
        self.assertEqual(requests.count(2), 2)
        self.assertEqual(len(requests), 466)
        self.assertTrue(entry["initial_complete"])
        self.assertFalse(entry["import_pending"])

        known[:0] = list(range(466, 478))
        now[0] += cards.CATALOGUE_TTL
        maintained = await refresh(hass, "123", "chapters")
        self.assertEqual(requests[-12:], [*range(466, 474), 1, 3, 4, 5])
        self.assertEqual(len(maintained["randomUnits"]), 473)
        now[0] += cards.IMPORT_INTERVAL
        await refresh(hass, "123", "chapters")
        self.assertEqual(len(requests), 478)
        self.assertEqual(len(discoveries), 2)

        offline[0] = True
        now[0] += cards.CATALOGUE_TTL
        stale = await refresh(hass, "123", "chapters")
        self.assertEqual(stale["randomUnits"], maintained["randomUnits"])
        self.assertTrue(stale["retry_discovery"])
        metadata = {"contentId": "random:123:15:chapters"}
        self.assertEqual(list(scope["cached_card_pools"](state, metadata, 15))[0], stale["randomUnits"])
        self.assertEqual(len(requests), 478)

    async def test_bridge_supplies_additional_apple_album_to_the_playback_pool(self):
        tree = ast.parse(SOURCE.with_name("__init__.py").read_text(encoding="utf-8"))
        names = {"cached_pool", "cached_card_pools", "refresh_artist_cache"}
        tree.body = [node for node in tree.body if getattr(node, "name", None) in names]
        requests = []
        calls = []

        async def catalogue(*_):
            return "PAW Patrol", {"40": "apple_music_instance"}

        async def supplement(entry, artist, now):
            calls.append((artist, now))
            return {"46": None, "40": None}, False

        async def album_tracks(id_, provider):
            requests.append((id_, provider))
            return [SimpleNamespace(name=f"Kapitel {n}: Story {id_}", duration=450,
                                    provider_mappings=[SimpleNamespace(provider_domain="apple_music",
                                            available=True, item_id=f"{id_}{n}")]) for n in (1, 2)]

        scope = {"asyncio": asyncio, "DOMAIN": "studio", "time": lambda: 1000,
                 "_LOGGER": SimpleNamespace(debug=lambda *a, **k: None),
                 "configured_music_assistant": lambda _: SimpleNamespace(
                     music=SimpleNamespace(get_album_tracks=album_tracks)),
                 "discover_artist_catalogue": catalogue, "os": SimpleNamespace(environ={}),
                 "SERIES": {"1398609389": "15167501"}}
        scope.update({name: getattr(cards, name) for name in (
            "validated_custom_pool", "random_source", "artist_pool_due", "catalogue_batch",
            "CACHE_LIMIT", "CATALOGUE_TTL", "RETRY_INTERVAL", "catalogue_units", "merge_catalogue_units")})
        exec(compile(tree, "bridge integration test", "exec"), scope)
        state = {"artist_pool_cache": {}, "artist_pool_lock": asyncio.Lock(),
                 "catalogue_bridge": SimpleNamespace(supplement=supplement),
                 "artist_pool_store": SimpleNamespace(async_delay_save=lambda *_: None)}
        hass = SimpleNamespace(data={"studio": state})
        await scope["refresh_artist_cache"](hass, "1398609389", "chapters")
        meta = {"contentId": "random:1398609389:15:chapters"}
        pool, = scope["cached_card_pools"](state, meta, 15)
        self.assertIn(("Story 46", 900, ("461", "462")), pool)
        self.assertEqual(requests, [("46", "apple_music_instance"), ("40", "apple_music_instance")])
        self.assertEqual(calls, [("1398609389", 1000)])  # No Deezer call when scanning.

    async def test_full_catalogue_follows_official_page_links_without_token_leaks(self):
        tree = ast.parse(SOURCE.with_name("__init__.py").read_text(encoding="utf-8"))
        tree.body = [node for node in tree.body if getattr(node, "name", None) == "apple_catalogue_ids"]
        path = "/v1/catalog/de/artists/123/albums"
        pages = {}
        for offset in range(0, 465, 100):
            pages[offset] = {
                "data": [{"id": str(i + 1)} for i in range(offset, min(offset + 100, 465))],
                "next": f"{path}?offset={offset + 100}" if offset < 400 else None,
            }
        called = []

        class Reply:
            def __init__(self, offset):
                self.offset = offset

            async def __aenter__(self):
                return self

            async def __aexit__(self, *_):
                pass

            def raise_for_status(self):
                pass

            async def json(self):
                return pages[self.offset]

        def get(url, *, headers, allow_redirects, timeout):
            self.assertTrue(url.startswith("https://api.music.apple.com" + path))
            self.assertEqual(headers, {"Authorization": "Bearer fake-token"})
            self.assertFalse(allow_redirects)
            called.append(url)
            offset = int(url.split("offset=")[1]) if "offset=" in url else 0
            return Reply(offset)

        scope = {"TRACK_ID": cards.TRACK_ID, "re": re, "urlsplit": urlsplit,
                 "ClientTimeout": lambda **_: None,
                 "CACHE_LIMIT": cards.CACHE_LIMIT,
                 "async_get_clientsession": lambda _: SimpleNamespace(get=get)}
        exec(compile(tree, "api pagination test", "exec"), scope)
        discover = scope["apple_catalogue_ids"]
        self.assertEqual(len(await discover(None, "123", "de", "fake-token")), 465)
        self.assertEqual(len(called), 5)
        pages[0]["next"] = "https://example.invalid/leak"
        with self.assertRaises(ValueError):
            await discover(None, "123", "de", "fake-token")
        self.assertEqual(len(called), 6)

    async def test_legacy_embedded_pool_works_without_a_cache(self):
        tree = ast.parse(SOURCE.with_name("__init__.py").read_text(encoding="utf-8"))
        tree.body = [node for node in tree.body if getattr(node, "name", None) in
                     {"cached_pool", "cached_card_pools"}]
        scope = {"validated_custom_pool": cards.validated_custom_pool, "random_source": cards.random_source}
        exec(compile(tree, "legacy cache test", "exec"), scope)
        old = {"contentId": "random:123:30:chapters", "randomUnits": [["One", 1800, ["42"]]]}
        self.assertEqual(list(scope["cached_card_pools"]({"artist_pool_cache": {}}, old, 30)),
                         [[("One", 1800, ("42",))]])


class StoryIntroTests(unittest.IsolatedAsyncioTestCase):
    async def test_rescan_cancels_the_wait_before_playback(self):
        superseded = asyncio.Event()
        waiter = asyncio.create_task(cards.wait_for_story_intro(superseded, "Hello", gap=1))
        await asyncio.sleep(0)
        superseded.set()
        self.assertFalse(await waiter)
        self.assertTrue(await cards.wait_for_story_intro(asyncio.Event(), "Hello", gap=0.001))


class StoryHandoffTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tree = ast.parse(SOURCE.with_name("__init__.py").read_text(encoding="utf-8"))
        names = {"stop_story_output", "announce_story_mix", "submit_card_playback"}
        tree.body = [node for node in tree.body if getattr(node, "name", None) in names]
        self.scope = {"asyncio": asyncio}
        exec(compile(tree, "story handoff test", "exec"), self.scope)
        self.states = {name: SimpleNamespace(state="idle") for name in ("keller", "keller_ma")}
        self.calls = []
        self.arrived = asyncio.Event()
        self.stopped = asyncio.Event()
        self.lock = asyncio.Lock()

        async def service(domain, action, data, *, blocking):
            self.assertTrue(blocking)
            self.calls.append((domain, action, data))
            if action == "media_stop":
                self.arrived.set()
                await self.stopped.wait()
                self.states[data["entity_id"]].state = "idle"

        self.hass = SimpleNamespace(states=self.states, services=SimpleNamespace(async_call=service))

    async def test_music_assistant_stops_before_alexa_speaks_and_replaces_the_queue(self):
        self.states["keller_ma"].state = "playing"
        self.states["keller"].state = "playing"
        scan = asyncio.Event()
        announce = self.scope["announce_story_mix"]
        step = asyncio.create_task(announce(self.hass, "keller", "keller_ma", scan, self.lock, "Neuer Mix"))
        await asyncio.wait_for(self.arrived.wait(), 1)
        self.assertEqual(self.calls, [("media_player", "media_stop", {"entity_id": "keller_ma"})])
        self.stopped.set()
        self.assertTrue(await step)
        await self.scope["submit_card_playback"](self.hass, self.lock, scan, "music_assistant",
                                                 {"entity_id": "keller_ma", "enqueue": "replace"})
        self.assertEqual([action for _, action, _ in self.calls], ["media_stop", "alexa_media", "play_media"])

    async def test_native_stream_is_stopped_when_music_assistant_is_idle(self):
        self.states["keller"].state = "paused"
        self.stopped.set()
        self.assertTrue(await self.scope["announce_story_mix"](
            self.hass, "keller", "keller_ma", asyncio.Event(), self.lock, "Mix"))
        self.assertEqual(self.calls[0], ("media_player", "media_stop", {"entity_id": "keller"}))

    async def test_idle_player_does_not_get_an_unnecessary_stop(self):
        self.assertTrue(await self.scope["announce_story_mix"](
            self.hass, "keller", "keller_ma", asyncio.Event(), self.lock, "Mix"))
        self.assertEqual([action for _, action, _ in self.calls], ["alexa_media"])

    async def test_new_scan_during_stop_suppresses_old_announcement_and_playback(self):
        self.states["keller_ma"].state = "buffering"
        old = asyncio.Event()
        task = asyncio.create_task(self.scope["announce_story_mix"](
            self.hass, "keller", "keller_ma", old, self.lock, "Alter Mix"))
        await asyncio.wait_for(self.arrived.wait(), 1)
        old.set()
        self.stopped.set()
        self.assertFalse(await task)
        self.assertFalse(await self.scope["submit_card_playback"](
            self.hass, self.lock, old, "music_assistant", {"entity_id": "keller_ma"}))
        self.assertTrue(await self.scope["announce_story_mix"](
            self.hass, "keller", "keller_ma", asyncio.Event(), self.lock, "Neuer Mix"))
        self.assertEqual([action for _, action, _ in self.calls], ["media_stop", "alexa_media"])

    async def test_stop_without_state_confirmation_leaves_no_speech_gap(self):
        self.states["keller_ma"].state = "playing"
        self.hass.services.async_call = AsyncMock()
        self.assertFalse(await self.scope["stop_story_output"](
            self.hass, "keller", "keller_ma", asyncio.Event(), settle=0))


class StoryPrefetchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tree = ast.parse(SOURCE.with_name("__init__.py").read_text(encoding="utf-8"))
        names = {"prefetch_story_tracks", "wait_for_story_with_prefetch"}
        tree.body = [node for node in tree.body if getattr(node, "name", None) in names]
        self.scope = {"asyncio": asyncio, "_LOGGER": SimpleNamespace(debug=lambda *a, **k: None)}
        exec(compile(tree, "story prefetch test", "exec"), self.scope)

    async def test_only_the_first_chapters_are_prefetched_with_bounded_concurrency(self):
        active = 0
        maximum = 0
        seen = []

        async def lookup(uri):
            nonlocal active, maximum
            seen.append(uri)
            active += 1
            maximum = max(maximum, active)
            await asyncio.sleep(0)
            active -= 1
            if uri == "2":
                raise ValueError("unavailable metadata")

        self.scope["configured_music_assistant"] = lambda _: SimpleNamespace(
            music=SimpleNamespace(get_item_by_uri=lookup))
        await self.scope["prefetch_story_tracks"](None, list(map(str, range(40))),
                                                   asyncio.Event(), asyncio.Semaphore(3))
        self.assertEqual(seen, list(map(str, range(18))))
        self.assertEqual(maximum, 3)

    async def test_new_scan_aborts_prefetch_and_never_plays_old_mix(self):
        await self.verify_wait_cleanup(cancel_scan=True)

    async def test_slow_prefetch_does_not_extend_announced_wait(self):
        await self.verify_wait_cleanup(cancel_scan=False)

    async def verify_wait_cleanup(self, cancel_scan):
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def lookup(_):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        async def speech_wait(superseded, _speech):
            await asyncio.wait_for(started.wait(), 1)
            if cancel_scan:
                superseded.set()
            return not superseded.is_set()

        self.scope["configured_music_assistant"] = lambda _: SimpleNamespace(
            music=SimpleNamespace(get_item_by_uri=lookup))
        self.scope["wait_for_story_intro"] = speech_wait
        proceed = await asyncio.wait_for(self.scope["wait_for_story_with_prefetch"](
            None, asyncio.Event(), "Mix", ["1"], asyncio.Semaphore(3)), 1)
        self.assertEqual(proceed, not cancel_scan)
        self.assertTrue(stopped.is_set())


class RandomCardTests(unittest.TestCase):
    def test_existing_content_id_points_to_the_same_artist_cache(self):
        older = {"contentId": "random:1398609389:30:chapters", "randomUnits": [["One", 1800, ["42"]]]}
        newer = {"contentId": "random:1398609389:15:chapters"}
        self.assertEqual(cards.random_source(older, 30), cards.random_source(newer, 15))
        self.assertIsNone(cards.random_source(older, 15))
        self.assertIsNone(cards.random_source({"contentId": "random:bad:15:chapters"}))

    def test_backoff_has_distinct_initial_maintenance_and_failure_intervals(self):
        self.assertTrue(cards.artist_pool_due({}, 100))
        for details, delay in [
            ({}, cards.IMPORT_INTERVAL),
            ({"import_pending": False}, cards.CATALOGUE_TTL),
            ({"retry_discovery": True}, cards.RETRY_INTERVAL),
        ]:
            entry = {"attempted": 100, **details}
            self.assertFalse(cards.artist_pool_due(entry, 100 + delay - 1))
            self.assertTrue(cards.artist_pool_due(entry, 100 + delay))

    def test_long_special_stays_whole_on_sixty_minute_cards(self):
        special = ("Long episode", 3720, tuple(str(i) for i in range(1, 61)))
        pool = [special, ("Short episode", 450, ("90", "91"))]
        self.assertEqual(cards.validated_custom_pool({"randomUnits": [special]}, catalogue=True), [special])
        with self.assertRaises(ValueError):
            cards.validated_custom_pool({"randomUnits": [special]})
        mix = cards.story_mix(60, pool=pool)
        self.assertEqual(mix["titles"], ["Long episode"])
        self.assertEqual(mix["duration"], 3720)
        self.assertEqual(mix["tracks"], [f"apple_music://track/{i}" for i in special[2]])
        with self.assertRaises(ValueError):
            cards.story_mix(30, pool=pool)

    def test_refresh_preserves_ordered_tracks_and_duration_and_deduplicates(self):
        old = [("Same", 900, ("1", "2")), ("Other", 450, ("3", "4"))]
        fresh = [("same", 895, ("6", "5")), ("New", 1800, ("7", "8"))]
        self.assertEqual(cards.merge_catalogue_units(old, fresh), [*fresh, old[1]])
        self.assertEqual(cards.merge_catalogue_units(old, []), old)

    def test_story_intro_lists_stories_in_playback_order(self):
        message = cards.story_intro(["Die Rettung (Folge 4)", "Der Fototermin"], True)
        self.assertIn("Die Rettung; Der Fototermin.", message)
        self.assertIn("Karte noch einmal", message)

    def test_redraw_prefers_no_previous_stories_and_keeps_duration(self):
        pool = [("Old", 900, ("11",)), ("New A", 420, ("12",)), ("New B", 480, ("13",))]
        previous = frozenset({"Old"})
        mix = cards.draw_story_card(15, previous, pool, rng=random.Random(4))
        self.assertEqual(set(mix["titles"]), {"New A", "New B"})
        self.assertEqual(cards.draw_story_card(15, previous, pool[:1])["titles"], ["Old"])

    def test_feature_film_can_be_indexed_but_is_never_cut_to_fit_an_hour(self):
        film = ("Dino-Film", 5992, tuple(str(i) for i in range(1, 65)))
        self.assertEqual(cards.validated_custom_pool({"randomUnits": [film]}, catalogue=True), [film])
        with self.assertRaises(ValueError):
            cards.story_mix(60, pool=[film])

    def test_only_exact_card_names_trigger_a_mix(self):
        for minutes in cards.DURATIONS:
            self.assertEqual(cards.card_minutes(f"Playlist: Zufallskarte {minutes} Min"), minutes)
            self.assertEqual(cards.card_minutes(f"Audio command: Zufallskarte {minutes} Min"), minutes)
        for name in (None, "Album: Zufallskarte 15 Min", "Playlist: Zufallskarte 1", "Playlist: Zufallskarte 20 Min"):
            self.assertIsNone(cards.card_minutes(name))

    def test_catalogue_excludes_incomplete_stories_and_never_uses_chapters_as_songs(self):
        def track(id_, title, available=True):
            return SimpleNamespace(
                item_id="internal-id", name=title, duration=100,
                artist_names=["Example"],
                artists=[SimpleNamespace(name="Example")],
                provider_mappings=[SimpleNamespace(provider_domain="apple_music", available=available, item_id=id_)],
            )

        album = [track("2", "Trip (Teil 02)"), track("1", "Trip (Teil 01)"),
                 track("3", "Incomplete - Kapitel 1"), track("4", "Incomplete - Kapitel 2"),
                 track("5", "Incomplete - Kapitel 3", False),
                 track("6", "Gap - Teil 1"), track("7", "Gap - Teil 3"),
                 track("8", "Regular Song")]
        self.assertEqual(cards.catalogue_units([album], "chapters", "Example"), [("Trip", 200, ("1", "2"))])
        self.assertEqual(cards.catalogue_units([album], "songs", "Example"), [("Regular Song", 100, ("8",))])

    def test_catalogue_groups_chapter_numbers_before_the_title(self):
        def track(id_, title, available=True):
            return SimpleNamespace(
                name=title, duration=100, artists=[SimpleNamespace(name="Example")],
                provider_mappings=[SimpleNamespace(provider_domain="apple_music", available=available, item_id=id_)],
            )

        story = "Lokfuehrerin Henrietta (Folge 461)"
        whole = [track(str(n), f"Kapitel {n:02d}: {story}") for n in range(12, 0, -1)]
        other = [
            track("23", "Kapitel 03: Gap"), track("21", "Kapitel 01: Gap"),
            track("31", "Kapitel 01: Unavailable"),
            track("32", "Kapitel 02: Unavailable", available=False),
            track("41", "Kapitel 01: Duplicate"), track("42", "Kapitel 02: Duplicate"),
            track("43", "Kapitel 02: Duplicate"),
            track("50", "Theme song"),
        ]
        album = [other[-1], *whole, *other[:-1]]
        self.assertEqual(cards.catalogue_units([album], "chapters", "Example"),
                         [(story, 1200, tuple(str(n) for n in range(1, 13)))])
        self.assertEqual(cards.catalogue_units([album], "songs", "Example"),
                         [("Theme song", 100, ("50",))])

    def test_duration_and_original_chapter_order(self):
        metadata = {title: (duration, [f"apple_music://track/{i}" for i in ids])
                    for title, duration, ids in cards.STORIES}
        self.assertEqual(len(metadata), len(cards.STORIES))
        for minutes in cards.DURATIONS:
            rng = random.Random(minutes)
            last = frozenset()
            for _ in range(24):
                mix = cards.story_mix(minutes, last, rng=rng)
                self.assertLessEqual(abs(mix["duration"] - minutes * 60), 40)
                self.assertEqual(mix["duration"], sum(metadata[t][0] for t in mix["titles"]))
                self.assertEqual(mix["tracks"], [uri for t in mix["titles"] for uri in metadata[t][1]])
                self.assertEqual(len(mix["tracks"]), len(set(mix["tracks"])))
                chosen = frozenset(mix["titles"])
                self.assertNotEqual(chosen, last)
                last = chosen
