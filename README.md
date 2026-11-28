# Album Card Studio

Experimental v0.3.0 for Home Assistant Container. Not live-tested.

## Installation
1. Add https://github.com/HoffmannThomas/ha-album-card-studio as a HACS custom repository (Integration).
2. Download main and restart Home Assistant.
3. Settings > Devices & services > Add integration > Album Card Studio.
4. Choose the Alexa media player, catalogue country, command language and automatic NFC playback.

No YAML or separate automation required. If upgrading from v0.1.0, remove the old album_card_studio YAML entry and disable the old Album Studio automation to avoid duplicate playback. Existing Album: tags are handled by the built-in listener when enabled; disable other overlapping automations as appropriate. Options are editable via Configure.

Open Album Studio in the administrator sidebar. Search albums, register tags and print at A4, 100%, no margins or headers/footers. Test on plain paper. Write cards via Settings > Tags in the iPhone Companion App.

Default sheet: 80 x 50 mm, gaps 15/5 mm, left 18 mm, top 15 mm, 2 columns, 5 rows. Registered library is stored in HA tags; sheet is browser-local. Artwork is retrieved from Apple; print only artwork you have permission to use.

## Limitations
Experimental, no live HA or HACS validation yet. Studio panel remains English; setup is translated into German and English. No direct iPhone NFC writing or permanent artwork cache. Playback uses Apple Music and Alexa custom media commands. Back up configuration before testing.

Search results can be sorted by relevance, natural title order (2 before 10), artist or release year. The search uses the Apple music album catalogue, not a dedicated audiobook catalogue; up to 200 matches are requested.

## Desktop scanner workflow
Add an album to the sheet, select Scan to link and scan an unused card with a scanner that emits Home Assistant tag_scanned events. Confirm the detected ID. This associates the scanner's reported ID; it does not write NFC memory. iPhone Companion App writing remains a separate workflow using Register tag and Settings > Tags. Tag management lists album or all HA tags, IDs, last scan and reprint for Studio metadata. Existing named tags are protected from overwrite. Scanner and iPhone may report different IDs; verify with your hardware.
