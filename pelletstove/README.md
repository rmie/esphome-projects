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
| `number.mcz_fan_speed` | Fan speed 0–6 |

### Selects
| Entity | Description |
|---|---|
| `select.mcz_profile` | Profile (Manual/Dynamic/Overnight/Comfort/Power) |
| `select.mcz_control_mode` | Control mode (Manual/Automatic) |

### Binary Sensors
| Entity | Description |
|---|---|
| `binary_sensor.mcz_stove_on` | True when stove flame is active |
| `binary_sensor.mcz_diagnostics_mode` | True when in diagnostics mode |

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

## Notes

- The stove only allows **one WebSocket client at a time**. When this integration
  is connected, no other client (vendor app, maestrogateway) can connect simultaneously.
- The integration reconnects automatically if the WebSocket drops.
- In a future phase, the ESPHome display can be extended to switch WiFi to the stove's
  hotspot when HA is unreachable, talking the same protocol directly.
