"""Tag status, NFC programming, and tag deletion checks."""

from browser import expect
from checks.navigation import select_tab


def check_tag_statuses(studio):
    expect(studio.get_by_text("Scanned", exact=True)).to_be_visible()
    expect(studio.get_by_text("✓ Verified", exact=True)).to_be_visible()
    expect(studio.get_by_text("NFC status", exact=True)).to_have_count(1)
    actions = studio.locator("#library .tagrow").filter(has_text="Album: Verified album")
    for label, tooltip in (
        ("Reprint", "Reprint"),
        ("Write replacement", "Write replacement"),
        ("Copy ID", "Copy ID"),
        ("Delete Album: Verified album", "Delete"),
    ):
        action = actions.get_by_role("button", name=label, exact=True)
        expect(action).to_have_attribute("title", tooltip)
        expect(action).to_have_text("")
        expect(action.locator("svg")).to_be_visible()


def check_writer_progress(page, studio, capture=None):
    select_tab(studio, "NFC Writer")
    page.once("dialog", lambda dialog: dialog.accept())
    studio.locator("#writerProgram").click()
    progress = studio.locator("#writerProgressPanel")
    expect(progress).to_be_visible()
    expect(progress.locator("#writerPhase")).to_have_text("Ready to write")
    expect(progress.locator('[aria-current="step"]')).to_have_text("Write card")
    expect(progress.locator("#writerClock")).to_contain_text("Verification time remaining")
    progress.locator("#writeFinished").click()
    expect(progress.locator("#writerPhase")).to_have_text("Waiting for verification scan")
    expect(progress.locator('[aria-current="step"]')).to_have_text("Verify by re-reading")
    if capture:
        capture("NFC Writer waiting for verification")
    frame = page.locator('iframe[title="Album Card Studio"]')
    frame.evaluate("(frame) => frame.testScan(false)")
    expect(progress.locator("#writeStatus")).to_contain_text("different tag")
    expect(progress.locator("#writerCount")).to_have_text("0 of 4 cards verified")
    frame.evaluate("(frame) => frame.testScan(true)")
    expect(progress.locator("#writerPhase")).to_have_text("Card verified")
    expect(progress.locator("#writerCount")).to_have_text("1 of 4 cards verified")
    expect(progress.locator("#writerSteps [data-complete]")).to_have_count(3)
    expect(progress.locator("#writeNext")).to_be_visible()
    if capture:
        capture("NFC Writer card verified")

    page.once("dialog", lambda dialog: dialog.accept())
    progress.locator("#writeNext").click()
    expect(progress.locator("#writerPhase")).to_have_text("Ready to write")
    frame.evaluate("(frame) => frame.testScan(true)")
    expect(progress.locator("#writerCount")).to_have_text("2 of 4 cards verified")
    expect(progress.locator("#writeNext")).to_be_visible()
    progress.locator("#writeCancel").click()
    expect(progress.locator("#writerPhase")).to_have_text("Cancelled by user")
    expect(progress.locator("#writerReset")).to_be_hidden()


def check_tag_deletion(studio):
    select_tab(studio, "Tags")
    row = studio.locator("#library .tagrow").filter(has_text="Album: Alpha Album")
    expect(row.get_by_text("✓ Verified")).to_be_visible()
    delete = row.get_by_role("button", name="Delete Album: Alpha Album von Test Artist")
    dialog = studio.get_by_role("dialog")
    delete.click()
    dialog.get_by_role("button", name="Cancel", exact=True).click()
    expect(row.get_by_text("✓ Verified")).to_be_visible()

    studio.get_by_role("button", name="Delete Album: Scanned album").click()
    dialog.get_by_role("button", name="Delete permanently").click()
    expect(studio.locator("#libraryStatus")).to_contain_text("Test deletion failed")
    expect(studio.get_by_role("button", name="Delete Album: Scanned album")).to_be_visible()

    delete.click()
    dialog.get_by_role("button", name="Unregister").click()
    expect(studio.locator("#libraryStatus")).to_contain_text("Unregistered Album: Alpha Album")
    expect(row.get_by_text("Not registered")).to_be_visible()
    delete.click()
    expect(dialog.get_by_role("button", name="Unregister")).to_be_hidden()
    dialog.get_by_role("button", name="Delete permanently").click()
    expect(row).to_have_count(0)

    verified = studio.locator("#library .tagrow").filter(has_text="Album: Verified album")
    verified.get_by_role("button", name="Reprint", exact=True).click()
    expect(studio.locator("#sheetCount")).to_have_text("4 / 10")
    select_tab(studio, "Tags")
    verified.get_by_role("button", name="Delete Album: Verified album").click()
    dialog.get_by_role("button", name="Delete permanently").click()
    expect(verified).to_have_count(0)
    expect(studio.get_by_text("Album: Scanned album", exact=True)).to_be_visible()

    select_tab(studio, "Cover Studio")
    expect(studio.locator("#sheetCount")).to_have_text("3 / 10")
    studio.locator("#query").fill("multiple")
    studio.get_by_role("button", name="Search", exact=True).click()
    result = studio.locator("#results .entry").filter(has_text="Alpha Album")
    result.get_by_role("button", name="Add", exact=True).click()
    expect(studio.locator("#entries .sheetTitle").filter(has_text="Alpha Album")).to_be_visible()
    expect(studio.locator("#sheetCount")).to_have_text("4 / 10")



def check_tag_automations(studio, capture=None):
    select_tab(studio, "Tags")
    studio.locator("#libraryScope").select_option("all")
    unnamed = studio.locator("#library .tagrow").filter(has_text="legacy-tag")
    matches = unnamed.locator(".tagAutomationGroup")
    expect(matches.locator("summary")).to_have_text("Test automation 1 +1 more")
    matches.locator("summary").click()
    expect(matches.locator("li span")).to_have_text(["Test automation 1", "Test automation 2"])
    expect(matches.locator("li small")).to_have_text([
        "automation.test_1 · Enabled", "automation.test_2 · Disabled",
    ])
    broad = studio.locator("#tagAutomationBroad")
    expect(broad.locator("summary")).to_have_text("Any tag ID (1)")
    expect(matches.get_by_text("Test automation 3", exact=True)).to_have_count(0)
    studio.locator("#libraryFilter").fill("automation.test_2")
    expect(studio.locator("#library .tagrow:not(.taghead)")).to_have_count(1)
    expect(unnamed).to_be_visible()
    if capture:
        unnamed.locator("summary").click()
        capture("Tags automation references")
    studio.locator("#libraryFilter").clear()
    studio.locator("#libraryScope").select_option("album")
    expect(studio.locator("#tagAutomationInfo")).to_be_hidden()
