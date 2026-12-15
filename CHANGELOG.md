## 0.5.0

- Choose Child of in controller settings to mirror House commands to Back Patio from one light. Update existing automations to target only the primary.
- Discover saved patterns and play them by name or slot. Each selection reads the primary again so phone-app edits apply on the next HA command.
- Preview and apply library copies with destination backups and readback verification. Write individual HA designs to controller memory.
- Show child modes and saved design details on Trimlight Status. Restored history is labeled unverified. Restart Home Assistant and refresh the browser after upgrading.

## 0.4.0

- Added native Animation, Speed and Color pattern entities alongside each controller light. Include all four in scenes to recall unnamed patterns.
- Combined concurrent scene edits into one pattern request. Edits while off stay staged until the next On.
- Added the read-only Trimlight Status dashboard card with automatic controller discovery. Pattern details show the last HA command.
- Fixed color mode reporting for multicolor effect snapshots. Restart Home Assistant and refresh the dashboard after upgrading.

## 0.3.0

- Use Save and play pattern to combine color pairs, animation, speed and brightness in a named effect. Scenes can recall the effect after a restart.
- Control each legacy Select Plus controller over the LAN. Verify Manual and Timer mode after commands and check connectivity every two minutes.
- Includes custom repository metadata, an original roofline icon, examples and optional weekly scheduling.
- The standalone tools have been tested with Manual, Timer, static RGB and a forward chase on Select Plus. The Home Assistant release still needs live verification. Timer mode can run onboard schedules.

For manual installation extract trimlight-select-plus.zip beside configuration.yaml and restart Home Assistant.
