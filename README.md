<img src="custom_components/trimlight_select_plus/brand/icon.png" alt="Trimlight Select Plus roofline icon" width="96">

# Trimlight Select Plus for Home Assistant

Control legacy Trimlight Select Plus lights on your local network. Set a repeating bulb pattern, choose an animation, adjust speed and brightness, and recall the result from a Home Assistant scene. Control each light separately or link multiple controllers to one light. Each controller has its own connection sensor. Patterns saved in Home Assistant are shared across all controllers.

![Home Assistant dashboard showing the Trimlight Status card, a red, green and white pattern, linked controller status and effect selection](docs/trimlight-dashboard.png)

*Example dashboard with two controllers linked to one light. Choose your own controller names during setup.*

This unofficial integration targets the [original Trimlight Android app](https://play.google.com/store/apps/details?id=com.spled.trimlight) and TCP port 8189. Trimlight Edge uses a different protocol. Manual and Timer mode, static RGB patterns and a forward chase have been tested on Select Plus hardware using the standalone tools. Other animations and firmware variants need field testing. The release targets Home Assistant Core 2026.12.

## Install

### Home Assistant Marketplace

[![Open Trimlight Select Plus in Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=David-A-Phillips&repository=trimlight-select-plus&category=integration)

Use the button above or add the repository manually.

1. Go to **Settings → Marketplace → Add from link** and connect GitHub if requested.
2. Paste the repository URL below. If prompted for a type, choose **Integration**.
3. Select **Add**, open Trimlight Select Plus, install it and restart Home Assistant.

```text
https://github.com/David-A-Phillips/trimlight-select-plus
```

This is a [custom repository](https://www.home-assistant.io/integrations/marketplace/#custom-repositories). On installations using HACS, add the same URL in **Custom repositories** with type **Integration**.

### Manual installation or upgrade

Download `trimlight-select-plus.zip` from [Releases](https://github.com/David-A-Phillips/trimlight-select-plus/releases). Extract it beside `configuration.yaml`, merging the existing `custom_components` folder. Alternatively, copy the repository's `custom_components/trimlight_select_plus` directory into the existing `custom_components` folder. The manifest should be at `/config/custom_components/trimlight_select_plus/manifest.json`. Restart Home Assistant. Existing entries retain their controller addresses.

### Connect a controller

1. Check your Home Assistant time zone. Every handshake sends local time to the controller. Keep the phone app closed during setup.
2. Open **Settings → Devices & services → Add integration → Trimlight Select Plus**. Enter the controller's LAN IPv4 address and a display name.
3. Repeat for additional controllers. Reserve their IP addresses in your router. The address identifies the configuration entry.
4. Open the device and check **Connection**. Its attributes include the controller name, configured pixel count and detected mode. The configured pixel count may exceed the installed length.

Home Assistant downloads TrimPy during installation. Normal lighting commands stay on your LAN. Keep the controller on your local network.

## Control multiple controllers as one light

1. Add the controller that stores your patterns first. This is your **primary**. When adding another controller, select the primary under **Child of**. For an existing controller, open **Settings → Devices & services → Trimlight Select Plus**, select the controller you want to link and choose **Configure**. Choose **Independent** to unlink it.
2. Use the primary light and its controls in scenes, dashboards and automations. Remove references to the child light. Each child keeps its own connection sensor.
3. Save a design on the primary in the phone app, then close the app. Select a saved effect on the primary light in Home Assistant. Each selection reads the latest design from the primary, plays it there and sends its colors, bulb counts, animation, speed and brightness to each child. Children play the design temporarily, even if their own saved patterns differ.
4. New names appear at startup and every ten minutes. Run **Read controller patterns** to refresh now, or play immediately by name. Replace the example entity ID and name with yours.

```yaml
action: trimlight_select_plus.play_named
target:
  entity_id: light.trimlight
data:
  name: XMAS
```

Names are case-insensitive. For duplicate names use **Play saved pattern** with the primary slot number. If a slot is empty, renamed or unreadable, playback stops before sending that design. Legacy formats without decodable colors cannot be mirrored. A failed command to one device can leave the other running.

Home Assistant also sends RGB, custom designs and mode changes to linked controllers. A bare Manual command changes mode only. For matching output select a design explicitly. Playing in the phone app or triggering an onboard schedule does not trigger mirroring. Animation timing can drift.

### Copy the saved library into controller memory

Run **Sync saved patterns to children** with the primary controller as the source. Review the response with **Apply changes** off. Enable it to overwrite matching slot numbers and fill empty ones. Child-only slots are preserved. Overwriting a slot can change what an existing timer displays. Each changed controller gets a backup under `.storage/trimlight_select_plus.backup.*` before writing. Each write is read back and checked. A failure stops the copy without rolling back previous slots.

For independent lights use **Sync controller patterns** with explicit source and destination. From a checkout, `python3 sync_patterns.py "Primary" "Secondary" --hosts 192.0.2.10 192.0.2.11` previews a copy using example names and addresses. Replace both names with the controller names reported by the connection sensors and use your own IP addresses. Append `--apply` to save a local backup under `controller-backups/` and copy changes.

## Capture the device in a scene

Each controller has a **Light** (power, brightness, effects and solid RGB), an **Animation** dropdown, a **Speed** slider, a **Color pattern** text field and a read-only **Connection** sensor.

1. Open **Settings → Devices & services → Trimlight Select Plus** and open your controller. Enter a pattern such as `red,2,warmwhite,1,green,2`. Choose `STATIC` for fixed lights or `CHASE_FORWARD` for a chase. Set speed from 0 to 255.
2. Turn on the light and set brightness. Edits while on play immediately. Edits while off stage the next pattern in memory. Use the pattern controls before dimming if a fixed controller preset is active.
3. In **Settings → Automations & scenes → Scenes**, create a scene. Add the device, or explicitly add its Light, Animation, Speed and Color pattern entities. Check the values in the live scene editor and save. Leave out the read-only sensor. Repeat for each controller.
4. Assign `scene.turn_on` to your dashboard button and select the saved scene. Test recall after changing the colors. A light-only snapshot of an unnamed multicolor pattern lacks its CSV, animation and speed. Include all four entities or use the named effect workflow below.

The separate controls represent the last editable design. A controller memory slot has its own settings. Unstored edits reset on integration reload. Scenes and named effects persist.

## Add the status card

After installing or updating, restart Home Assistant and reload the dashboard in your browser. Choose **Edit dashboard → Add card**, search **Trimlight Status**, and save. The included read-only card automatically finds Select Plus lights. No separate frontend download is required. To limit it to one device, use a manual card with the following optional configuration.

```yaml
type: custom:trimlight-status
entity: light.trimlight
```

The card shows Off · Timer, On, Unknown or Offline. On displays the last Home Assistant pattern, a sample of the colors, animation, speed and brightness when known. The controller confirms Manual or Timer mode only. App changes within Manual mode can leave the last design stale. After a restart the card shows the last stored HA design as unverified when available. Each linked controller reports its own mode. Without a known design the card shows Pattern unknown. Timer can still run a schedule stored in the app.

## Save a named effect instead

In **Settings → Tools → Actions**, choose **Trimlight Select Plus → Save and play pattern**. Select the light or lights, then enter a name, color pairs, animation, speed and brightness. The action stores the design in Home Assistant and plays it immediately. For example, run this in YAML mode after substituting your entity ID.

```yaml
action: trimlight_select_plus.save_and_play
target:
  entity_id: light.trimlight
data:
  name: Candy Cane
  colors: "red,2,#FFB468,1"
  animation: CHASE_FORWARD
  speed: 95
  brightness: 145
```

Open **Settings → Automations & scenes → Scenes**. Create a scene, add the **light entity**, choose **HA: Candy Cane** as its effect and save. Select the named effect explicitly when editing a scene. Here is the equivalent entry in `scenes.yaml`.

```yaml
- name: Holiday lights
  entities:
    light.trimlight:
      state: "on"
      effect: "HA: Candy Cane"
      brightness: 145
```

The scene references the saved design by name. Giving the scene its own brightness overrides the stored level. Reusing a pattern name updates all scenes that refer to it the next time they apply that effect. Use distinct names for variants. Keep a saved effect available while a scene uses it.

### Pattern controls

| Field | Values |
| --- | --- |
| Colors | One to seven color,count pairs. Each count is 1–30 consecutive bulbs. Use names or six-digit hex RGB. Quote CSV in YAML. |
| Animation | Static, forward or backward chase, wave or comet, middle to out, out to middle, fade, solid fade or strobe. |
| Speed | 0–255 |
| Brightness | 1–255. Use light.turn_off to exit Manual. |

Try `warmwhite,1,off,3` for spaced accent lights. Use `red,2,white,2,blue,2` for repeating stripes. The controller repeats the pattern along the installed lights. Avoid strobe around people sensitive to flashing lights.

### Actions and scheduling

| Action in trimlight_select_plus | Purpose |
| --- | --- |
| save_and_play | Save or replace a design and play it on the selected lights. |
| save_pattern / delete_pattern | Maintain the shared library without sending lighting commands. |
| show_csv / show_pattern | Play a temporary design from CSV or RGB and count rows. For scene recall, save a named pattern. |
| play_saved / play_named | Play the latest primary slot by number or unique name. |
| read_patterns | Read slots 1–30 and refresh effects. |
| write_pattern | Write a named HA design to a slot. Use a printable ASCII name of up to 24 characters. |
| sync_patterns / sync_children | Preview or apply a one-way copy. Memory management actions require an administrator. |
| resume_timer | Return control to the onboard schedule. |

See the [automation guide](AUTOMATION.md) for scripts, named colors and schedules. The [optional Home Assistant package](examples/trimlight_package.yaml) includes two scenes, a script and a weekly schedule with a December override. Installation alone does not activate a schedule.

## Behavior and troubleshooting

- **On** requests Manual mode. **Off** returns to Timer. Disable conflicting daily timers and calendar events in the app if you want Home Assistant to control all schedules. An active onboard event can illuminate lights in Timer mode.
- The light represents manual control. The integration reads mode after a command and polls every two minutes. Actual illumination, colors and animation are not available from the greeting. A successful mode check cannot confirm the pattern. The app may change colors without Home Assistant detecting it.
- Commands to multiple controllers run independently. Animation phases may drift. Only explicit memory writes and syncs with Apply changes enabled overwrite controller slots. Onboard schedules are never copied.
- If the controller is busy, close the mobile app and check LAN connectivity to TCP 8189. Connection attempts retry up to four times per session. A command already sent is never replayed automatically.
- From a copy of this repository, run `python3 check_controllers.py 192.0.2.10` with your own address on a computer on the LAN. See the [test guide](AUTOMATION.md) for a temporary pattern test. Do not post private addresses in issues.

## Development

Run `python3 -m unittest discover -s tests -v` with Python 3.11 or newer. Tests simulate the controller streams and Home Assistant entities. Build the manual installation archive with `python3 tools/package.py`. Verify changes against your target Home Assistant version and controller before relying on unattended schedules.

## License and credits

[GPL-3.0-only](LICENSE). The local transport follows the Select protocol documented by [Ethan Dye's TrimPy](https://github.com/ecdye/TrimPy). TrimPy supplies animation identifiers. This community project is independent of Trimlight and Home Assistant.
