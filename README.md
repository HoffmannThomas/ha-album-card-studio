# Album Card Studio

Experimental v0.1.0 custom integration for Home Assistant Container. Not live-tested.

## Install via HACS
Add https://github.com/HoffmannThomas/ha-album-card-studio as a custom repository, category Integration. Download the default branch. Add the following to configuration.yaml and restart Home Assistant:

```yaml
album_card_studio:
```

Open Album Studio in the administrator sidebar. Install examples/automation.yaml using the automation editor (adjust media_player.ava if needed). Search albums, select stickers, register tags and print at A4, 100%, no margins, no headers or footers, background graphics enabled. Test on plain paper first. Use Settings > Tags in the iPhone Companion App to write the registered tags. No direct NFC writing from the panel.

Default sheet: 80 x 50 mm, 15 mm horizontal gap, 5 mm vertical gap, left 18 mm, top 15 mm, 2 columns, 5 rows. Album artwork is retrieved from Apple; use only artwork you have permission to print. Registration uses HA tag WebSocket commands; compatibility needs live verification. Current sheet is browser-local; registered library is stored in HA tag descriptions. No additional token required.

## Limitations
YAML setup, English interface, no permanent artwork cache, no published GitHub release yet. Back up your HA configuration before testing. Report errors with HA version and logs (remove secrets).
