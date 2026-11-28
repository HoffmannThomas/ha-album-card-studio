# Changelog

## 0.4.3
- Size the embedded Studio panel to the available viewport instead of relying on percentage height in Home Assistant's custom panel wrapper.
- Recalculate on viewport resize and clean up listeners when disconnected.

## 0.4.2
- Add original NFC music card logo to Studio header and README; update sidebar icon.

## 0.4.1
- Find numbered episode ranges and fill empty stickers in order.
- Preview missing episodes and choose ambiguous editions before filling.

## 0.4.0
- Discover ESPHome write_tag_id actions and program individual cards or sheet batches.
- Confirm overwrite and verify expected tag scan before advancing.
- Optional reader cancel button entity.

## 0.3.0
- Compact controls and cleaner desktop layout.
- Filterable HA tag management with counts, IDs, last scan and reprint.
- Link an unused scanned tag to a sheet album with explicit confirmation.

## 0.2.1
- Search sorting by relevance, natural title, artist and year; remember selection.
- Request up to 200 catalogue results.

## 0.2.0
- UI config flow and options, English/German setup translations.
- Built-in optional NFC playback and configurable catalogue/player/language.
- Remove YAML setup requirement.

## 0.1.0
Initial experimental integration.
