# Move lighting control to Home Assistant

## First test the patio without reinstalling anything

Close the mobile app. Run the following from the project directory using Python 3.11 or newer. Replace the example address and controller name with the values for your device.

```bash
python3 check_controllers.py 192.0.2.10
python3 patio_pattern.py --host 192.0.2.10 --name Roofline
```

Look for repeating groups of two red bulbs, three green bulbs, then one blue bulb. Watch for 30 seconds to check whether the pattern persists after the connection closes. Manual readback alone cannot confirm the colors. The test checks for the expected controller name, requests the pattern, then requests Timer even if you interrupt the wait once. It does not restore the previous manual pattern. If interrupted during cleanup, run `python3 patio_pattern.py --host 192.0.2.10 --name Roofline --timer` or use the phone app. An active onboard schedule can illuminate the LEDs in Timer.

To test movement, use one bright bulb followed by five dark bulbs. Repeat with chase-backward to check the direction. Speed ranges from 0 to 255.

```bash
python3 patio_pattern.py --host 192.0.2.10 --name Roofline --animation chase-forward --colors "warmwhite,1,off,5" --speed 100
python3 patio_pattern.py --host 192.0.2.10 --name Roofline --list-animations
```

The script uses the same TrimPy animation names as Home Assistant when available. Without TrimPy it assumes static code 0 and experimental forward and backward chase codes 1 and 2. For the full list on your computer, use an isolated environment in the project folder.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install TrimPy==1.1.0
.venv/bin/python patio_pattern.py --host 192.0.2.10 --name Roofline --list-animations
.venv/bin/python patio_pattern.py --host 192.0.2.10 --name Roofline --animation wave-forward --speed 110
```

For additional checks:

```bash
python3 patio_pattern.py --host 192.0.2.10 --name Roofline --colors "warmwhite,1,off,3" --brightness 160 --seconds 60
python3 patio_pattern.py --host 192.0.2.10 --name Roofline --colors "#ff8000,2,purple,2" --dry-run
```

## Save a shared design

After updating the integration, open Actions in Home Assistant and run this in YAML mode. No lights change until you play it.

```yaml
action: trimlight_select_plus.save_pattern
data:
  name: Candy Cane
  colors: "red,2,#FFB468,2"
  animation: STATIC
  speed: 100
  brightness: 140
```

Names are case-sensitive. Reuse the name to replace a design. To remove one, call `trimlight_select_plus.delete_pattern` with just its name. The built-in examples are Patio Test, Warm Accents and Holiday Chase. Saved designs live in Home Assistant storage and are shared by both controllers across restarts. They do not modify the phone app's slots.

Each CSV pair specifies a color and 1–30 consecutive bulbs. Use 1–7 pairs. Colors accept six-digit RGB hex with optional #, or red, green, blue, white, warmwhite, black, off, orange, amber, yellow, purple, pink, cyan, teal, magenta and gold. Quote CSV in YAML. Black and off are gaps. The controller repeats the sequence along its run. The action editor lists animations. Speed is 0–255 and brightness is 1–255.

### Use a named effect

Choose **HA: Candy Cane** in the light's effect list, or use a standard action. Add brightness to override the saved level.

```yaml
action: light.turn_on
target:
  entity_id: [light.whole_house, light.back_patio]
data:
  effect: "HA: Candy Cane"
```

For a one-off pattern without saving it, use the following action.

```yaml
action: trimlight_select_plus.show_csv
target:
  entity_id: light.back_patio
data:
  colors: "warmwhite,2,off,1"
  brightness: 145
```

For a scene, use a named effect. The scene stores the effect name. Keep that design available. To trigger an ad hoc CSV from motion, a calendar event, a dashboard button or another automation, use a script or the show_csv action directly.

## Optional weekly schedule, scenes and script

[trimlight_package.yaml](examples/trimlight_package.yaml) is separate from the integration ZIP so installing the component never activates a schedule. Review the times and light IDs. The example runs from 6 PM to 10 PM, extended to 11 PM Friday and Saturday in Home Assistant's time zone. It selects Holiday Chase in December and Warm Accents otherwise. It reapplies the schedule at startup and when either light recovers from unavailability. That can override a manual selection on both lights. Outside the schedule it sends both back to Timer.

1. Test both controllers individually. Record existing app timers and calendar events before disabling any. Once HA control works, disable competing app schedules on each controller. Off returns to Timer and cannot override an active app schedule.
2. Copy the example file to `/config/packages/trimlight_package.yaml`. If packages are already included, use your existing package directory and format. Otherwise merge this into configuration.yaml under the existing homeassistant key, creating that key only if absent.

```yaml
homeassistant:
  packages: !include_dir_named packages
```

3. Check the configuration and restart. Verify the generated entity IDs for the schedule, script and scenes. Test `scene.trimlight_evening_glow` and `scene.trimlight_holiday` with `scene.turn_on`. For a script test call `script.trimlight_custom` with a colors string. Edit the weekly time blocks in the package or replace the schedule with a UI Schedule helper and update the entity references.
4. For sunset timing use [evening.yaml](examples/evening.yaml) as a standalone automation instead of running both schedules. Keep Home Assistant online. If it stops while Manual is active the controller can stay lit until HA recovers or you use the app.

The integration discovers saved controller patterns. Phone-app schedules stay on each controller. For [linked controllers](README.md#control-house-and-back-patio-as-one-light), target only the primary and remove the child light from example triggers and actions. A shared action starts both controllers independently. Animation phases can drift.
