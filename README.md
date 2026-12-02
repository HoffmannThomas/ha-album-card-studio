# Album Card Studio

<img src="custom_components/album_card_studio/www/icon.svg" width="96" alt="Album Card Studio icon">

Experimental integration for Home Assistant Container. Not live-tested.

## Installation
1. Add https://github.com/HoffmannThomas/ha-album-card-studio as a HACS custom repository (Integration).
2. Download the latest versioned release and restart Home Assistant.
3. Settings > Devices & services > Add integration > Album Card Studio.
4. Choose the Alexa media player, catalogue country, command language and automatic NFC playback.

No YAML or separate automation required. If upgrading from v0.1.0, remove the old album_card_studio YAML entry and disable the old Album Studio automation to avoid duplicate playback. Existing Album: tags are handled by the built-in listener when enabled; disable other overlapping automations as appropriate. Options are editable via Configure.

Open Album Studio in the administrator sidebar. Search albums, register tags and print at A4, 100%, no margins or headers/footers. Test on plain paper. Write cards via Settings > Tags in the iPhone Companion App.

Default sheet: 80 x 50 mm, gaps 15/5 mm, left 18 mm, top 15 mm, 2 columns, 5 rows. Registered library is stored in HA tags; sheet is browser-local. Artwork is retrieved from Apple; print only artwork you have permission to use.

## Limitations
The integration is experimental. The Studio and integration setup support English and German. The Studio follows the Home Assistant interface language and falls back to English for other languages. The command language in integration settings controls Alexa playback separately. No direct iPhone NFC writing or permanent artwork cache. Playback uses Apple Music and Alexa custom media commands. Back up configuration before testing.

Search results can be sorted by relevance, natural title order (2 before 10), artist or release year. Album search requests up to 200 matches from the public iTunes catalogue for your configured country. Apple Music's app can show different results. To select a specific edition you found in Apple Music, copy its album link, paste it into the **Apple Music albums** search field, and click **Search**. The album must be available in the configured catalogue.

From a known album, choose **Browse related albums** to open its credited artist’s catalogue. **Relevance** puts releases with more shared credits first. Filter by title or credit to narrow the list, or sort by release year to browse chronologically.

## Desktop scanner workflow
Add an album to the sheet, select Scan to link and scan an unused card with a scanner that emits Home Assistant tag_scanned events. Confirm the detected ID. This associates the scanner's reported ID; it does not write NFC memory. iPhone Companion App writing remains a separate workflow using Register tag and Settings > Tags. Tag management lists album or all HA tags, IDs, last scan and reprint for Studio metadata. Existing named tags are protected from overwrite. Scanner and iPhone may report different IDs; verify with your hardware.

## Adonno NFC writer
Select the discovered ESPHome write_tag_id action in NFC writer. Studio shows the current card's cover, title and artist while programming. It detects the matching Cancel writing button from the selected reader's action name. Set a reader-specific override in Advanced reader settings if the button uses a custom entity ID. Use Write & verify for one album or Program sheet for sequential cards. Clear the reader and confirm once. With supported TagReaders, the activity LED advances the display to verification. Lift and re-scan the written card, then remove it as the next card is armed automatically. Other readers can use the manual progress controls. Registration precedes writing; interrupted writes can leave registered but unprogrammed tags. Verification requires a matching Home Assistant scan. With a detected TagReader, the scan must also come from the selected reader. Verification may trigger playback. If the cancel button is unavailable or the command fails, cancel on the reader device page and acknowledge it in Studio. Reader preference is browser-local. Not hardware-tested.

## Episode ranges
Open Add episode range, enter series and start/end (up to 100), then Find range. Matches use explicit episode labels or leading numbers followed by punctuation and series text in title/artist. Missing episodes are shown; ambiguous editions require selection. Fill empty stickers adds selected matches in numeric order without overwriting existing slots or duplicating albums already on the sheet. Catalogue search is limited to Apple music albums; tracks within a single album are not supported. Larger ranges can be filled across sheets manually.

## Changelog and releases

See [CHANGELOG.md](CHANGELOG.md) for the full version history. New releases are automatically published from the manifest version, using the corresponding changelog entry as release notes. Every new version must include a non-empty matching entry.
