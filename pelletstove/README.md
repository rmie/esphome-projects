# pelletstove — MCZ Maestro HA Integration

Replaces [maestrogateway](https://github.com/Chibald/maestrogateway) entirely.  
No MQTT broker, no VM, no Docker. Runs directly inside Home Assistant.

## Architecture

```
HA (custom integration)
  │
  └── WebSocket ──► MCZ stove WiFi hotspot (192.168.120.1:81)
                    via dedicated WiFi card in HA host
```

The integration maintains a **persistent WebSocket connection** to the stove,
polls every 15 s (configurable), and exposes all stove parameters as native HA entities.

## Hardware Prerequisite

Your HA host needs **two WiFi interfaces**:

| Interface | Network |
|---|---|
| `wlan0` (or Ethernet) | Your home LAN |
| `wlan1` (USB dongle or second card) | MCZ stove WiFi hotspot (`MCZ_Maestro_XXXX`) |

Connect `wlan1` to the stove's SSID in HA OS Network settings.  
The stove is always at `192.168.120.1` (hardcoded in the official app too).

## Installation

### Method A: Git Daemon / Local Clone (Fast dev loop)

If you run `git daemon` on your development PC (same loop as `esphome-local-dev`):

1. **Start `git daemon` on your dev machine:**
   ```powershell
   git daemon --base-path="D:\src\github\rmie" --export-all --port=9418 --verbose "D:\src\github\rmie\esphome-projects"
   ```

2. **In HA via SSH / Terminal:**
   ```bash
   # Clone or pull from dev PC
   mkdir -p /config/custom_components
   cd /config
   if [ ! -d "/config/_esphome_dev" ]; then
     git clone git://<DEV_PC_IP>/esphome-projects _esphome_dev
   else
     cd _esphome_dev && git pull && cd /config
   fi

   # Symlink the component into custom_components
   ln -sfn /config/_esphome_dev/pelletstove/custom_components/mcz_maestro /config/custom_components/mcz_maestro
   ```

3. **Restart HA Core:**
   ```bash
   ha core restart
   ```

### Method B: Direct Copy / SMB

1. Copy `custom_components/mcz_maestro/` into your HA config directory:
   ```
   /config/custom_components/mcz_maestro/
   ```
2. Restart Home Assistant.

---

## Configuration

1. Go to **Settings → Devices & Services → Add Integration → MCZ Maestro**.
2. Enter:
   - **Host**: `192.168.120.1`
   - **Port**: `81`
   - **Interface**: `wlan1` (or whatever your stove-facing adapter is named, or empty for default routing)
   - **Poll Interval**: `15` (seconds)

## Entities Created

### Sensors
| Entity | Description |
|---|---|
| `sensor.mcz_stove_state` | Human-readable stove state (Off, Power 1–5, Cooling, Error…) |
| `sensor.mcz_ambient_temperature` | Room temperature |
| `sensor.mcz_fume_temperature` | Exhaust gas temperature |
| `sensor.mcz_boiler_temperature` | Boiler/water temperature |
| `sensor.mcz_puffer_temperature` | Puffer tank temperature |
| `sensor.mcz_return_temperature` | Return water temperature |
| `sensor.mcz_fume_fan_rpm` | Fume fan speed |
| `sensor.mcz_worm_wheel_rpm_live` | Pellet feeder worm wheel RPM |
| `sensor.mcz_pump_pwm` | Water pump duty cycle |
| `sensor.mcz_3_way_valve` | Valve position (Sani / Risc) |
| `sensor.mcz_hours_to_service` | Hours until next service |
| `sensor.mcz_number_of_ignitions` | Total ignition count |
| `sensor.mcz_minutes_to_switch_off` | Countdown to auto-off |
| `sensor.mcz_total_operating_hours` | Total run hours |
| `sensor.mcz_total_pellets` | Lifetime pellets consumed (kg, total increasing) |
| `sensor.mcz_total_pellet_energy` | Lifetime pellet energy (kWh @ 4.8 kWh/kg, total increasing) |
| `sensor.mcz_total_pellet_gas_equivalent` | Pellet consumption as natural-gas-equivalent volume (m³, total increasing — add this as energy-dashboard gas source when your gas meter reports m³) |
| `sensor.mcz_total_feeder_rotations` | Lifetime feeder rotations, incl. dry spin (total increasing) |
| `sensor.mcz_pellet_delivering_rotations` | Lifetime pellet-delivering rotations excl. dry spin (disabled by default) |
| `sensor.mcz_dry_spin_rotations_since_refill` | Rotations counted while hopper flagged empty (disabled by default) |
| `sensor.mcz_pellet_hopper_level` | Estimated hopper fill level (%) |
| `sensor.mcz_pellet_remaining_weight` | Estimated pellets left in hopper (kg) |
| `sensor.mcz_pellet_burn_rate` | Current pellet consumption rate (kg/h) |
| `sensor.mcz_pellet_time_remaining` | Estimated burn time left (h) |
| `sensor.mcz_rotations_since_refill` | Pellet-delivering feeder rotations since last refill |
| `sensor.mcz_last_pellet_refill` | Timestamp of last recorded refill |
| `sensor.mcz_pellet_empty_detected_at` | Timestamp of last empty-hopper detection (disabled by default) |
| `sensor.mcz_pellet_feed_per_rotation` | Learned feed rate per revolution, g/rotation (disabled by default) |

### Switches
| Entity | Description |
|---|---|
| `switch.mcz_power` | Turn stove on/off |
| `switch.mcz_eco_mode` | Eco mode |
| `switch.mcz_silent_mode` | Silent mode |
| `switch.mcz_active_mode` | Active (thermostat) mode |
| `switch.mcz_chronostat` | Chronostat (timer) |

### Numbers
| Entity | Description |
|---|---|
| `number.mcz_power_level` | Power level 1–5 |
| `number.mcz_temperature_setpoint` | Room temperature target (°C) |
| `number.mcz_boiler_setpoint` | Boiler temperature target (°C) |
| `number.mcz_pellet_hopper_capacity` | Estimated hopper capacity (kg, disabled by default) |
| `number.mcz_pellet_refill_amount` | Default kg added per refill button press (disabled by default) |

### Selects
| Entity | Description |
|---|---|
| `select.mcz_fan_mode` | Fan mode (Off/1–5/Auto) |
| `select.mcz_ducted_fan_1` | Ducted fan 1 (disabled by default) |
| `select.mcz_ducted_fan_2` | Ducted fan 2 (disabled by default) |
| `select.mcz_profile` | Profile (Manual/Dynamic/Overnight/Comfort/Power) |
| `select.mcz_control_mode` | Control mode (Manual/Automatic) |

### Binary Sensors
| Entity | Description |
|---|---|
| `binary_sensor.mcz_stove_connected` | WebSocket link to the stove is up |
| `binary_sensor.mcz_stove_released` | Stove socket is released to the wall display (see handoff below) |
| `binary_sensor.mcz_stove_on` | True when stove flame is active |
| `binary_sensor.mcz_diagnostics_mode` | True when in diagnostics mode |
| `binary_sensor.mcz_pellet_hopper_empty` | True when hopper is flagged empty (refill needed) |

### Services
| Service | Description |
|---|---|
| `mcz_maestro.release_stove` | Close the HA WebSocket so the display can take over (`ws://192.168.120.1:81` allows one client only). Persists across HA restarts. |
| `mcz_maestro.resume_stove` | Reconnect the HA WebSocket after the display hands control back. |

## Pellet Tracking Model

The integration tracks pellets as a **mass balance in kg**, not rotations:

- Feeder RPM is integrated into rotations; rotations are converted to kg via a
  learned `kg_per_rotation` factor (seeded from a typical 15 kg bag).
- `kg_per_rotation` and `hopper_capacity_kg` are calibrated automatically from
  clean empty → refill → empty cycles (EWMA). Hopper capacity and refill amount
  are also exposed as (disabled-by-default) number entities for manual override;
  the learned feed rate is visible on `sensor.mcz_pellet_feed_per_rotation`.
- `button.mcz_refill_pellets` adds `pellet_refill_amount` kg (default 15) to the
  hopper. `mcz_maestro.refill_pellets` service accepts an explicit `kg` amount.
- While the hopper is flagged empty, feeder rotations are counted as *dry spin*
  and excluded from consumption (the worm wheel keeps turning on an empty auger).

### Empty detection

Two signals flag `binary_sensor.mcz_pellet_hopper_empty` and fire the
`mcz_maestro_pellet_empty` event (usable in automations):

1. **Fume starvation** — fume temperature stays >10 °C below its learned
   baseline *for the current feed-rate band* (worm-wheel RPM ÷ 25) for >10 min
   while RPM stays constant (±15%). Keying by feed rate rather than configured
   power level prevents eco/thermostat modulation — which lowers RPM and fume
   together — from looking like starvation. The downward baseline update is
   gated so starvation cannot poison the baseline.
2. **Flame errors** — error A01/A02 (ignition failed / no flame) persisting
   >2 min within 30 min of actual burning.

Detection latches until the next refill — or until `button.mcz_pellet_hopper_not_empty`
is pressed after a false positive, which reclassifies the dry-spin rotations
back into consumption and restores the hopper estimate. Example automation:

```yaml
automation:
  - alias: Pellet stove empty
    triggers:
      - platform: event
        event_type: mcz_maestro_pellet_empty
    actions:
      - action: notify.mobile_app_phone
        data:
          message: "Pellet stove hopper is empty — refill needed"
```

## Migrating from maestrogateway

Your existing HA automations using `switch.pelletstove_power`,
`number.pelletstove_power_level`, etc. will need entity IDs updated.
You can either:
- Rename entities in HA UI to match your old names, or
- Update automations to use the new entity IDs above.

The display's `display-livingroom.yaml` already references:
- `sensor.pelletstove_rpm_wormwheel_live` → `sensor.mcz_worm_wheel_rpm_live`
- `number.pelletstove_power_level` → `number.mcz_power_level`
- `switch.pelletstove_power` → `switch.mcz_power` (currently mapped to wrong entity in existing yaml)

## Direct-mode wall display (HA fallback)

The stove only allows **one WebSocket client at a time**. The wall display
(`display-livingroom.yaml` / `pelletstove/display.yaml`) can therefore take
over the stove socket when HA is unavailable:

1. The display's ESP32 joins the stove hotspot `MCZ-01AA48FACEFC94`
   (priority 75, static IP `192.168.120.102`; the test board uses `.101`).
   HA reaches it via `wlan1` at `192.168.120.100` — its native API keeps
   working, so HA entities stay live while the display owns the stove.
2. The `mcz_maestro` ESPHome component (`components/mcz_maestro`) connects
   to `ws://192.168.120.1:81` and exposes link modes `HA` / `DIRECT` /
   `OFFLINE` via `sensor.<display>_mcz_link_mode`.
3. The automation in `mcz_link_handoff.yaml` watches that sensor and calls
   `mcz_maestro.release_stove` / `resume_stove` so ownership transfers
   cleanly. Copy it into your HA `automations.yaml` (or recreate it in the
   UI). The display also calls these services itself via the HA REST API
   (`ha_api_*` options, needs a long-lived `ha_token` secret).
4. **HA has priority.** While the display sits on the stove subnet it polls
   the HA API every 5 s. Only after HA has been unreachable for 60 s does it
   enter DIRECT mode and take the stove socket; once HA is reachable again
   for 30 s it yields back and calls `resume_stove`. HA-side pellet tracking
   therefore keeps running whenever HA is alive — no statistics gaps.
5. In DIRECT mode the display talks to the stove directly (power, power
   level, setpoint, fan, control mode, eco) and mirrors telemetry locally;
   HA-side pellet tracking (hopper level, time remaining) freezes at its
   last values. When the display returns to HA mode, everything resumes.

Stove-AP quirks required in the display config: `network.enable_ipv6: false`
and `wifi.power_save_mode: "none"` — without them the link flaps.

## Notes

- The integration reconnects automatically if the WebSocket drops, except
  while `binary_sensor.mcz_stove_released` is on.
- Debug: `WS rx`/`WS tx` frame logging in `components/mcz_maestro` is at DEBUG
  level — raise the device log level temporarily if stove-link debugging is
  needed.
