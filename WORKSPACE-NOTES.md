# Album Card Studio workspace notes

## Cloud and Windows checkouts

The cloud session used a temporary scratch directory. Run `git rev-parse --show-toplevel` from inside the checkout to find the repository root in a new session.

Windows File Explorer cannot open the cloud filesystem path directly. Creating a folder in the desktop client did not expose it to the cloud session. To work from a Windows folder, select it as the workspace in a local Codex session and open the same folder in File Explorer.

## Resume work on Windows

For a new clone, substitute the repository URL and run this in PowerShell from the parent folder:

```powershell
git clone --branch studio-ui-refinements <repository-url>
```

From an existing clone, run:

```powershell
git fetch origin
git switch studio-ui-refinements
git pull --ff-only
```

Git transfers committed changes. A ZIP of a cloud checkout can carry uncommitted files when a file snapshot is needed.

## Studio UI refinements

- The Tags view groups Home Assistant registration and NFC write status together. A prior tag scan appears as **Scanned**. **Verified** indicates a matching verification scan.
- The tag trash icon offers **Unregister** to remove the Home Assistant mapping and keep the sheet card, or **Delete permanently** to remove both. Unregistered cards can also be removed from the sheet. The physical NFC card can be rewritten afterward.
- **All HA tags** shows the configured automations associated with each tag ID and supports filtering by automation name or entity ID. Event listeners with no tag-ID filter are listed separately. This read-only lookup uses exposed trigger configuration, so indirect or templated references may be missed.
- Cover Studio shows sorting when there are at least two results. An empty sheet shows guidance. Search, sheet settings, and print controls share the left column on wide screens, with a narrower A4 preview on the right. Open NFC Writer from the main navigation to use the current sheet.
- Apple Podcasts show results have a **Browse episodes** action. The episode list shows up to 20 of the newest matches. Select an inclusive publication-date range to find older episodes in the same lookup and fill empty stickers oldest first. The lookup requests up to 200 episodes from Apple. Numbered album ranges remain available as a separate workflow.
- The episode browser also offers **Always play latest episode**. This card uses the show's title and artwork and asks Alexa for its latest Apple Podcasts episode at scan time. Specific-episode cards retain their own episode information.
- NFC Writer shows a separate **Programming progress** panel with registration, writing, and re-read stages. After the reader signals completion, the operator can explicitly switch to the verification prompt. A matching re-read advances the batch even if the operator skips that acknowledgement. Each verified card stays visible until the operator chooses **Write next card**.
- Playback Routing uses a table with an inline add row. Destination changes, completed new rows, and removals save immediately. A failed save restores the last saved view and offers a retry. Switching from legacy global playback still asks for confirmation because it changes what unmapped readers do.
- Diagnostics shows playback setup first, followed by collapsed NFC hardware and tag automation summaries. The automation table puts enabled entries first and describes them as possible overlaps. **Run checks** refreshes the results and timestamp.
- Studio labels, dialogs, and status messages are available in English and German. The Studio follows the Home Assistant interface language, with browser language as a fallback when opened outside the panel. Alexa's command language remains a separate integration setting.

## Studio smoke tests

From the repository root in PowerShell, install the test dependencies into the ignored `.studio-tests/` directory and run with Microsoft Edge:

```powershell
py -m pip install --target .studio-tests/packages -r tests/studio/requirements.txt
py tests/studio/smoke.py --channel msedge
```

`tests/studio/smoke.py` is the command-line runner. Browser setup and live sign-in are in `browser.py`, simulated Home Assistant responses are in `fixtures/home_assistant.html`, and the workflow checks are grouped by feature under `checks/`.

The simulated run loads the local Studio page at 360, 718, and 1280 pixels and checks all six tabs, the Scanned and Verified tag states, search sorting, and the empty, invalid, and populated sheet states. It also checks that sheet cards are available when NFC Writer is opened from the main navigation.

For a live check, fill in `HA_URL`, `HA_USERNAME`, and `HA_PASSWORD` in the ignored root `.env`. Use the Home Assistant base URL and a test administrator account on an instance with Album Card Studio installed. Automated sign-in uses the standard Home Assistant username and password form without MFA. If a value contains spaces or a comment character, quote it in the file.

```powershell
py tests/studio/smoke.py --channel msedge --live
```

The live run opens a fresh browser context, signs in through the main Home Assistant dashboard, and navigates to `/album-card-studio`. It passed at 1280 pixels, including read-only checks of all six tabs and tag, routing, diagnostic, and activity data. The integration registers the panel as administrator-only, and the panel bridge enforces administrator access for its read requests.

A follow-up live session at 360 pixels passed all six tabs, tag scope and text filtering, album search and sorting, sticker placement, the handoff to NFC Writer, and card removal from an isolated browser-local sheet. A physical scan of a spare NFC card appeared in the live Activity Log. The session issued no registration, routing, or NFC write commands.

## Layout review

The baseline simulated browser review found no page-level horizontal overflow across the six tabs at the three tested widths. The notes below record the baseline observations and first iteration.

| Area | Baseline observation | First iteration |
| --- | --- | --- |
| Cover Studio | With two search results, the A4 sheet was below the first screen at 360 and 718 pixels. | Added a compact, selectable sticker grid to **Sheet cards** at widths up to 850 pixels. The full A4 preview remains with the print controls. |
| Mobile navigation | At 360 pixels, the sticky navigation wrapped to three rows and occupied 131 pixels. | Moved the three secondary tabs into **More** at widths up to 600 pixels. |
| NFC Writer | With no detected reader and an empty sheet, the reader selector was blank, the primary action appeared available, and the missing-reader feedback was lower down. | Pending. Show missing prerequisites beside the controls and gate each action independently. |
| Tags | The **Tag written** heading also covers **Scanned**, a state that can come from an ordinary scan. | Renamed the heading **NFC status**. |

Run `py tests/studio/smoke.py --screenshots` to save screenshots of all six tabs and the populated Cover Studio and NFC Writer states to the ignored `.studio-tests/screenshots/` directory.

## Direct deployment to a test instance

Home Assistant serves `studio.html` from the integration’s installed `custom_components/album_card_studio/www/` directory. A direct frontend deployment can copy the file there and refresh the panel without a GitHub release or HACS download. Python or manifest changes can use a separate deploy-and-restart step.

A dedicated SSH key authenticated successfully. The SSH account cannot traverse the Docker data directory directly. The first live deployment used the existing sudo access to back up and atomically replace only the installed `studio.html`. The static route returned HTTP 200 and served the exact tested file. Home Assistant did not need a restart. The deployment did not write tag storage, change routing, or send NFC commands.

The read-only browser smoke test verified the authenticated panel after deployment. Browser-local sheets are scoped to the profile that created them. A server-side deployment command scoped to replacing just `studio.html` remains an option for future iterations.
