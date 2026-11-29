"""Diagnostics summaries and expandable details."""

from browser import expect
from checks.navigation import select_tab


def check_diagnostics(studio, capture=None):
    select_tab(studio, "Diagnostics")
    panel = studio.locator("#diagnosticsPanel")
    expect(panel.locator("#diagnosticPlayback")).to_contain_text("1 reader routed to playback")
    expect(panel.locator("#diagnosticChecked")).to_contain_text("Checked")
    hardware = panel.locator("#diagnosticHardware")
    automations = panel.locator("#diagnosticAutomations")
    expect(hardware.locator("summary")).to_contain_text("2 readers · 2 writer actions")
    expect(automations.locator("summary")).to_contain_text("12 detected · 4 enabled")
    expect(hardware.locator("#diagnosticHardwareDetails")).to_be_hidden()
    table = automations.get_by_role("table", include_hidden=True)
    expect(table).to_be_hidden()
    if capture:
        capture("Diagnostics compact")

    hardware.locator("summary").click()
    expect(hardware.get_by_text("desk_write_tag_id", exact=True)).to_be_visible()
    automations.locator("summary").click()
    expect(table).to_be_visible()
    expect(table.locator("tbody tr")).to_have_count(12)
    expect(table.locator("tbody td")).to_have_text(["Enabled"] * 4 + ["Disabled"] * 8)
    expect(automations.locator("#diagnosticLimitations")).to_contain_text("indirect triggers")
    if capture:
        capture("Diagnostics expanded")

    panel.get_by_role("button", name="Run checks").click()
    expect(panel.locator("#diagnosticStatus")).to_be_hidden()
    expect(automations).to_have_attribute("open", "")
    panel.get_by_role("button", name="Playback Routing").click()
    expect(studio.locator("#routingPanel")).to_be_visible()
