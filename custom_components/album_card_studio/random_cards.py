"""Curated German Peppa stories and duration-aware, chapter-safe sampling."""

import asyncio
import re
from random import SystemRandom

DURATIONS = (15, 30, 60)
CUSTOM_NAME = re.compile(r"Playlist: Zufallsmix (15|30|60) Min: .+", re.ASCII)
TRACK_ID = re.compile(r"[0-9]{1,18}", re.ASCII)
CHAPTER = re.compile(r"^(.+?)\s*(?:\(\s*(?:Teil|Kapitel|Part|Chapter)\s+(\d+)\s*\)|[-\u2013\u2014:]\s*(?:Teil|Kapitel|Part|Chapter)\s+(\d+))", re.IGNORECASE)
CHAPTER_PREFIX = re.compile(
    r"^(?:Teil|Kapitel|Part|Chapter)\s+(\d+)\s*[:\-\u2013\u2014]\s*(\S.*)$",
    re.IGNORECASE,
)
ARTIST_SOURCE = re.compile(r"random:([0-9]{1,18}):(15|30|60):(songs|chapters)", re.ASCII)
CATALOGUE_TTL = 24 * 60 * 60
IMPORT_INTERVAL = 120
IMPORT_BATCH = 16
MAINTENANCE_BATCH = 8
MAINTENANCE_SAMPLE = 4
RETRY_INTERVAL = 60 * 60
CACHE_LIMIT = 5000
LEGACY_LIMIT = 120
MAX_STORY_DURATION = 3 * 60 * 60
MAX_HOUR_SPECIAL_DURATION = 65 * 60
MAX_STORY_TRACKS = 100
NON_STORY = re.compile(r"\b(?:Inhaltsangabe|Outro|Intro|Credits|Vorschau|Trailer)\b", re.IGNORECASE)


def random_source(metadata, minutes=None):
    """Use the existing contentId so already written tags need no migration."""
    content_id = metadata.get("contentId")
    match = ARTIST_SOURCE.fullmatch(content_id) if isinstance(content_id, str) else None
    if not match or (minutes is not None and int(match[2]) != minutes):
        return None
    return match[1], match[3]


def artist_pool_due(entry, now):
    """Use a short cadence only while album IDs remain to be indexed."""
    last_attempt = entry.get("attempted")
    interval = IMPORT_INTERVAL if entry.get("import_pending", True) else CATALOGUE_TTL
    if entry.get("retry_discovery"):
        interval = RETRY_INTERVAL
    return not isinstance(last_attempt, (int, float)) or not 0 <= now - last_attempt < interval


def catalogue_batch(album_ids, indexed, failures, now, initial):
    """Prioritize unseen releases; rotate a few old albums by least recent check."""
    unseen = [i for i in album_ids if i not in indexed]
    ready = [i for i in unseen if failures.get(i, 0) <= now]
    if initial:
        return ready[:IMPORT_BATCH]
    sample = sorted((i for i in album_ids if i in indexed and failures.get(i, 0) <= now),
                    key=indexed.__getitem__)
    return ready[:MAINTENANCE_BATCH] + sample[:MAINTENANCE_SAMPLE]


def merge_catalogue_units(existing, incoming):
    """Rotate newly indexed stories into a bounded pool without duplicating tracks."""
    tracks, titles, result = set(), set(), []
    for title, duration, ids in (*incoming, *existing):
        canonical = title.casefold()
        if canonical in titles or tracks.intersection(ids):
            continue
        tracks.update(ids)
        titles.add(canonical)
        result.append((title, duration, ids))
        if len(result) == CACHE_LIMIT:
            break
    return result


def validated_custom_pool(metadata, *, catalogue=False):
    """Validate compact, server-created Apple Music units embedded in card metadata."""
    units = metadata.get("randomUnits")
    if not isinstance(units, list) or not 1 <= len(units) <= (CACHE_LIMIT if catalogue else LEGACY_LIMIT):
        raise ValueError("The random card has no valid catalogue")
    seen_tracks, seen_titles, result = set(), set(), []
    for unit in units:
        if not isinstance(unit, (tuple, list)) or len(unit) != 3:
            raise ValueError("Invalid unit")
        title, duration, ids = unit
        if not isinstance(title, str) or not title.strip() or len(title) > 250 or title.casefold() in seen_titles:
            raise ValueError("Invalid or duplicate title")
        if type(duration) is not int or not 0 < duration <= (MAX_STORY_DURATION if catalogue else 3640):
            raise ValueError("Invalid duration")
        if (not isinstance(ids, (tuple, list)) or not 1 <= len(ids) <= (MAX_STORY_TRACKS if catalogue else 50)
                or any(not isinstance(i, str) or not TRACK_ID.fullmatch(i) for i in ids)
                or len(set(ids)) != len(ids) or seen_tracks.intersection(ids)):
            raise ValueError("Invalid or duplicate track IDs")
        seen_titles.add(title.casefold())
        seen_tracks.update(ids)
        result.append((title, duration, tuple(ids)))
    return result


def catalogue_units(albums, mode, artist_name):
    """Turn ordered provider tracks into songs or explicitly numbered full stories."""
    seen_titles, seen_tracks, units = set(), set(), []
    for tracks in albums:
        chapters = {}
        for track in tracks:
            if NON_STORY.search(track.name):
                continue
            chapter = CHAPTER.match(track.name)
            prefix = CHAPTER_PREFIX.fullmatch(track.name.strip())
            if mode == "chapters":
                if prefix:
                    number, title = prefix.groups()
                    chapters.setdefault(title.strip(), []).append((int(number), track))
                elif chapter:
                    title, first, second = chapter.groups()
                    chapters.setdefault(title.strip(), []).append((int(first or second), track))
                continue
            if not usable_track(track):
                continue
            if prefix or chapter or re.search(r"\b(?:Teil|Kapitel|Part|Chapter)\s+\d+\b", track.name, re.IGNORECASE):
                continue
            if track.artists and not any(a.name.casefold() == artist_name.casefold() for a in track.artists):
                continue
            add_unit(units, seen_titles, seen_tracks, track.name, [track])
        if mode == "chapters":
            for title, parts in chapters.items():
                parts.sort(key=lambda pair: pair[0])
                if (len(parts) >= 2 and [n for n, _ in parts] == list(range(1, len(parts) + 1))
                        and all(usable_track(track) for _, track in parts)):
                    add_unit(units, seen_titles, seen_tracks, title, [track for _, track in parts])
    return units[:CACHE_LIMIT]


def apple_track_id(track):
    return next(
        (p.item_id for p in track.provider_mappings
         if p.provider_domain == "apple_music" and p.available and TRACK_ID.fullmatch(p.item_id)),
        None,
    )


def usable_track(track):
    return track.duration and apple_track_id(track)


def add_unit(units, seen_titles, seen_tracks, title, tracks):
    title = title.strip()
    ids = tuple(apple_track_id(track) for track in tracks)
    duration = sum(int(track.duration) for track in tracks)
    if (not 0 < len(title) <= 250 or not 0 < duration <= MAX_STORY_DURATION or len(ids) > MAX_STORY_TRACKS
            or title.casefold() in seen_titles or len(set(ids)) != len(ids) or seen_tracks.intersection(ids)):
        return
    seen_titles.add(title.casefold())
    seen_tracks.update(ids)
    units.append((title, duration, ids))
CARD_NAME = re.compile(r"(?:Audio command|Playlist): Zufallskarte (15|30|60) Min", re.IGNORECASE | re.ASCII)


def card_minutes(name):
    """Recognize only named Zufallskarten; leave ordinary audio commands untouched."""
    match = CARD_NAME.fullmatch(name.strip()) if isinstance(name, str) else None
    return int(match[1]) if match else None


# Apple Music DE, from eight verified Hörspiel track lists. One entry per
# complete story; album summaries and outros are not part of these mixes.
STORIES = (
    ("Im Kindergarten", 307, ("1590165995", "1590166116")),
    ("Das Schulfest", 306, ("1590166117", "1590166118")),
    ("Ballettunterricht", 318, ("1590166119", "1590166120")),
    ("Das Theaterstück", 303, ("1590166121", "1590166122")),
    ("Rote Punkte", 301, ("1590166123", "1590166124")),
    ("Schluckauf!", 311, ("1590166126", "1590166127")),
    ("Beste Freunde", 305, ("1604564209", "1604564210")),
    ("Auf dem Spielplatz", 313, ("1604564211", "1604564212")),
    ("Kostümparty", 306, ("1604564213", "1604564214")),
    ("Fahrrad fahren", 305, ("1604564215", "1604564216")),
    ("Mama Wutz hat Geburtstag", 311, ("1604564217", "1604564218")),
    ("Meine Geburtstagsparty", 316, ("1604564219", "1604564220")),
    ("In den Urlaub fliegen", 322, ("1681086766", "1681086767")),
    ("Das Ferienhaus", 319, ("1681086768", "1681086769")),
    ("Urlaub in der Sonne", 321, ("1681086770", "1681086771")),
    ("Die Ferien sind zu Ende", 312, ("1681086772", "1681086774")),
    ("Bootfahren", 334, ("1681086775", "1681086776")),
    ("Skifahren", 321, ("1681086777", "1681086778")),
    ("Peppas Zirkus", 330, ("1683312417", "1683312418")),
    ("Das Kinderfest", 305, ("1683312419", "1683312420")),
    ("Im Aquarium", 312, ("1683312421", "1683312422")),
    ("Parfum", 307, ("1683312423", "1683312424")),
    ("Das Rennauto von Schorsch", 330, ("1683312425", "1683312426")),
    ("Der Luftballon von Schorsch", 330, ("1683312427", "1683312428")),
    ("Die Kürbis-Wettbewerb", 323, ("1487779689", "1487779690", "1487779691")),
    ("Die Musikstunde", 310, ("1487779692", "1487779693", "1487779694")),
    ("London", 345, ("1487779696", "1487779697", "1487779698")),
    ("Experimente mit Papa Wutz", 314, ("1487779699", "1487779700", "1487779701")),
    ("Das Bastelprojekt", 315, ("1487779702", "1487779703", "1487779704")),
    ("Die Polizei", 318, ("1487779705", "1487779706", "1487779707")),
    ("Prinzessin Peppa", 330, ("1536891150", "1536891151", "1536891152")),
    ("Elena Esel", 306, ("1536891153", "1536891154", "1536891155")),
    ("Teddy Lausbub", 352, ("1536891546", "1536891547", "1536891548")),
    ("Mister Kartoffel kommt in die Stadt", 303, ("1536891549", "1536891550", "1536891551")),
    ("Die Zugfahrt", 308, ("1536891552", "1536891553", "1536891554")),
    ("Die Hühner von Oma Wutz", 307, ("1536891555", "1536891556", "1536891557")),
    ("Der Camping - Urlaub", 328, ("1515452016", "1515452018", "1515452019")),
    ("Spielen und Arbeiten", 320, ("1515452020", "1515452021", "1515452022")),
    ("Der Regenbogen", 319, ("1515452023", "1515452024", "1515452025")),
    ("Pedro hat Husten", 310, ("1515452026", "1515452027", "1515452029")),
    ("In der Bücherei", 327, ("1515452031", "1515452034", "1515452036")),
    ("Das Wohnmobil", 355, ("1515452037", "1515452038", "1515452039")),
    ("Das Feuerwehrauto", 314, ("1519216134", "1519216135", "1519216136")),
    ("Der Komposthaufen", 313, ("1519216137", "1519216140", "1519216141")),
    ("Linus Löffel kommt zum Spielen", 328, ("1519216142", "1519216144", "1519216145")),
    ("Der Spendenlauf", 337, ("1519216476", "1519216477", "1519216478")),
    ("Wäsche waschen", 323, ("1519216479", "1519216480", "1519216481")),
    ("Boot fahren mit Polly Piepmatz", 323, ("1519216482", "1519216483", "1519216484")),
)


def draw_story_card(minutes, previous, pool=STORIES, *, rng=None):
    """Prefer a mix without any story just announced; otherwise reroll as usual."""
    if previous:
        try:
            return story_mix(minutes, rng=rng, pool=[story for story in pool if story[0] not in previous])
        except ValueError:
            pass
    return story_mix(minutes, previous, rng=rng, pool=pool)


def story_intro(titles, german):
    """Speak the full mix in its playback order, not the individual chapters."""
    spoken = [re.sub(r"\s*\((?:Folge|Episode)\s+\d+\)$", "", " ".join(title.split()), flags=re.I)
              for title in titles]
    if german:
        opening = "Dein H\u00f6rmix: "
        ending = " F\u00fcr einen anderen Mix, leg die Karte noch einmal auf."
    else:
        opening = "Your story mix: "
        ending = " For a different mix, scan the card again."
    return opening + "; ".join(spoken) + "." + ending


async def wait_for_story_intro(superseded, message, *, gap=None):
    """Allow speech to finish and give the listener time to scan again."""
    delay = max(4.0, len(message.split()) / 2.4 + 3.0) if gap is None else gap
    try:
        await asyncio.wait_for(superseded.wait(), timeout=delay)
    except TimeoutError:
        pass
    return not superseded.is_set()


def story_mix(minutes, previous=frozenset(), *, rng=None, pool=STORIES, allow_voice_duration=False, tolerance=40):
    """Return full stories near the target; avoid repeating the last set if possible."""
    if not (5 <= minutes <= 60 if allow_voice_duration else minutes in DURATIONS):
        raise ValueError("Unsupported random-card duration")
    rng = rng or SystemRandom()
    target = minutes * 60
    stories = list(pool)
    rng.shuffle(stories)
    # A bitset finds new reachable lengths without scanning the entire table for
    # every album. Keep one immutable predecessor per length for reconstruction.
    ceiling = target + tolerance
    mask = (1 << (ceiling + 1)) - 1
    reachable = 1
    witness = {}
    singles = []
    for story in stories:
        length = story[1]
        if minutes == 60 and len(story[2]) > 1 and 55 * 60 <= length <= MAX_HOUR_SPECIAL_DURATION:
            singles.append((length, (story,)))
            continue  # Specials are played on their own, never padded with chapters.
        if length > ceiling:
            continue
        newly = ((reachable << length) & mask) & ~reachable
        reachable |= newly
        while newly:
            bit = newly & -newly
            duration = bit.bit_length() - 1
            witness[duration] = (duration - length, story)
            newly ^= bit

    def reconstruct(length):
        chosen = []
        while length:
            length, story = witness[length]
            chosen.append(story)
        return tuple(chosen)

    acceptable = singles + [(length, reconstruct(length))
                            for length in range(max(1, target - tolerance), ceiling + 1)
                            if length in witness]
    if not acceptable:
        raise ValueError("No complete-story mix near the target duration")
    different = [x for x in acceptable if frozenset(story[0] for story in x[1]) != previous]
    options = different or acceptable
    if allow_voice_duration:
        nearest = min(abs(length-target) for length, _ in options)
        options = [opt for opt in options if abs(opt[0]-target) <= nearest + 20]
    duration, chosen = rng.choice(options)
    ordered = list(chosen)
    rng.shuffle(ordered)
    return {
        "duration": duration,
        "titles": [story[0] for story in ordered],
        "tracks": [f"apple_music://track/{track}" for story in ordered for track in story[2]],
    }
