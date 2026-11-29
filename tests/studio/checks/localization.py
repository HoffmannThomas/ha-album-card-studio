"""Check translated static and dynamic Studio text."""

from browser import expect, mock_studio
from checks.navigation import check_tabs, select_tab


def check_german_ui(browser, screenshots=None):
    page = browser.new_page(viewport={"width": 360, "height": 900}, locale="en-US")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        studio = mock_studio(page, language="de-DE")
        check_tabs(studio)
        expect(studio.locator("html")).to_have_attribute("lang", "de")
        expect(studio.get_by_role("navigation", name="Studio-Bereiche")).to_be_visible()
        expect(studio.get_by_text("✓ Geprüft", exact=True)).to_be_visible()

        select_tab(studio, "Cover Studio")
        expect(studio.get_by_role("group", name="Etikett auswählen")).to_be_visible()
        studio.locator("#searchKind").select_option("podcast")
        studio.locator("#query").fill("Test Podcast")
        studio.get_by_role("button", name="Suchen", exact=True).click()
        studio.get_by_role("button", name="Folgen ansehen").click()
        expect(studio.locator("#podcastTitle")).to_have_text("Folgen von Test Podcast")
        expect(studio.locator("#podcastStatus")).to_have_text("3 von 3 Folgen angezeigt, neueste zuerst.")
        expect(studio.locator("#podcastLatest")).to_contain_text("Immer die neueste Folge abspielen")
        assert studio.locator("main").evaluate(
            "main => main.ownerDocument.documentElement.scrollWidth === "
            "main.ownerDocument.documentElement.clientWidth"
        )

        select_tab(studio, "Diagnostics")
        expect(studio.locator("#diagnosticAutomationSummary")).to_have_text("12 erkannt · 4 aktiv")
        expect(studio.get_by_text("Automatische Wiedergabe", exact=True)).to_be_visible()
        if screenshots:
            page.screenshot(path=str(screenshots / "360-diagnostics-de.png"), animations="disabled")
        assert not errors, errors
    finally:
        page.context.close()
