"""Playback Routing edits and recovery checks."""

from browser import expect
from checks.navigation import select_tab


def check_routing_edits(studio, capture=None):
    select_tab(studio, "Playback Routing")
    table = studio.get_by_role("table", name="NFC reader playback routes")
    status = studio.locator("#routingStatus")
    living_room = table.get_by_role("combobox", name="Playback destination for Living room reader")
    expect(living_room).to_have_value("media_player.living_room")
    living_room.select_option("media_player.kitchen")
    expect(status).to_contain_text("Could not save")
    expect(living_room).to_have_value("media_player.living_room")
    studio.get_by_role("button", name="Retry save").click()
    expect(status).to_contain_text("Saved")
    expect(living_room).to_have_value("media_player.kitchen")

    table.get_by_role("combobox", name="Reader to add").select_option("reader_b")
    desk = table.get_by_role("combobox", name="Playback destination for Desk reader")
    expect(desk).to_have_count(0)
    table.get_by_role("combobox", name="Destination for new reader").select_option("")
    expect(desk).to_have_value("")
    expect(status).to_contain_text("Saved")
    if capture:
        capture("Playback Routing populated")
    table.get_by_role("button", name="Remove route for Desk reader").click()
    expect(desk).to_have_count(0)
    select_tab(studio, "Tags")
    select_tab(studio, "Playback Routing")
    expect(living_room).to_have_value("media_player.kitchen")
    expect(desk).to_have_count(0)
