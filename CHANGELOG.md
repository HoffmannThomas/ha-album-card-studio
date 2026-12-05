# Changelog

All notable changes to Album Card Studio are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [Semantic Versioning](https://semver.org/). Earlier entries describe development versions; not all were published as GitHub releases.

## [Unreleased]

## [0.11.0] - 2026-12-05

### Added

- Create reusable 15-, 30-, or 60-minute NFC mixes for an Apple Music artist, with separate song and whole-story modes.
- Cache complete stories and their ordered chapters in Home Assistant. For German PAW Patrol and Peppa Pig Hörspiele, supplement the catalogue by resolving Deezer release metadata back to Apple Music.
- Announce the selected stories on compatible Echo players, stop previous playback before the introduction, and prepare chapter metadata while it speaks.
- Configure an optional playback start volume per reader.

### Changed

- Make NFC batches easier to program and verify, including when switching between cards.
- Recognize chapter numbers before or after a story title and exclude incomplete sets. Existing printed cards do not need to be rewritten.

## [0.10.0] - 2026-12-02

### Added

- Paste an Apple Music album link into Cover Studio to find the exact edition in the configured catalogue.
- Browse related albums from a known release. Sort by shared credits or release year and filter by title or credit.

### Changed

- Prioritize matching artist credits in album search relevance.
- Use the exact Apple Music album page as a fallback for runtimes when the iTunes lookup omits track durations.

## [0.9.0] - 2026-11-29

### Added
- Browse the 20 newest episodes of an Apple Podcasts show and fill stickers from an inclusive publication-date range. Create cards that always request the latest episode or cards for a specific episode.
- English and German Studio interface and setup options.
- Automation references and search by automation name in **All HA tags**.
- Playwright smoke checks for simulated Home Assistant and an optional read-only live check.

### Changed
- Use compact mobile navigation, a selectable sticker grid on narrower screens, and a smaller desktop print preview beside the Cover Studio controls.
- Show NFC registration, writing, and re-read verification in a dedicated progress panel. Wait for the operator before starting the next card.
- Use icon-only tag actions. Unregister a tag while keeping its sheet card, or permanently remove both.
- Save playback routing edits from an inline table, with a retry option if saving fails.
- Summarize playback setup, NFC hardware, and tag automations in Diagnostics.

## [0.8.0] - 2026-11-28

### Changed
- Refresh all six tabs with consistent navigation, spacing, primary actions and responsive layouts.
- Add collection metrics and direct create-card action, collapsible sheet settings, selectable sheet rows and print-to-writer shortcut.
- Improve writer field grouping, routing layout, diagnostic readability and activity empty state.
- Preserve print dimensions and existing NFC and playback behavior.

## [0.7.0] - 2026-11-28

### Added
- Apple Podcasts show search and experimental episode search, with publication-date Alexa commands.
- Manual Apple Music playlist cards and optional custom Alexa commands; no Apple Music developer token required.
- Typed audio tags in existing registration, writing and playback routing workflows; preserve legacy album tags.

## [0.6.1] - 2026-11-28

### Changed
- Move playback mappings into a dedicated Playback Routing tab.
- Limit new reader selections to ESPHome devices with detected NFC write actions; retain existing mappings when devices are unavailable.

## [0.6.0] - 2026-11-28

### Added
- Configure multiple reader-to-media-player mappings in Diagnostics, including programming-only readers.
- Preserve legacy global playback until mappings are explicitly saved; ignore unmapped readers thereafter.
- Scope programming playback suppression to the writer device when uniquely resolved, otherwise retain global safety pause.
- Preserve routing when changing integration options.

## [0.5.9] - 2026-11-28

### Added
- Separate Tag written column showing verified, scanned, or not verified status.
- Persist matching NFC write verification timestamps in Home Assistant tag metadata, including replacement writes; preserve existing metadata.

## [0.5.8] - 2026-11-28

### Changed
- Simplify Cover Studio sheet album rows to album title and Remove action; keep registration and NFC operations in Tags and NFC Writer.

## [0.5.7] - 2026-11-28

### Changed
- Use full-width compact tag rows with inline actions, registration status and separate last-scan column.
- Include unregistered sheet albums in the tag overview with registration actions and counts; retain mobile wrapping.

## [0.5.6] - 2026-11-28

### Changed
- Open the card confirmation automatically after Register & write and after each verified card; arm the reader directly after confirmation.
- Cancelling the confirmation stops the batch and releases the Studio playback pause.

## [0.5.5] - 2026-11-28

### Added
- Automatically look up complete album track durations from the Apple catalogue for sheet albums and show total runtime alongside release year in the cover-and-title layout.
- Cache successful durations in sheet metadata and allow retrying missing durations; omit incomplete totals.

## [0.5.4] - 2026-11-28

### Changed
- Simplify NFC Writer with all-sheet or single-album selection, register-only and register-and-write actions, and collapsible advanced settings and history.
- Temporarily suppress Studio playback during programming using a renewable two-minute backend lease; restore after completion or cancellation acknowledgement.
- Leave external Home Assistant automations unchanged.

## [0.5.3] - 2026-11-28

### Fixed
- Enforce separate visible panels for each workspace, including Diagnostics and Activity Log.
- Hide Sheet Albums outside Cover Studio and NFC Writer.

## [0.5.2] - 2026-11-28

### Changed
- Guided NFC writer feedback with explicit registration, command acceptance and scan verification stages, batch progress, countdown and timestamped session history.
- Explain missing readers, empty sheets, mismatched scans and errors.
- Lock reader selection during programming and require acknowledgement of manual hardware cancellation after interrupted writes.

### Fixed
- Prevent silent returns when starting an unavailable writer or empty batch.

## [0.5.1] - 2026-11-28

### Added
- Read-only diagnostics for playback settings, media player, ESPHome writers and best-effort tag automation inspection.
- Local activity log of recent tag scans, accepted playback commands and playback errors, with filters and automatic refresh.
- Keep up to 200 activity events in memory until Home Assistant restarts.

## [0.5.0] - 2026-11-28

### Added
- Separate Tags, Cover Studio and NFC Writer workspaces with shared sheet state.
- Continue directly from cover creation to NFC programming; reprints and replacement writes open the relevant workspace.

### Changed
- Open the tag overview by default and expand its list to use the available space.
- Keep scan-link controls in the writer workspace and hide navigation when printing.

## [0.4.7] - 2026-11-28

### Fixed
- Resolve NFC writer aliases through ESPHome configuration entry titles and their linked devices, before falling back to registry name matching.
- Keep device name discovery working when optional entity registry lookup fails.

## [0.4.6] - 2026-11-28

### Changed
- Display custom Home Assistant device names in the NFC writer dropdown, falling back to original device names or ESPHome action IDs.
- Preserve the underlying action ID and disambiguate duplicate display names.

## [0.4.5] - 2026-11-28

### Added
- Native Home Assistant integration and Marketplace brand icons in standard and high-resolution PNG formats.

## [0.4.4] - 2026-11-28

### Changed
- Organize the complete version history into human-readable Added, Changed and Fixed sections.
- Publish the matching changelog entry as GitHub release notes for HACS users.
- Require a non-empty changelog entry before automatically publishing a new version.

## [0.4.3]

### Fixed
- Address the collapsed Studio iframe and large empty grey area by sizing the panel to the available viewport.
- Recalculate panel height when the browser viewport changes and remove resize listeners when disconnected.

## [0.4.2]

### Added
- Original NFC music card logo in the Studio header, browser favicon and repository README.

### Changed
- Update the Home Assistant sidebar icon to a contactless symbol.

## [0.4.1]

### Added
- Search numbered audiobook and Hörspiel episode ranges (up to 100 episodes).
- Preview missing episodes and choose between ambiguous catalogue editions.
- Fill empty sticker positions in numeric order without overwriting existing cards or duplicating albums on the current sheet.

## [0.4.0]

### Added
- Discover and select ESPHome NFC writer actions.
- Program individual NFC cards or sequential sheet batches.
- Require overwrite confirmation and a matching tag scan before advancing.
- Optional reader cancel-writing button configuration.

## [0.3.0]

### Added
- Filter Home Assistant tags, view IDs and last scan information, and reprint album cards.
- Link a scanned unused tag to a sheet album with explicit confirmation.

### Changed
- Compact controls and cleaner desktop layout.

## [0.2.1]

### Added
- Sort catalogue results by relevance, natural title order, artist or release year.
- Remember the preferred sorting mode.

### Changed
- Request up to 200 catalogue results.

## [0.2.0]

### Added
- Native Home Assistant configuration and options flows.
- English and German setup translations.
- Optional built-in NFC playback and configurable catalogue, player and language.

### Changed
- Remove the manual YAML setup requirement.

## [0.1.0]

### Added
- Initial experimental Album Card Studio integration.
