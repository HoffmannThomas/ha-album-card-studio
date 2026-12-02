"""Run workflows that use the simulated Home Assistant fixture."""

from checks.card_lifecycle import check_tag_automations, check_tag_deletion, check_tag_statuses, check_writer_progress
from checks.cover_studio import check_cover_workflow, check_latest_podcast_card, check_podcast_workflow
from checks.diagnostics import check_diagnostics
from checks.navigation import check_mobile_navigation, select_tab
from checks.routing import check_routing_edits


def check_simulated_workflows(page, studio, width, capture=None):
    check_tag_statuses(page, studio)
    check_mobile_navigation(studio, width)

    # Follow the same sheet from creation through writing and tag deletion.
    check_cover_workflow(studio, width)
    if capture:
        capture("NFC Writer populated")
        select_tab(studio, "Cover Studio")
        studio.locator("#sheetSettings summary").click()
        capture("Cover Studio populated")
    check_podcast_workflow(studio, width)
    check_writer_progress(page, studio, capture)
    check_tag_deletion(studio)
    check_latest_podcast_card(studio)
    check_tag_automations(studio, capture)

    check_diagnostics(studio, capture)
    check_routing_edits(studio, capture)
