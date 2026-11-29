"""Shared tab navigation and panel visibility checks."""

import re

from browser import expect


TABS = {
    "Tags": ("tags", "#tagsPanel"),
    "Cover Studio": ("covers", "#findPanel"),
    "NFC Writer": ("writer", "#writerPanel"),
    "Playback Routing": ("routing", "#routingPanel"),
    "Diagnostics": ("diagnostics", "#diagnosticsPanel"),
    "Activity Log": ("activity", "#activityPanel"),
}


def select_tab(studio, name):
    tab_id, _ = TABS[name]
    button = studio.locator(f'nav.studio-tabs button[data-tab="{tab_id}"]')
    more = studio.locator("#studioMore")
    hidden_in_menu = more.is_visible() and not button.is_visible()
    if hidden_in_menu:
        more.click()
    button.click()
    expect(button).to_have_attribute("aria-selected", "true")
    if hidden_in_menu:
        expect(more).to_have_attribute("aria-expanded", "false")
        expect(more).to_be_focused()
    for tab, (_, selector) in TABS.items():
        panel = studio.locator(selector)
        if tab == name:
            expect(panel).to_be_visible()
        else:
            expect(panel).to_be_hidden()


def check_tabs(studio, capture=None):
    for name in TABS:
        select_tab(studio, name)
        if capture:
            capture(name)
    expect(studio.locator("#activityResults > div").first).to_be_visible()
    select_tab(studio, "Playback Routing")
    expect(studio.locator("#routingStatus")).to_have_text(
        re.compile(
            r"^(Reader routing active\.|Legacy global destination:|"
            r"Lesegerätezuordnung aktiv\.|Bisheriges globales Wiedergabeziel:)"
        )
    )
    select_tab(studio, "Diagnostics")
    expect(studio.get_by_text(re.compile(r"^(Automatic playback|Automatische Wiedergabe)$"))).to_be_visible()
    select_tab(studio, "Tags")
    expect(studio.get_by_text(re.compile(r"^(Registered audio cards|Registrierte Audiokarten)$"))).to_be_visible()


def check_mobile_navigation(studio, width):
    more = studio.locator("#studioMore")
    if width <= 600:
        expect(more).to_be_visible()
        nav = studio.get_by_role("navigation", name="Studio tasks")
        assert nav.evaluate("(nav) => nav.offsetHeight") <= 60
        more.click()
        expect(nav.get_by_role("button", name="Playback Routing")).to_be_visible()
        more.press("Escape")
        expect(more).to_have_attribute("aria-expanded", "false")
    else:
        expect(more).to_be_hidden()
