"""Test the Deezer bridge without Home Assistant or external requests."""
import importlib
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest

PACKAGE = "_studio_bridge_test"
package = ModuleType(PACKAGE)
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "album_card_studio")]
sys.modules[PACKAGE] = package


def import_bridge():
    # The bridge receives Home Assistant's HTTP session. Only the timeout value
    # class needs a shim if the unit-test interpreter doesn't install aiohttp.
    try:
        import aiohttp  # noqa: F401
    except ModuleNotFoundError:
        sys.modules["aiohttp"] = SimpleNamespace(ClientTimeout=lambda **kw: kw)
        try:
            return importlib.import_module(f"{PACKAGE}.catalogue_bridge")
        finally:
            sys.modules.pop("aiohttp")
    return importlib.import_module(f"{PACKAGE}.catalogue_bridge")


mod = import_bridge()
PAW = "1398609389"
DEEZER_PAW = mod.SERIES[PAW]
EPISODE = "Folge 46: Das große Rennen"
FILM = "PAW Patrol - Der Dino-Film (Das Original-Hörspiel zum Film)"


def apple(title, id_, artist=PAW):
    return {"wrapperType": "collection", "artistId": int(artist),
            "collectionId": int(id_), "collectionName": title}


class Reply:
    def __init__(self, value):
        self.value = value

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    def raise_for_status(self):
        if isinstance(self.value, Exception):
            raise self.value

    async def json(self, **_):
        return self.value


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_upc_first_and_exact_episode_and_artist(self):
        seen = []

        def get(url, *, params, **kwargs):
            self.assertFalse(kwargs["allow_redirects"])
            seen.append((url, params))
            if url.endswith("/album/634251381"):
                return Reply({"id": 634251381, "artist": {"id": 15167501}, "upc": "4064066531089"})
            self.assertEqual(params["country"], "DE")
            self.assertEqual(params["upc"], "4064066531089")
            return Reply({"results": [apple("Folge 461: anderes Hörspiel", "461"),
                                      apple(EPISODE, "32", artist="123"),
                                      apple(EPISODE, "1764566842")]})

        bridge = mod.CatalogueBridge(SimpleNamespace(get=get), apple_gap=0)
        self.assertEqual(await bridge.resolve(PAW, "634251381", EPISODE), "1764566842")
        self.assertEqual(len(seen), 2)
        self.assertTrue(seen[-1][0].endswith("/lookup"))

    async def test_title_fallback_is_strict_and_does_not_confuse_film_with_regular_episode(self):
        responses = iter([
            {"id": 1, "artist": {"id": 15167501}, "upc": "4062851333016"},
            {"results": []},
            {"results": [apple("Folge 290: Dino Rescue", "29"), apple(FILM, "6796817598"),
                         apple("PAW Patrol: Dino-Film Soundtrack", "28")]},
        ])
        calls = []

        def get(url, *, params, **_):
            calls.append((url, params))
            return Reply(next(responses))

        bridge = mod.CatalogueBridge(SimpleNamespace(get=get), apple_gap=0)
        self.assertEqual(await bridge.resolve(PAW, "1", FILM), "6796817598")
        self.assertEqual(calls[-1][1]["term"], FILM)
        self.assertTrue(calls[-1][0].endswith("/search"))
        self.assertIsNone(mod.apple_match([apple(FILM, "1"), apple(FILM, "2")],
                                         PAW, FILM, exact_product=False))

    async def test_pages_are_loaded_but_release_lookups_are_batched_and_persisted(self):
        order = []

        def get(url, *, params, **_):
            if "/artist/" in url:
                index = params["index"]
                order.append(index)
                rows = [{"id": i, "title": f"Folge {i}: Geschichte"} for i in
                        (range(1, 8) if index == 0 else range(8, 13))]
                return Reply({"data": rows, "next": "https://not-followed.invalid/" if index == 0 else None})
            if "/album/" in url:
                release = int(url.rsplit("/", 1)[1])
                return Reply({"id": release, "artist": {"id": 15167501}, "upc": f"{release:012d}"})
            release = int(params["upc"])
            return Reply({"results": [apple(f"Folge {release}: Geschichte", str(release + 100))]})

        bridge = mod.CatalogueBridge(SimpleNamespace(get=get), apple_gap=0)
        entry = {}
        matched, pending = await bridge.supplement(entry, PAW, 1000)
        self.assertTrue(pending)
        self.assertEqual(list(matched), list(map(str, range(101, 109))))
        self.assertEqual(order, [0, 7])
        matched, pending = await bridge.supplement(entry, PAW, 1120)
        self.assertFalse(pending)
        self.assertEqual(list(matched), list(map(str, range(101, 113))))
        self.assertEqual(order, [0, 7])

    async def test_temporary_failure_keeps_confirmed_results_and_defers_retry(self):
        bridge = mod.CatalogueBridge(None, apple_gap=0)
        entry = {"deezer_releases": {"1": EPISODE, "2": FILM}, "deezer_next_discovery": 2000,
                 "deezer_checked": {"1": (0, "1764566842")}}
        calls = []

        async def fail(*args):
            calls.append(args)
            raise TimeoutError

        bridge.resolve = fail
        matches, pending = await bridge.supplement(entry, PAW, 1000)
        self.assertTrue(pending)
        self.assertEqual(list(matches), ["1764566842"])
        await bridge.supplement(entry, PAW, 1100)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("2", entry["deezer_checked"])
