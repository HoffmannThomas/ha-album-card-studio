"""Cover Studio search, sticker placement, and podcast workflows."""

from browser import expect
from checks.navigation import select_tab


def check_cover_workflow(studio, width):
    select_tab(studio, "Cover Studio")
    expect(studio.locator("#continueWriter")).to_have_count(0)
    print_button = studio.locator("main > aside #print")
    sort = studio.locator("#sort")
    expect(studio.locator("#sheetEmpty")).to_be_visible()
    expect(print_button).to_be_enabled()
    expect(sort).to_be_hidden()
    grid = studio.get_by_role("group", name="Select sticker")
    compact = width <= 850
    if compact:
        slot = grid.get_by_role("button", name="Sticker 2: empty")
        slot.focus()
        slot.press("Space")
        expect(slot).to_be_focused()
        expect(slot).to_have_attribute("aria-pressed", "true")
        expect(studio.locator("#summary")).to_contain_text("Selected sticker 2")
    else:
        expect(grid).to_be_hidden()

    studio.locator("#query").fill("Sven Nordqvist")
    studio.get_by_role("button", name="Search", exact=True).click()
    results = studio.locator("#results .entry")
    expect(results).to_have_count(2)
    expect(results.first).to_contain_text("Original audio")
    expect(results.last).to_contain_text("TV adaptation")
    results.first.get_by_role("button", name="Browse related albums").click()
    expect(results).to_have_count(2)
    expect(results.first).to_contain_text("Pettersson zeltet")
    expect(results.last).to_contain_text("Other recording")
    studio.locator("#relatedAlbumFilter").fill("Fred Maire")
    expect(results).to_have_count(1)
    expect(results.first.get_by_role("button", name="Add")).to_be_enabled()

    for query, result_count in (("single", 1), ("multiple", 2)):
        studio.locator("#query").fill(query)
        studio.get_by_role("button", name="Search", exact=True).click()
        expect(studio.locator("#results .entry")).to_have_count(result_count)
        expect(studio.locator("#relatedAlbumFilter")).to_be_hidden()
        if result_count == 1:
            expect(sort).to_be_hidden()
        else:
            expect(sort).to_be_visible()

    sort.select_option("title")
    first = studio.locator("#results .entry").first
    expect(first).to_contain_text("Alpha Album")
    first.get_by_role("button", name="Add", exact=True).click()
    expect(studio.locator("#sheetEmpty")).to_be_hidden()
    if compact:
        expect(grid.get_by_role("button", name="Sticker 2: Alpha Album")).to_be_visible()
        expect(grid.get_by_role("button", name="Sticker 3: empty")).to_have_attribute(
            "aria-pressed", "true"
        )

    studio.locator("#sheetSettings summary").click()
    width = studio.locator("#settings input").first
    width.fill("250")
    width.press("Tab")
    expect(studio.locator("#summary")).to_have_text("Invalid A4 dimensions")
    expect(print_button).to_be_disabled()
    expect(grid).to_be_hidden()
    width.fill("80")
    width.press("Tab")
    expect(print_button).to_be_enabled()
    if compact:
        expect(grid.get_by_role("button", name="Sticker 2: Alpha Album")).to_be_visible()
    assert studio.locator("main").evaluate(
        "(main) => main.ownerDocument.documentElement.scrollWidth === "
        "main.ownerDocument.documentElement.clientWidth"
    )
    select_tab(studio, "NFC Writer")
    expect(studio.locator("#writerPanel")).to_be_visible()
    expect(studio.locator("#writerAlbum option").filter(has_text="Alpha Album")).to_have_count(1)


def check_podcast_workflow(studio, width):
    select_tab(studio, "Cover Studio")
    studio.locator("#searchKind").select_option("podcast")
    studio.locator("#query").fill("Test Podcast")
    studio.get_by_role("button", name="Search", exact=True).click()
    studio.get_by_role("button", name="Browse episodes").click()
    expect(studio.locator("#podcastTitle")).to_have_text("Test Podcast episodes")
    expect(studio.locator("#podcastItems strong")).to_have_text(
        ["The ending", "The middle", "The beginning"]
    )

    studio.locator("#podcastFrom").fill("2026-02-02")
    studio.locator("#podcastTo").fill("2026-02-01")
    batch = studio.get_by_role("button", name="Add date range to sheet")
    expect(batch).to_be_disabled()
    studio.locator("#podcastFrom").fill("2026-02-01")
    studio.locator("#podcastTo").fill("2026-02-02")
    batch.click()
    entries = studio.locator("#entries .sheetTitle")
    first_two = ["1. The beginning", "2. Alpha Album"] if width <= 850 else [
        "1. Alpha Album", "2. The beginning"
    ]
    expect(entries).to_have_text([*first_two, "3. The middle"])
    batch.click()
    expect(studio.locator("#podcastRangeStatus")).to_contain_text("2 already on sheet")
    expect(studio.locator("#podcastItems strong")).to_have_text(["The middle", "The beginning"])
    studio.locator("#podcastFrom").clear()
    studio.locator("#podcastItems .podcastEpisode").first.get_by_role("button", name="Add", exact=True).click()
    expect(entries.last).to_have_text("4. The ending")
    studio.locator("#searchKind").select_option("album")
    expect(studio.locator("#podcastPanel")).to_be_hidden()


def check_latest_podcast_card(studio):
    select_tab(studio, "Cover Studio")
    studio.locator("#searchKind").select_option("podcast")
    studio.locator("#query").fill("Test Podcast")
    studio.get_by_role("button", name="Search", exact=True).click()
    studio.get_by_role("button", name="Browse episodes").click()
    latest = studio.locator("#podcastLatest")
    expect(latest).to_contain_text("Always play latest episode")
    latest.get_by_role("button", name="Add", exact=True).click()
    expect(studio.locator("#sheetCount")).to_have_text("5 / 10")
    printed = studio.locator("#paper .info").filter(has_text="Latest episode")
    expect(printed.locator("strong")).to_have_text("Test Podcast")
    expect(printed.locator("small")).to_have_text(["Test Host", "Latest episode"])
    saved = studio.locator("#paper").evaluate(
        """element => Object.values(JSON.parse(element.ownerDocument.defaultView.localStorage
            .getItem('albumCardStudio')).slots).find(card => card.kind === 'podcast_latest')"""
    )
    assert saved["contentId"] == 14
    assert not {"date", "year", "runtimeMs"}.intersection(saved)
    expect(studio.locator("#entries .sheetTitle").filter(has_text="The ending")).to_be_visible()
    select_tab(studio, "Tags")
    expect(studio.get_by_text("Latest podcast: Test Podcast", exact=True)).to_be_visible()
