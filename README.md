# EcoNet Grant Aerona - Home Assistant Integration

> [!CAUTION]
> **Work in progress -- use at your own risk.** This is an active development project built with AI-assisted coding (Cursor IDE). It is provided as-is with no warranty. The local integration includes controls that can write to a live heat pump controller, so incorrect use could affect your heating system. The optional EcoNET24 cloud connection is read-only and does not change heat pump settings.

A custom Home Assistant integration for monitoring and controlling a **Grant Aerona** heat pump via the **ecoNET** local REST API (ecoMAX360i controller).

This project was created to remotely manage a holiday home heat pump, allowing the owner to monitor what guests are doing with the heating and revert unwanted changes.

## Current Status

Released through GitHub Releases and installed through the Home Assistant **Marketplace** (built into Core 2026.11 and later; it replaced HACS, which older Core versions still use); see [CHANGELOG.md](CHANGELOG.md) for what changed in each version. Parameter mappings were checked manually against one controller. Each release is tested offline against real Home Assistant Core 2026.9.4 (the pinned test baseline) with a synthetic loopback controller, not against a real heat pump. The suite was also run once, by hand, against Core 2026.11.0 and passed (see [TESTING.md](TESTING.md)). See [TESTING.md](TESTING.md) for coverage and [RELEASE.md](RELEASE.md) for the release, update and rollback procedure.

## What Works

The integration currently creates local operational and diagnostic sensors, with **up to 8 additional optional EcoNET24 cloud performance sensors**, alongside **24 number entities**, **21 select entities**, and **1 button entity**. The cloud sensors appear when valid EcoNET24 credentials are configured.

### Operational Sensors (13, polled every 5 minutes from `regParams`)

| Entity | Source | Description |
|---|---|---|
| Outdoor Temperature | `curr.GrantOutdoorTemp` / `curr.AxenOutdoorTemp` | Outdoor air temperature from the heat pump |
| Flow Temperature | `curr.GrantOutgoingTemp` / `curr.AxenOutgoingTemp` | Water flow temperature |
| Return Temperature | `curr.GrantReturnTemp` / `curr.AxenReturnTemp` | Water return temperature |
| HW Temperature | `curr.TempCWU` | Hot-water tank temperature |
| CH Thermostat | `curr.Circuit1thermostat` | Central-heating room thermostat reading |
| Weather Temperature | `curr.TempWthr` | Weather-compensation sensor |
| Buffer Temp (Lower) | `curr.TempBuforDown` | Lower buffer-tank temperature |
| Heat Exchanger Temp | `curr.TempClutch` | Heat-exchanger/clutch temperature |
| Heat Source Preset Temp | `curr.HeatSourceCalcPresetTemp` | Calculated target flow temperature |
| Compressor Frequency | `curr.GrantCompressorFreq` / `curr.AxenCompressorFreq` | Compressor operating frequency (Hz) |
| Pump Speed | `curr.GrantPumpSpeed` / `curr.AxenUpperPump` | Main circulation-pump speed (rpm) |
| Fan Speed | `tilesParams[3]` | Outdoor-unit fan speed (rpm) |
| Thermostat Demand | `schemaParams.reakcja_termostat1` | Heating / No Demand status |

Nine additional diagnostic sensors report the last sensor poll, last settings check, settings version, SQLite database size, safe-mode state, Remote Menu state, changes detected in the last 24 hours, the last Default snapshot, and the integration version actually running.

### Sensor and Parameter Fixes

The integration includes corrections and additional parameter mappings for Grant controllers:

- Added alternative AXEN sensor identifiers for outdoor temperature, flow temperature, return temperature, compressor frequency and pump speed.
- Renamed the `SystemDemand` tile sensor to **Thermostat Demand** for clearer identification.
- Corrected the automatic operating mode option mapping.
- Added backward compatibility for the **Heat Pump Mode** selector:
  - Newer AXEN-based controllers expose the `AxenWorkState` parameter.
  - Older Grant controllers may expose the equivalent `GrantWorkState` parameter.
  - The integration identifies the available parameter by name and uses the controller-reported parameter index and name when reading and writing.
  - Both parameter names map to the same Home Assistant entity and the same Off, On and Schedule options.
  - The integration does not assume that older controllers use the newer controller's parameter index. If a unique matching parameter cannot be found, it fails safely rather than guessing.
- Added `AXENREGISTER72`, `AXENREGISTER1238` and `AXENREGISTER64` to the volatile parameter exclusions to prevent unnecessary change detection and history entries.
- Updated the `Circuit1thermostat` sensor to treat the controller value `999` as unavailable rather than displaying it as a valid reading.

### Change Notification Improvements

- Excluded `AXENREGISTER2101RW` and `AXENREGISTER2103RW` from general external-change notifications to reduce unnecessary alerts.
- Both parameters remain monitored by the integration and continue to generate Home Assistant events and audit records.
- These exclusions affect only general persistent and push notifications. They do not disable change detection or alter auto-revert behaviour.

### Cloud Performance Sensors (8, optional)

These sensors use a separate authenticated connection to the EcoNET24 cloud service. They provide additional energy and performance readings that are not available through the local operational sensor endpoint.

Cloud sensors are polled every **5 minutes**.

| Sensor | ecoNET24 Parameter | Unit | Description |
|---|---|---|---|
| Total DHW Energy Consumption | `52` | kWh | Total reported energy consumption for domestic hot water |
| Total CH Energy Consumption | `53` | kWh | Total reported energy consumption for central heating |
| Total DHW Heating Power | `55` | kW | DHW heating power value reported by ecoNET24 |
| Total CH Heating Power | `56` | kW | Central-heating power value reported by ecoNET24 |
| Electrical Power | `58` | W | Reported electrical power |
| Heating Power | `59` | W | Reported heating output power |
| COP | `5B` | — | Coefficient of Performance |
| SCOP | `5C` | — | Seasonal Coefficient of Performance |

Energy values are scaled from the raw cloud API response into kWh. COP and SCOP values are scaled to their displayed decimal values.

These sensors are created only when both EcoNET24 credentials are configured. They share the existing heat pump device in Home Assistant but use a separate cloud coordinator and connection.

The cloud connection is **read-only** and does not send commands or modify heat pump settings.

### Writable Number Entities (24, from `editParams`)

| Entity | Param Index | Range |
|---|---:|---:|
| CH Day Temp | 238 | 10-35 °C |
| CH Night Temp | 239 | 10-35 °C |
| CH Base Temp | 261 | 25-60 °C |
| CH Hysteresis | 240 | 0-5 °C |
| CH Curve | 273 | 0-4 |
| CH Curve Shift | 275 | -20 to 20 °C |
| CH Boost Time | 1521 | 0-180 min |
| HW Set Point | 103 | 20-55 °C |
| HW Hysteresis | 104 | 0-10 °C |
| HW Extend Work | 113 | 0-30 min |
| HW Correction Temp | 481 | 0-20 °C |
| Panel Temp Correction | 10413 | -5 to 5 °C |
| Summer Threshold | 702 | 20-30 °C |
| Winter Threshold | 703 | 0-20 °C |
| Heating Temp Correction | 1402 | 0-20 °C |
| Cooling Setpoint Adj | 1054 | 1-10 °C |
| HW Pump Start Temp | 433 | 20-60 °C |
| Crit Temp Ignore | 1533 | 0-10 min |
| HW Recirc Run Time | 434 | 1-120 s |
| HW Recirc Pause | 435 | 1-100 min |
| Outside Temp Start Heater | 144 | -20 to 20 °C |
| Outside Temp Force Heater | 145 | -20 to 20 °C |
| HW Heater Delay | 146 | 0-240 min |
| Backup Heater Delay | 147 | 0-240 min |

### Writable Select Entities (7, from `editParams`)

| Entity | Param Index | Options |
|---|---:|---|
| Work Mode | 162 | Summer, Winter, Auto |
| CH Operation Mode | 236 | Off, Day, Night, Schedule |
| HW Work Mode | 119 | Off, On, Schedule |
| HW Boost | 115 | Off, On |
| Heat Pump Mode | Dynamic (controller-reported) | Off, On, Schedule |
| Hydraulic Scheme | 19 | Direct, Buffer, Low Loss Header |
| CH Circuit Type | 269 | Radiators, Fan Coil |

### Bitmask Select Entities (14, from `editParams`)

These read and modify one bit within a larger settings value. The integration writes the complete resulting bitmask by API parameter name.

| Entity | Settings Param | Bit Mask | Options |
|---|---|---:|---|
| HW Specify Priority | 101 (`HDWSETTINGS`) | 16 | Yes / No |
| Ext Temp Sensor | 69 (`TempSettings`) | 1 | Yes / No |
| Temp Sensor Source | 69 (`TempSettings`) | 2 | Heat Pump / ecoMulti |
| Cooling Support | 485 (`HeatingCooling`) | 1 | Yes / No |
| Heat Pump Lock | 462 (`HeatSourceAllowWorkSett`) | 1 | Yes / No |
| HW Support | 101 (`HDWSETTINGS`) | 1 | Yes / No |
| Off Circuits on HW | 101 (`HDWSETTINGS`) | 4096 | Yes / No |
| HW Recirc Support | 431 (`CirculationSettings`) | 1 | Yes / No |
| HW Start From Temp | 431 (`CirculationSettings`) | 2 | Yes / No |
| CH Pump Blockade | 231 (`Circuit1Settings`) | 1024 | Yes / No |
| Backup Htr in Defrost | 143 (`heatersSett`) | 16 | Yes / No |
| CH Regulation Method | 231 (`Circuit1Settings`) | 2048 | Weather / Fixed |
| Backup Heater | 143 (`heatersSett`) | 1 | Yes / No |
| HW Heater | 143 (`heatersSett`) | 2 | Yes / No |

### Other Features

- **Safe Mode**: All write operations are blocked by default and previewed in persistent notifications. Disable Safe Mode in integration options only when ready to write to the controller.
- **Change Detection**: Monitors both `editParams` and `sysParams`, filters volatile values, and uses version counters from `regParams` to trigger an immediate settings refresh. It fires `econet_grant_setting_changed`, `econet_grant_urgent_change`, and `econet_grant_sys_param_changed` events. Persistent and optional push notifications are enabled by default.
- **History and Audit**: A bundled SQLite database records live readings, settings history, system snapshots, and a source-tagged change log. Retention for the first three defaults to 10 years, is configurable from 30 days to 20 years, and is enforced when the integration is set up or reloaded. Change-log audit entries and named JSON backup snapshots are currently retained indefinitely.
- **Auto-revert (opt-in, off by default)**: Puts protected settings changed outside Home Assistant back to the Default snapshot. See [Optional: Auto-revert unexpected changes](#optional-auto-revert-unexpected-changes).
- **Backup & Restore**: Services create named JSON snapshots and restore changed editable parameters. Safe Mode previews a restore without writing. Home Assistant also exposes a Restore Default Settings button; dashboard cards call both services.
- **Dashboard YAML**: The Lovelace dashboard uses Mushroom Cards and Mini Graph Card. Its single canonical copy is `custom_components/econet_grant/extras/econet_grant_dashboard.yaml`, where the Marketplace (or HACS on older Core) installs it and manual installers can also access it.
- **Optional Grafana support**: Example InfluxDB and Grafana configuration is included for users who want Grafana dashboards. It is not required for the integration, change detection, SQLite audit history, or Home Assistant history.

## Architecture

```
Home Assistant Server
  └── custom_components/econet_grant/
        ├── Fast coordinator (5 min)  ──GET──>  http://<econet_ip>/econet/regParams
        │     └── Operational sensors, version counters, SQLite readings
        ├── Slow coordinator (default 5 min, configurable) ──GET──> http://<econet_ip>/econet/editParams + sysParams
        │     └── Settings data for number/select entities, change detection, SQLite history/audit
        ├── Cloud coordinator (5 min) ──HTTPS──> EcoNET24 cloud API
        │     └── Eight optional performance sensors: energy, power, COP and SCOP
        └── Write operations          ──GET──>  http://<econet_ip>/econet/newParam?newParamName=...&newParamValue=...
              └── Sets parameters by name; `rm*` endpoints are not supported by this controller
```

The ecoNET device exposes a local REST API with Basic Authentication. A bare host/IP defaults to local HTTP; an explicitly supplied `https://` URL is also accepted. Requests are serialised with a minimum one-second gap to avoid overwhelming the controller.

The SQLite database and optional InfluxDB database serve different consumers. SQLite is the integration's internal raw-history and audit store at `<HA config>/econet_grant.db`; named backup snapshots are stored separately under `<HA config>/econet_grant_snapshots/`. Currently only database size and recent-change count are exposed in Home Assistant. InfluxDB receives Home Assistant entity states and exists to support Grafana and flexible time-series queries. If Grafana is not required, do not install InfluxDB: Home Assistant's recorder plus the integration's SQLite database are sufficient.

---

## Installation Guide

Step-by-step instructions for installing the integration on a clean Home Assistant OS (HAOS) instance. Tested against HAOS on a virtual machine; the same steps apply to any HAOS installation (Raspberry Pi, NUC, VM, etc.).

**Estimated time:** 25--35 minutes end-to-end.

> **UI terminology:** From HA Core 2026.x, "Add-ons" has been renamed to "Apps" in the Settings menu. This guide uses the current path **Settings > Apps > Install app**. If you're on an older HA version (pre-2026), the equivalent path is **Settings > Add-ons > Add-on Store**.

### Contents

1. [Before You Start](#1-before-you-start)
2. [Marketplace (formerly HACS)](#2-marketplace-formerly-hacs)
3. [Optional: Install & Configure InfluxDB](#3-optional-install--configure-influxdb)
4. [Install the Integration via the Marketplace](#4-install-the-integration-via-the-marketplace)
5. [Alternative: Manual Installation](#4-alt-manual-installation)
6. [Configure the Integration](#5-configure-the-integration)
7. [Understand Safe Mode](#6-understand-safe-mode)
8. [Dashboard Setup](#7-dashboard-setup)
9. [Take a Baseline Backup](#8-take-a-baseline-backup)
10. [Create Helpers](#9-create-helpers)
11. [Install Automations](#10-install-automations)
12. [Optional: Grafana](#11-optional-grafana)
13. [Verification Checklist](#12-verification-checklist)
14. [Troubleshooting](#13-troubleshooting)

---

### 1. Before You Start

#### What you need

| Item | Details |
|------|---------|
| **Home Assistant Core** | Minimum 2026.9.4. The offline test suite runs in CI on Core 2026.10.4 (the newest its test harness supports) and has also passed on 2026.9.4 and, by hand, on 2026.11.1. Production runs Core 2026.11 (owner-reported); the suite tests Core in Python and does not exercise HAOS. See [support evidence](RELEASE.md#home-assistant-support-evidence). |
| **ecoNET device** | ecoNET300 module on the same LAN as your HA instance |
| **ecoNET local credentials** | The username and password for the device's local REST API (not your econet24.com cloud account) |
| **ecoNET IP address** | The local IP of the ecoNET300 module (check your router's DHCP table or the vendor app) |

#### Network requirements

The integration communicates over HTTP on the local network. Make sure your HA instance can reach the ecoNET device's IP on port 80:

```
HA  ──HTTP:80──>  ecoNET300  ──>  ecoMAX360i controller  ──>  Grant Aerona heat pump
```

If your HA VM is on a different VLAN or subnet, ensure there is a route and no firewall blocking port 80 between them.

> **Tip:** Test connectivity from HA before installing. Go to **Settings > Apps > Install app** and install **Terminal & SSH** (if not already installed), then open a terminal and run:
> ```bash
> curl -u username:password http://<econet_ip>/econet/regParams
> ```
> You should get a JSON response with temperature readings. If this fails, fix the network before proceeding.

---

### 2. Marketplace (formerly HACS)

**Home Assistant Core 2026.11 or later:** nothing to install. HACS is now built in as the **Marketplace**, under **Settings > Marketplace**. If you used HACS before, Home Assistant migrated it on the first start after updating and your installed projects keep their updates. Skip to [Step 3](#3-optional-install--configure-influxdb).

You need a GitHub connection only to add a custom repository (Step 4). The first time you open the Marketplace you must accept its notice before you can install or update anything. Everything in it is community-made and not reviewed by the Home Assistant project.

**Home Assistant Core 2026.9.4 to 2026.10 (older):** the Marketplace does not exist yet, so install HACS the old way:

1. Go to **Settings > Apps > Install app**, install and start the **Terminal & SSH** app
2. In its terminal run `wget -O - https://get.hacs.xyz | bash -`
3. Restart Home Assistant: **Settings > System > Restart**
4. Go to **Settings > Devices & Services > Add Integration**, search for **HACS** and complete the setup (a GitHub account is needed to authorise)

Do not run the HACS installer on Core 2026.11 or later; it no longer works there.

> **References:** [Marketplace documentation](https://www.home-assistant.io/integrations/marketplace/) · [HACS documentation](https://hacs.xyz/docs/use/) (older Core only)

---

### 3. Optional: Install & Configure InfluxDB

InfluxDB is needed only for the supplied Grafana dashboards or other InfluxQL time-series queries. It is **not** required for the integration, notifications, backup/restore, Home Assistant history, or the integration's SQLite history and audit log. If you do not intend to use Grafana, skip directly to [Step 4](#4-install-the-integration-via-hacs).

Installing InfluxDB before the integration captures entity-state history from the first poll. Installing it later is also supported, but InfluxDB cannot reconstruct entity states from before it was configured.

#### 3a. Install the InfluxDB app

1. Go to **Settings > Apps > Install app**
2. Search for **InfluxDB** and install it
3. Start the app and open the web UI (Chronograf)

These examples target **InfluxDB 1.x** with Chronograf as the web interface. Check the installed app's version; the examples are not Flux/InfluxDB 2.x configuration. A default `_internal` database and pre-created users (`chronograf`, `kapacitor`) are normal for this setup.

#### 3b. Create the database and user

You need to create a dedicated database and a user for Home Assistant. In the Chronograf web UI:

1. Click **InfluxDB Admin** in the left sidebar
2. On the **Databases** tab, click **Create Database**
3. Enter `econet_grant` as the name and press Enter
4. Choose a retention policy appropriate to your disk space and history needs. The example queries use the database's default retention policy.
5. Switch to the **Users** tab and click **Create User**
6. Enter username `homeassistant` and a password of your choice, then click **Create**
7. Grant **WRITE** and **READ** on `econet_grant` only, not global admin. Enable InfluxDB authentication if not already enabled; database grants do not protect a server with authentication disabled. Create a separate Grafana user with **READ only** on `econet_grant` (Step 11).

You're now finished with the InfluxDB / Chronograf UI. The remaining steps are done in the Home Assistant config files.

#### 3c. Add the InfluxDB integration via the UI

Use the current Home Assistant InfluxDB UI for connection settings; keep only filtering and schema options in YAML as below. See the [Home Assistant InfluxDB documentation](https://www.home-assistant.io/integrations/influxdb/) for version-specific setup.

1. Go to **Settings > Devices & Services**
2. Click **Add Integration** (bottom right)
3. Search for **InfluxDB** and select it
4. Choose **InfluxDB 1.x** (this matches the HA InfluxDB app)
5. Enter the connection details:

| Field | Value |
|-------|-------|
| **Host** | `<INFLUXDB_HOST>` reachable from HA; use the hostname shown by your installed app |
| **Port** | `<INFLUXDB_PORT>` (normally `8086` for InfluxDB 1.x) |
| **Database** | `econet_grant` |
| **Username** | `homeassistant` |
| **Password** | the password you chose in Step 3b |

6. Click **Submit**

#### 3d. Add entity filtering to configuration.yaml

The UI handles the connection, but entity filtering is still configured in YAML. Add the following to `/homeassistant/configuration.yaml`:

```yaml
influxdb:
  max_retries: 3
  measurement_attr: unit_of_measurement
  default_measurement: state
  include:
    entity_globs:
      - sensor.grant_aerona_heat_pump_*
      - number.grant_aerona_heat_pump_*
      - select.grant_aerona_heat_pump_*
```

Do not duplicate UI-managed connection credentials in this snippet. Merge into any existing `influxdb:` section, rather than creating a second one. Adjust the globs if your device or entity IDs were renamed; they filter full HA IDs. Do not add a measurement override unless you also change the Grafana queries.

Before restarting, verify your YAML is valid: go to **Developer Tools > YAML** (tab) and click **Check Configuration**. If it reports "Configuration will not prevent Home Assistant from starting", you're good to proceed. If it shows errors, fix them in `configuration.yaml` before continuing.

#### 3e. Restart Home Assistant

**Settings > System > Restart**

With a working connection and matching filters, subsequent HA entity-state events are exported. Confirm data arrives using Step 11; unchanged states need not produce a point on every poll. This does not query or backfill the integration's SQLite database.

---

### 4. Install the Integration via the Marketplace

On Core 2026.11 or later:

1. Go to **Settings > Marketplace** and accept the community-content notice if it appears
2. Select **Add from link** (top right). The first time, the Marketplace asks you to connect GitHub: select **Continue**, open the link it shows, enter the code and approve. This only reads public information
3. Under **GitHub link** enter `mac-wifi/Grant_Aerona_ecoNET_HomeAssistant_Tool` (or the full `https://github.com/...` URL) and select **Add**. If it asks for a type, choose **Integration**
4. Open the **EcoNet Grant Aerona** repository, select **Install**, check the version shown, and confirm. The integration's setup page opens straight away when Home Assistant can load it; if you close it, add the integration later under **Settings > Devices & services**. If a repair says a restart is needed, restart from the repair or via **Settings > System > Restart**

After installation the integration files are at `custom_components/econet_grant/`. Continue with [Step 5](#5-configure-the-integration).

**Updates and earlier versions:** the Marketplace creates an update entity for the repository, so updates appear under **Settings > Updates** next to Home Assistant's own. It offers stable releases by default, so keep publishing a GitHub Release for each version (a manifest bump or Git tag alone is not a release). After an update, restart Home Assistant (a repair offers to do it). To install a different version, open the repository page, use the three-dot menu > **Install another version**, and restart. The Marketplace advises restoring a backup rather than using this to go back after an update. To receive pre-releases, turn on the repository's **Pre-release** switch (its entity is disabled by default; enable it first on the Marketplace device page). This integration adds no update entity of its own and enables no automatic update. See the [release/update and rollback procedure](RELEASE.md#updating-an-installation) before changing versions.

On older Core (2026.9.4 to 2026.10) with HACS: open **HACS** in the sidebar, three-dot menu > **Custom repositories**, add the same repository with category **Integration**, then **Download** and restart. Updates use **Update information** and **Redownload** > **Need a different version?**.

The Marketplace steps follow the [Marketplace documentation](https://www.home-assistant.io/integrations/marketplace/); live update detection and the version selector for this repository remain owner validation after publication.

---

### 4-ALT. Manual Installation

Use this method if you prefer not to use the Marketplace, or for quick testing.

1. Prefer downloading the source archive of the explicitly chosen release from the repository's Releases page once releases exist. Until then, a clone uses development/default-branch content, not a tested release:
   ```bash
   git clone https://github.com/mac-wifi/Grant_Aerona_ecoNET_HomeAssistant_Tool.git
   ```
2. Back up your existing installation. Copy the complete `custom_components/econet_grant/` folder (including `extras/`) from the chosen source into your HA config directory, replacing the old integration directory rather than overlaying stale files:
   ```
   /homeassistant/custom_components/econet_grant/
   ```
   You can use the **Samba** or **SSH** apps to transfer files, or the **File Editor** app to create the directory structure.
3. **Restart Home Assistant:** Settings > System > Restart

---

### 5. Configure the Integration

1. Go to **Settings > Devices & Services**
2. Click **Add Integration** (bottom right)
3. Search for **EcoNet Grant Aerona**
4. Enter the connection details:
   - **Host:** the ecoNET device's local IP address (e.g. `192.168.1.50`)
   - **Username:** local device username
   - **Password:** local device password
5. Click **Submit**

If the connection succeeds, you'll see a new device called **Grant Aerona Heat Pump** with all the sensor, number, select, and button entities.

> **Note:** These are the local device credentials, not your econet24.com cloud account.

#### Optional: EcoNET24 Cloud Performance Sensors

The integration can optionally connect to the EcoNET24 cloud service to retrieve additional heat pump performance and energy readings.

To enable these sensors:

1. Go to **Settings > Devices & Services**.
2. Open **EcoNet Grant Aerona**.
3. Select **Configure**.
4. Enter your EcoNET24 account username and password in the cloud credential fields.
5. Save the options.

These are the credentials used to sign in to the EcoNET24 online service, not the local ecoNET controller credentials.

Both cloud credentials must be supplied for the cloud connection to be enabled. Leaving them blank keeps the integration operating with its local data source only.

The cloud connection is **read-only**. It retrieves performance data and does not send commands or change heat pump settings.

Cloud polling runs independently at five-minute intervals. If the cloud service is unavailable or authentication fails, cloud sensor updates may fail, but the local controller integration continues to operate independently.

If you set up InfluxDB in Step 3, data will start flowing into the `econet_grant` database within seconds of the first sensor poll.

#### Settings polling interval

Under **Settings > Devices & Services > EcoNet Grant Aerona > Configure**, set
**Settings polling interval (minutes)** to a whole number from **5 to 1440**.
The default remains **5 minutes**, including for existing installations with no
saved interval. Use **60** for hourly polling or **1440** for daily polling of
`editParams` and `sysParams`. Shorter intervals catch changes that do not increment
version counters sooner, but increase device load; polling faster than five
minutes is not supported.

`regParams` still polls every five minutes. Changes in `settingsVer`,
`editableParamsVer`, or `schedulesVer` still request an early settings refresh,
regardless of the chosen interval. Saving options reloads the integration to apply
the interval without restarting Home Assistant; this also resets the in-memory
change-detection baseline. It does not write settings to the heat pump.

#### Optional: individual manual Revert notifications

In integration **Configure** options, leave **Phone for Revert buttons and outage alerts** blank
to keep the existing notify-only behaviour. To opt in, enable **Push notifications
for setting changes** and enter one Companion App service name such as
`mobile_app_your_phone`, without the `notify.` prefix. Find the actual service
under **Developer Tools > Actions**. The same phone also receives the outage
alerts described under "Changing the controller's address or login later";
leaving the field blank turns those off too. Saving options reloads the integration and
invalidates any outstanding Revert buttons.

Eligible external changes receive an additional mobile notification showing the
API parameter name and old/new values, with an individual **Revert** button. The
existing persistent change alert remains available even if the target is missing
or mobile delivery fails; ordinary push alerts may also appear. Detection alone
never writes. Safe Mode still blocks Revert, even after a deliberate tap.

Each button is single-use, expires after 15 minutes, and belongs to that loaded
integration entry. At most 32 actions are retained in memory; older actions can
be evicted. Changed settings, reloads, unloads and restarts invalidate actions.
Unknown, read-only, volatile and bitmask parameters are not offered. Before a
write, the integration fetches fresh settings and checks identity, value and
editable bounds; a concurrent settings poll can conservatively cancel the action.
The controller has no atomic compare-and-set: a change after that check cannot
be ruled out.

One authorised tap starts one bounded operation, not necessarily one HTTP
request. Existing transport handling may resend the **same parameter/value**
after a timeout, up to **five total attempts** (initial plus at most four retries).
Requests remain serialised with at least one second after the preceding request
completes, including timeouts. A response stops timeout retries; explicit errors
and response mismatches are not retried. Duplicate taps cannot start another
operation. There is no scheduled retry or Revert All. Automatic putting-back is
the separate, opt-in Auto-revert option below.

Only an API-acknowledged success is logged with `source=revert`; this is not
physical-state confirmation. After an unconfirmed/failed operation, check the
controller before trying again: a timed-out request might have been applied.
The next settings poll shows the observed state. An exact match to the authorised
Revert transition is attributed to that action without a false guest-change alert,
including when the write was applied but its response was lost. This tracking is
separate from Restore's self-write markers and preserves later genuine-change
alerts; deferred Restore issue #11 is unchanged. Identical-target guest activity
before observation remains ambiguous. Local HA/emulator tests cover this path,
not real phone delivery or heat-pump behaviour.

#### Optional: Auto-revert unexpected changes

Off by default. When switched on in **Configure** (**Auto-revert unexpected
changes**), protected settings changed outside Home Assistant (EcoNet app,
control panel, guests) are put back to the **Default snapshot**:

- The reference is the Default snapshot. Pressing **Take Default Snapshot** is
  how you say "this is now correct". Without a usable Default snapshot you get a
  warning and nothing is protected.
- **Changes made in Home Assistant stay**, also after a restart, until the next
  Default snapshot. Changes made anywhere else are put back: the integration
  cannot tell the EcoNet app from a guest.
- Protected: every setting this integration offers as a number, select or
  bitmask, including Work Mode and both season thresholds. Never protected:
  CH Day Temp, HW Boost (a one-shot trigger), volatile values and settings the
  integration does not expose. Only the labelled bits of a bitmask are put back.
- With **Safe Mode on**, nothing is written: you get a notification saying what
  would have been put back. With Safe Mode off, a change is put back at the next
  settings poll, with a notification and a `source=auto_revert` audit entry.
- For 5 minutes after the integration loads (restart, reload, saving options)
  nothing is put back; you get one list of what will be.
- Each change is tried once. A refused or unanswered request is reported and not
  retried for that change. A value the integration does not recognise is left
  alone. A setting put back 3 times within an hour is left alone and reported.
  If the controller's current limits do not allow the snapshot value (for
  example Winter Threshold while Summer Threshold is lower), nothing is sent and
  you are told why.
- The **Auto-revert** diagnostic sensor shows On/Off; its attributes show what it
  is doing (`effect`), the snapshot date, how many settings are protected and
  why any are not.

**Before working in the EcoNet app:** 1. switch Auto-revert off; 2. make the
changes; 3. press **Take Default Snapshot**; 4. switch Auto-revert on. Skipping
step 3 means the changes are put back after the 5-minute grace period. Turning
Safe Mode off with Auto-revert on likewise starts putting back anything that
already differs from the snapshot.

Limits: a wrong value is live until the next settings poll (up to about 5
minutes). The read before a write is not atomic with another writer, and a
request already sent cannot be recalled. If the controller itself changes a
protected setting, it and Auto-revert fight until the hourly limit stops it. A
Default snapshot taken while someone else's change is in place makes that change
the reference.

#### What gets created

After successful configuration, you'll have entities with the prefix `grant_aerona_heat_pump_`:

- **22 sensors** -- 13 operational readings and 9 diagnostic/status sensors (including **Integration Version**, the version actually running)
- **24 number entities** -- writable setpoints, thresholds, timers and correction values
- **21 select entities** -- 7 mode/type selectors and 14 bitmask controls
- **1 button entity** -- Restore Default Settings
- **2 services** -- named settings backup and restore

Go to **Settings > Devices & Services > EcoNet Grant Aerona** to see the full list.

#### Changing the controller's address or login later

If the ecoNET module gets a new IP address, or its username or password changes, go to **Settings > Devices & services > EcoNet Grant Aerona > ⋮ > Reconfigure** and enter the new details. Leave the password blank to keep the current one. Entities, entity IDs, history, options and snapshots are kept, and (once the integration has connected at least once) the new address must answer as the same controller.

Other ways in:

- If the controller rejects the saved login, Home Assistant shows a **Re-authenticate** prompt; enter the current username and password.
- If the controller has been unreachable for 10 minutes, **Settings > Repairs** shows a **Fix** button where you can enter the new address or login.
- On the dashboard's **Admin** tab, the **Connection** card shows the saved address and has buttons that open the integration page and Repairs.
- **Phone alerts while it's down:** if a phone is set in **Configure > Phone for Revert buttons and outage alerts** (a `mobile_app_…` name), that phone gets a **time-sensitive** alert once the controller has been unreachable for 10 minutes, and again about every hour while it stays down (each reminder can be a few minutes late, because it is sent from a failed poll). Time-sensitive alerts get through Focus modes but stay silent when the phone is muted. On an iPhone with the Home Assistant app's Live Activities switched on (iOS 17.2+; a beta feature, see Companion app **Settings > Live Activities**; minimum app version: owner to confirm), a lock-screen card also shows how long it has been down. iOS removes a Live Activity after several hours, which is why the hourly alerts continue. When the controller answers again, the card is removed and the last alert is replaced by a "back online" message, also after a Home Assistant restart during the outage. This works without **Push notifications for setting changes**. It cannot warn you if Home Assistant itself, or its internet connection, is down.

To stop the address changing again, give the module a DHCP reservation (a fixed address) in your router. Some routers (for example Starlink) can't do reservations, which is why the automatic follow below exists.

**Automatic address follow (DHCP discovery)**

- **What it does:** once it has connected, the integration learns the module's MAC address. If the router gives the module a new IP, Home Assistant notices (straight away from the module's DHCP request, or within about an hour from its network scan). The integration checks the saved login and the controller ID at the new address, switches to it, and posts a notification. It never changes any heat-pump setting. It only moves when the old address has stopped answering, and it never sends the login to a new address while the controller still answers at the old one.
- **If the module isn't ready yet:** a module that has just restarted can ask for its new address before its web server is up, so the first attempt to switch can fail. The integration keeps trying: after every failed poll (every 5 minutes, and on each setup retry if Home Assistant restarted meanwhile) it tries the saved address again and, if that still fails, tries the address where Home Assistant last saw the module's MAC. It switches as soon as the login and controller ID check out there. After a Home Assistant restart, it can only find the new address once Home Assistant has seen the module on the network again: from the scan it runs at startup and then hourly, or from the module's next DHCP request.
- **Requirements:** Home Assistant's DHCP discovery (on by default with `default_config`), and Home Assistant and the module on the same network/subnet.
- **When it won't work:** different subnets or VLANs, or an address saved as a DNS name. Use Reconfigure or the Repairs **Fix** button as before.
- **How to check it's active:** the **Grant Aerona Heat Pump** device page shows a MAC address.

---

### 6. Understand Safe Mode

The integration starts in **Safe Mode** by default. This means:

- All write operations (changing setpoints, modes, etc.) are **blocked**
- When you attempt a write, a persistent notification appears showing what *would* have been sent
- No data is actually written to the controller

This lets you verify the integration is reading correctly before you allow it to write.

**To disable Safe Mode** (when you're ready to write):
1. Go to **Settings > Devices & Services**
2. Click **Configure** on the EcoNet Grant Aerona entry
3. Uncheck **Safe mode (require approval for writes)**
4. Click **Submit**

> **Recommendation:** Leave Safe Mode enabled for initial testing. Check that all sensor values match what you see in the ecoNET vendor app. Only disable it when you're confident the readings are correct.

---

### 7. Dashboard Setup

The integration includes an owner-tested Lovelace dashboard with 6 tabs: Favourites, Circuit 1, Hot Water, System, Guest, and Admin. It uses two custom frontend cards. The Guest tab is an explanatory note only; it has no helper controls or automated checkout/restore actions. Deploy it if you want the supplied UI and its snapshot controls.

> **Updating from an older version:** the 0.9.0 dashboard adds a **Connection** card to the Admin tab. Recopy the dashboard file (Step 7b) to get it.

> **Entity ID compatibility:** This dashboard preserves the IDs from the owner's existing installation, including `heating_*` and `dhw_*` IDs, rather than assuming fresh-install CH/HW IDs. Home Assistant keeps existing entity IDs when names change, including the 2026.11 naming redesign, which only changes the names shown (a card without its own name now shows the device name followed by the entity name; set a name on the card to shorten it). On both fresh and upgraded installations, compare the actual IDs under **Settings > Devices & Services > EcoNet Grant Aerona > Device** and adjust your dashboard copy before deployment. Do not rename live entities just to fit the example.

#### 7a. Install required frontend cards

The dashboard uses two custom card libraries. Install both from the Marketplace (Core 2026.11 or later):

1. Go to **Settings > Marketplace**
2. Use **Search** (or **Filters** to show dashboard content) to find **Mushroom** and select **Install**
3. Do the same for **Mini Graph Card**
4. **Reload the browser** (or hard refresh with Ctrl+Shift+R). The Marketplace adds them as dashboard resources under `/local/community/` automatically. Only if you manage dashboard resources in YAML, add the resource that the install dialog shows (if you migrated from HACS with YAML resources, a repair also reminds you to change old `/hacsfiles/` paths)

On older Core, install the same two cards from HACS > **Frontend** instead. Cards already installed through HACS carry over to the Marketplace on update.

#### 7b. Copy the dashboard file

The canonical YAML ships inside the integration package, not as a separate dashboard repository. If you installed via the Marketplace (or HACS), the dashboard file is already on your system at:

```
/homeassistant/custom_components/econet_grant/extras/econet_grant_dashboard.yaml
```

Copy it into `/dashboards/` relative to your HA configuration directory (lowercase **d**, as used in the example below). Here `/homeassistant` means the directory containing `configuration.yaml`; some terminal apps expose that same directory as `/config`. Substitute your actual config directory in both paths below; do not create `/dashboards` at the operating-system root. Back up any existing destination before copying. Open the **Terminal & SSH** app and run:

```bash
mkdir -p /homeassistant/dashboards
cp /homeassistant/custom_components/econet_grant/extras/econet_grant_dashboard.yaml \
   /homeassistant/dashboards/econet_grant_dashboard.yaml
```

> **Alternative:** If you prefer, use the **File Editor** app or **Samba** share to copy the file manually. The source and destination paths are shown above.

> **Manual installation?** If you cloned the repo instead of using the Marketplace, use `custom_components/econet_grant/extras/econet_grant_dashboard.yaml` from the clone and copy it to `/homeassistant/dashboards/`.

#### 7c. Register the dashboard

Merge the following into your `/homeassistant/configuration.yaml`. Do not replace existing configuration keys or create duplicate `lovelace:` or `dashboards:` keys. Preserve your existing Lovelace mode, resources and other dashboards; add only `econet-grant:` under an existing `dashboards:`, or create the missing mappings. If that dashboard key already exists, update its entry rather than adding another. The filename is relative to the HA configuration directory and must match the copy destination exactly:

```yaml
lovelace:
  dashboards:
    econet-grant:
      mode: yaml
      title: Grant Aerona Heat Pump
      icon: mdi:heat-pump-outline
      show_in_sidebar: true
      filename: dashboards/econet_grant_dashboard.yaml
```

> If you use `lovelace: !include ...` or a separate dashboards include, merge the corresponding mapping into that included file instead of replacing the include.

#### 7d. Check configuration

Before restarting, verify your YAML is valid:

1. Go to **Developer Tools** (in the sidebar) > **YAML** tab
2. Click **Check Configuration**
3. If you see *"Configuration will not prevent Home Assistant from starting"*, you're good to proceed
4. If errors are reported, fix the `configuration.yaml` edits from step 7c before continuing

#### 7e. Restart and verify

1. **Restart Home Assistant:** Settings > System > Restart
2. The **Grant Aerona Heat Pump** dashboard will appear in the sidebar
3. Open it and verify the Favourites tab shows Mushroom cards with live readings and a temperature history graph

> **Note:** The Guest tab requires no helpers and displays an explanatory note. The System-tab Grafana card provides optional authenticated-access instructions (see Step 11). The preserved About card's `v0.4.0` text is not the installed integration version.

#### 7f. Updating the dashboard after an integration update

The Marketplace (or HACS) updates the bundled source in `custom_components/econet_grant/extras/`; it does not automatically update your custom dashboard copy in `/dashboards/`. Back up that copy, compare the new source, and merge changes if you have customised entity IDs or cards. Do not edit the bundled source as your working dashboard: an integration update can replace it. Only if you intend to replace your copy, re-run the copy command from Step 7b:

```bash
cp /homeassistant/custom_components/econet_grant/extras/econet_grant_dashboard.yaml \
   /homeassistant/dashboards/econet_grant_dashboard.yaml
```

Then reload the dashboard and hard-refresh the browser (Ctrl+Shift+R). Dashboard-only YAML edits normally need no HA restart; registration changes in `configuration.yaml` require a configuration check and restart as in Steps 7d–7e. An integration update still requires its own restart as in Step 4.

---

### 8. Take a Baseline Backup

Before changing any settings, save a snapshot of the current configuration using the dashboard you just deployed:

1. Open the **Grant Aerona Heat Pump** dashboard from the sidebar
2. Go to the **Admin** tab
3. Click the **Take Default Snapshot** button (you'll be asked to confirm)
4. A persistent notification will confirm the snapshot was saved

The **Last Default Snapshot** field on the Admin tab shows when the snapshot was taken. Open the entity's more-info dialog to see its `param_count` attribute. You can restore to this state using the **Restore Default** button next to it. Restore always posts a notification: a preview (Safe Mode on), "Nothing to Restore" if settings already match, "Restore Not Possible" if no snapshot exists, or the restore result.

> **Why now?** The backup captures the controller's current state. Taking it before you or the integration change anything gives you a known-good baseline to roll back to.

---

### 9. Create Helpers

The optional guest checkout automation uses two HA helpers; the supplied dashboard does not require them. If you choose to configure that separate automation, create them via the UI:

Go to **Settings > Devices & Services > Helpers** (tab at top) > **Create Helper**.

#### Helper 1: Guest Checkout Date

| Field | Value |
|-------|-------|
| Type | Date |
| Name | Guest Checkout Date |
| Entity ID | `input_datetime.guest_checkout_date` |

#### Helper 2: Guest Checkout Active

| Field | Value |
|-------|-------|
| Type | Toggle |
| Name | Guest Checkout Active |
| Entity ID | `input_boolean.guest_checkout_active` |

Creating these helpers does not add controls to the dashboard's explanatory Guest tab.

---

### 10. Install Automations

The repository includes a guest checkout automation YAML file under `ha_config/automations/`. This is optional but recommended if you use the guest checkout feature.

> **Note:** Push notifications for setting changes are built into the integration (enabled by default). No automation is needed for those -- toggle the option in **Settings > Devices & Services > EcoNet Grant Aerona > Configure**.

#### Option A: Import via the UI (recommended)

Open the file below, copy the contents, and paste it into **Settings > Automations & Scenes > Create Automation > Edit as YAML**.

| File | Purpose |
|------|---------|
| `ha_config/automations/guest_checkout.yaml` | Restores default settings at 10 AM on the guest checkout date |

> **Note:** When pasting, remove the leading `- ` list marker if the HA editor expects a single automation per entry. The YAML file contains a list item (starting with `- id:`).

#### Option B: Include via configuration.yaml

If you prefer file-based automations, copy the YAML file into `/homeassistant/automations/` and include it:

```yaml
automation: !include_dir_merge_list automations/
```

Then restart Home Assistant.

---

### 11. Optional: Grafana

The three examples use **InfluxDB 1.x / InfluxQL**, with HA exporting entity states as in Step 3. They do not query `econet_grant.db`, reconstruct earlier history, or require a new entity or provider. Download `grafana/` and `ha_config/` from the repository; these top-level examples are not installed by HACS with the integration.

#### Datasource and import

1. Install and start the Grafana app, then use **Open Web UI** (or its HA sidebar entry). Standalone Grafana also works with an authenticated URL you manage.
2. In Grafana, add an **InfluxDB** datasource under **Connections > Data sources**, selecting **InfluxQL**, not Flux. Use a server URL reachable **from Grafana**, e.g. `https://<INFLUXDB_HOST>:<INFLUXDB_PORT>`, with the scheme/port actually configured by your server. Keep TLS verification enabled for HTTPS; private app-network HTTP is a different connection from browser embedding. Do not expose InfluxDB publicly.
3. Set database `econet_grant`, the dedicated **READ-only** database username and password from Step 3, and HTTP method **GET**. These are database credentials, not your HA/Grafana login; do not enable an extra HTTP Basic Auth layer unless your proxy requires one. Choose **Save & test**, then verify an actual read in Explore. A successful connection test alone does not prove entity data exists. Database selection is not access control: enforce read-only grants server-side.
4. The supplied dashboards bind every query to datasource UID **`econet-influxdb`** (not the display name). Either provision `grafana/datasources/influxdb.yaml` using your Grafana installation's supported provisioning mechanism, or configure via the UI and replace every `econet-influxdb` UID in the three JSON files with your datasource's actual UID before import. The provisioning example uses `jsonData.dbName` and environment placeholders `INFLUXDB_URL`, `INFLUXDB_READ_USER`, `INFLUXDB_READ_PASSWORD`; these must be set in the **Grafana process**, not HA's YAML or your browser. If your HAOS app does not expose provisioning/environment configuration, use the UI route. Never put secrets in dashboard JSON or commit filled-in provisioning files.
5. Use **Dashboards > New > Import**, upload each of `temperature.json`, `performance.json`, and `system.json` from `grafana/dashboards/`, choose a folder and import. These are dashboard models, not HTTP API `{dashboard, overwrite}` envelopes. Their stable dashboard UIDs are `econet-temperature`, `econet-performance`, `econet-system`; check before replacing an existing dashboard with the same UID.
6. Start with **Last 24 hours** (System defaults to **Last 7 days**), then widen the range to include known exported events. Use the panel's Query inspector to check the resolved datasource, request and returned fields. The stat panel shows the latest setpoints **within the selected range**, not guaranteed current controller values.

#### Schema and entity mapping

With `measurement_attr: unit_of_measurement` and `default_measurement: state`, numeric temperatures use measurement **`°C`**, frequency **`Hz`**, pump speed **`rpm`**, with numeric field **`value`**. Unitless text modes use measurement **`state`**, string field **`state`**, not `value`. Each point has separate **`domain`** and **`entity_id`** tags; the latter is the object ID **without** `sensor.`, `number.` or `select.`. HA `unknown`/`unavailable` states are not plotted as zero. Custom units (e.g. °F), measurement overrides, or renamed entities require matching query changes.

Fresh default entity IDs used by these examples:

| API definition | HA entity ID | Measurement / field |
|---|---|---|
| `Circuit1thermostat` | `sensor.grant_aerona_heat_pump_ch_thermostat` | `°C` / `value` |
| `Circuit1ComfortTemp` | `number.grant_aerona_heat_pump_ch_day_temp` | `°C` / `value` |
| `TempCWU` | `sensor.grant_aerona_heat_pump_hw_temperature` | `°C` / `value` |
| `HDWTSetPoint` | `number.grant_aerona_heat_pump_hw_set_point` | `°C` / `value` |
| `GrantOutdoorTemp` | `sensor.grant_aerona_heat_pump_outdoor_temperature` | `°C` / `value` |
| `GrantOutgoingTemp` | `sensor.grant_aerona_heat_pump_flow_temperature` | `°C` / `value` |
| `GrantReturnTemp` | `sensor.grant_aerona_heat_pump_return_temperature` | `°C` / `value` |
| `GrantCompressorFreq` | `sensor.grant_aerona_heat_pump_compressor_frequency` | `Hz` / `value` |
| `GrantPumpSpeed` | `sensor.grant_aerona_heat_pump_pump_speed` | `rpm` / `value` |
| `HeatSourceCalcPresetTemp` | `sensor.grant_aerona_heat_pump_heat_source_preset_temp` | `°C` / `value` |
| `TempBuforDown` | `sensor.grant_aerona_heat_pump_buffer_temp_lower` | `°C` / `value` |
| `workState2` | `select.grant_aerona_heat_pump_work_mode` | `state` / `state` |

Verify IDs in **Developer Tools > States** or the entity registry. Existing installations can retain legacy Circuit 1/DHW labels and IDs; custom device names and collision suffixes also change IDs. Changing a display label does not migrate stored InfluxDB tags. Adjust the HA include filters and each query's domain/object-ID pair to your actual IDs; do not rename live entities just to fit an example. Old `sensor.econet_grant_*` examples are not authoritative registry IDs.

The CH Day setting is not always the active target (Night/Schedule modes differ). Work Mode is the configured Summer/Winter/Auto select, not a nonexistent work-state sensor or compressor-running indication. Buffer and other readings may be absent on a controller: hide those panels or accept no data, rather than inventing a sensor. Performance shows existing temperatures, frequency and speed only; it does not infer COP. The former Flux differential join is omitted, and the System overview is scoped to flow/return rather than every temperature in your HA database.

#### No-data diagnosis (read only)

In Grafana Explore, select the same datasource and switch to the raw InfluxQL editor. Check the schema with `SHOW MEASUREMENTS`, `SHOW FIELD KEYS FROM "°C"`, and `SHOW TAG VALUES FROM "°C" WITH KEY = "entity_id"`. For example:

```sql
SELECT "value" FROM "°C"
WHERE "domain" = 'sensor'
  AND "entity_id" = 'grant_aerona_heat_pump_ch_thermostat'
  AND time > now() - 7d
ORDER BY time DESC LIMIT 10
```

If empty, check in order: datasource UID and InfluxQL selection; database and default retention policy; Grafana-to-InfluxDB connectivity and read grants; HA InfluxDB connection/logs and include filters; exact measurement/unit, field and domain/object-ID tags; then time range/timezone and whether any state events occurred since export started. Text queries must select `"state"` from `"state"`; `mean("value")` cannot graph Winter/Auto. Missing sensors, unchanged values, unavailable periods and expired retention can all mean no points. Widen the range for infrequently changed setpoints/modes; the text timeline has no inferred state before its first returned event. Do not change heating settings merely to populate a graph. There is no automatic SQLite backfill.

#### Access from the HA dashboard

The canonical Lovelace System tab now has instructions rather than a failing default iframe. Prefer **Open Web UI** / the app's sidebar entry: [Home Assistant Ingress](https://developers.home-assistant.io/docs/apps/presentation/#ingress) authenticates access through HA. That developer API does not promise a permanent copy-and-paste Lovelace iframe URL. Do not hard-code a session/Ingress path, disable authentication, enable anonymous access, or weaken framing/cookie protections to make embedding work. For standalone Grafana, open its authenticated HTTPS URL in a separate tab; an HTTP iframe in HTTPS HA is mixed content and should not be assumed to work.

**Validation status:** repository tests parse all example JSON/YAML and statically check query grammar, datasource binding and measurement/field/tag pairs against a synthetic, sanitised HA schema fixture and integration definitions. They do **not** execute InfluxQL, render Grafana, or test login/Ingress. **UNVERIFIED owner validation:** clean HAOS/Grafana install, authenticated datasource read, all three dashboard imports, real entity mapping, text timeline rendering, time range/no-data behaviour and remote/Companion access. Record installed versions and results before treating this as an end-to-end verified setup.

References: [HA InfluxDB schema/configuration](https://www.home-assistant.io/integrations/influxdb/), [HA state-to-point implementation](https://github.com/home-assistant/core/blob/2026.2.3/homeassistant/components/influxdb/__init__.py), [Grafana InfluxDB datasource configuration/provisioning](https://grafana.com/docs/grafana/latest/datasources/influxdb/configure-influxdb-data-source/).

---

### 12. Verification Checklist

Use this checklist to confirm everything is working. Tick off each item as you go.

#### Core Integration

- [ ] Integration appears in **Settings > Devices & Services**
- [ ] Device **Grant Aerona Heat Pump** is listed with all entities
- [ ] Sensor values (outdoor temp, flow temp, DHW temp, etc.) match the ecoNET vendor app
- [ ] Compressor frequency and pump speed show plausible values
- [ ] System Demand is populated
- [ ] Fan Speed shows a reading (or 0 if the outdoor unit is idle)

#### InfluxDB (if installed)

- [ ] InfluxDB app is running
- [ ] Database `econet_grant` exists (check **InfluxDB Admin > Databases** in Chronograf)
- [ ] InfluxDB integration appears in **Settings > Devices & Services** (configured via UI, not YAML)
- [ ] `configuration.yaml` InfluxDB section contains only filtering (`include`), **not** connection keys
- [ ] In Chronograf, go to **Explore** and query `econet_grant` to confirm readings are being recorded

#### Safe Mode

- [ ] With Safe Mode ON: attempt to change a number entity (e.g. HW Set Point). A persistent notification appears instead of writing
- [ ] No value was actually changed on the controller (verify in vendor app)

#### Dashboard

- [ ] **Grant Aerona Heat Pump** appears in the sidebar
- [ ] Favourites tab: Mushroom cards show live readings; temperature history graph displays
- [ ] Circuit 1 tab: CH temperature history graph and all heating controls display
- [ ] Hot Water tab: HW temperature history graph and all hot water controls display
- [ ] System tab: operating modes, system readings, and backup heater settings display
- [ ] Guest tab: explanatory note displays, without helper controls
- [ ] Admin tab: safe mode status and backup/restore buttons work

#### Helpers & Automations

- [ ] Both helpers exist in **Settings > Helpers**
- [ ] Push notifications: toggle is enabled in integration options (Settings > Devices & Services > EcoNet Grant Aerona > Configure)

#### Write Operations (when ready)

- [ ] Disable Safe Mode in integration options
- [ ] Change a non-critical setting (e.g. HW Hysteresis from its current value to current+1, then back)
- [ ] Verify the change appears in the ecoNET vendor app
- [ ] Verify the change detector fires an event (check **Developer Tools > Events** > listen for `econet_grant_setting_changed`)

---

### 13. Troubleshooting

#### Integration won't connect

- Verify the ecoNET IP is reachable: `curl http://<ip>/econet/regParams` from the HA terminal
- Check credentials are for the local device, not the cloud account
- Ensure nothing else is holding a connection to the device (the ecoNET app, another HA instance)
- If the integration shows "Failed to set up" or "Retrying" after a router change, the module's IP address may have moved. Use **Reconfigure** (see Step 5) to enter the new address, or the **Fix** button in **Settings > Repairs** once it has been unreachable for 10 minutes

#### Entities show "Unavailable"

- The first data pull happens within 30 seconds of integration load. Wait a minute after restart
- Check **Settings > System > Logs** for errors containing `econet_grant`
- If using a firewall or VLAN, confirm HA can still reach the device

#### Dashboard shows errors

- Compare dashboard entity IDs with your actual registry IDs as described in Step 7; the Guest tab does not require helpers.
- The System-tab Grafana card is informational. If you skipped Step 11, no Grafana setup is required; see that step for optional import and no-data diagnosis.

#### Entity IDs don't match expected format

All entities use the prefix `grant_aerona_heat_pump_` (from the device name "Grant Aerona Heat Pump"). If your entity IDs are different, check **Settings > Devices & Services > EcoNet Grant Aerona > Device** for the actual entity IDs and update the dashboard YAML to match.

#### Safe Mode notifications keep appearing

This is working as intended. Every write attempt in Safe Mode generates a notification. Disable Safe Mode in integration options when ready to allow writes.

#### InfluxDB shows no data

- Confirm the InfluxDB integration is set up via **Settings > Devices & Services** (not just the YAML)
- Confirm the entity globs in `configuration.yaml` use `grant_aerona_heat_pump_*` (not `econet_grant_*`)
- Check the InfluxDB app logs for connection errors
- Verify the password you entered in the UI integration matches the one you set for the `homeassistant` user in InfluxDB
- Remember that data flows to InfluxDB only from the point at which InfluxDB is configured; earlier Home Assistant or SQLite history is not backfilled
- If you see a deprecation warning about YAML connection keys (`host`, `port`, `database`, `username`, `password`), remove those keys from `configuration.yaml` and restart -- the connection is now managed via the UI

---

## Quick Reference

| What | Where |
|------|-------|
| Integration domain | `econet_grant` |
| Entity ID prefix | `grant_aerona_heat_pump_*` |
| Service calls | `econet_grant.backup_settings`, `econet_grant.restore_settings` |
| Dashboard file | `custom_components/econet_grant/extras/econet_grant_dashboard.yaml` (copy to `/homeassistant/dashboards/`) |
| HA config additions | None for the integration itself. Optional: Lovelace dashboard block and InfluxDB filtering block |
| Automations | `ha_config/automations/` -- guest checkout (push notifications are built-in) |
| Helpers needed | None for the supplied dashboard; optional guest checkout automation uses `input_datetime.guest_checkout_date`, `input_boolean.guest_checkout_active` |
| Logs | Settings > System > Logs (filter for `econet_grant`) |
| GitHub | [mac-wifi/Grant_Aerona_ecoNET_HomeAssistant_Tool](https://github.com/mac-wifi/Grant_Aerona_ecoNET_HomeAssistant_Tool) |

## Hardware

- **Heat Pump**: Grant Aerona (air source)
- **Controller**: ecoMAX360i
- **Network Module**: ecoNET300

## Known Limitations

- Parameter mappings were reverse-engineered from a single Grant Aerona installation. Other ecoNET-based systems (different manufacturers or controller models) will likely have different parameter indices and tile layouts.
- Fan Speed and System Demand are read from `tilesParams` and `schemaParams` respectively, which are positional/key-based. These positions could theoretically differ on other firmware versions.
- The ecoNET local API is undocumented. Endpoint behaviour was determined through experimentation.
- Not all ecoNET parameters have been mapped -- only those tested via before/after comparison.
- The ecoNET Remote Menu (RM) API, which provides full parameter metadata and dynamic entity creation, is not supported by the ecoMAX360i controller (`remoteMenu: false` in `sysParams`). If a future firmware update enables it, the integration could be significantly enhanced.
- Write success requires `result: "OK"` and matching returned parameter name/value. This is API acknowledgement, not physical confirmation; there is no general post-write read-back check.
- The bundled SQLite history is currently an internal audit/raw-data store rather than a general Home Assistant or Grafana data source. Only database size and recent-change count are exposed as entities.
- An initial offline test suite covers selected safety and lifecycle behavior; it is not full Home Assistant or hardware verification. See [TESTING.md](TESTING.md) for setup, coverage limits and the single `python -m pytest` command. Hosted CI execution remains unverified.

## Read-only before/after export and comparison

The standalone utilities in `scripts/` use Python 3.10+ and the standard library;
they do not require Home Assistant or third-party packages. Run them from a local
repository checkout, keeping `export_econet.py` and `compare_econet.py` together.
They are not integration services or restore files, and are not installed into
Home Assistant by the Marketplace/HACS integration package. Their presence in this checkout
does not imply a published release.

**Privacy:** sanitisation is best-effort, not a guarantee of anonymity. It redacts
recognised credential, UID/controller identity, serial, host/IP/MAC and network
fields, known sensitive strings echoed elsewhere, and address-like text. Unknown
firmware fields or free text can still contain private data. Redaction can also
hide useful differences or over-redact innocent strings. Review **both snapshots
and the comparison** before sharing. Never commit real captures or comparisons,
even if they appear sanitised; only synthetic fixtures belong in Git. Keep output
in a private directory (the existing `exports/` path is ignored) and avoid shared
or cloud-synchronised folders. Ignore rules are not an access-control mechanism.

### Owner-operated workflow

Only do this when you deliberately choose to investigate a setting on your own
device. The utilities never make a setting change themselves.

1. Capture the **before** state. Replace the placeholders with your explicit
   local device origin and local username; there are no private connection defaults:

   ```sh
   python3 scripts/export_econet.py --origin 'http://<econet-host>' \
     --username '<local-username>' --output-dir exports/before
   ```

   Enter the local API password at the hidden terminal prompt. There is no password
   argument or credential file lookup; an unavailable hidden prompt fails rather
   than echoing the password. Host and username arguments may be visible in shell
   history/process listings. Never put credentials in the URL. Basic Auth over
   HTTP is unencrypted: use only a trusted LAN, or an explicit `https://` origin
   if your device supports it (normal certificate verification remains enabled).
2. In the vendor app, make **one owner-chosen change**, noting the setting and
   old/new values. Wait for the vendor app to show the saved value.
3. Capture the **after** state with the same command but `--output-dir exports/after`.
   Each successful run prints the path of a separate `econet-<UTC timestamp>.json`.
4. Compare the two exact printed paths, substituting them below:

   ```sh
   python3 scripts/compare_econet.py exports/before/econet-<timestamp>.json \
     exports/after/econet-<timestamp>.json > exports/comparison.json
   ```

Each snapshot contains `schema_version: 1`, a timezone-aware `captured_at`, and
an `endpoints` object containing only `regParams`, `editParams`, and `sysParams`.
Capture performs three sequential GETs with a one-second gap and 15-second request
timeouts, not an atomic controller transaction. It never accesses write or Remote
Menu endpoints, follows redirects, uses environment proxies, or retries. All three
responses must pass structural validation before a final snapshot is published;
failed/partial/invalid downloads do not become valid snapshots. Files are created
privately (0600 on POSIX) and existing captures are not overwritten. Atomic final
publication requires a local filesystem supporting hard links. Unsupported payload
shapes fail closed rather than being silently treated as empty data.

Comparison is entirely offline. Its JSON array contains `endpoint`, `name`,
`index`, `change` (`changed`, `added`, `removed`), `old`, and `new`. Editable values
use the API name and string index; other fields, including editable metadata, use
escaped JSON Pointer paths (for example `/curr/GrantOutgoingTemp` or
`/data/238/maxv`) with `index: null`. Arrays are compared as whole values. The change
kind distinguishes a missing value from JSON `null`; renamed/reindexed parameters
appear as removal/addition. Unchanged values and capture timestamps are omitted;
no differences produces `[]`. Volatile readings/version counters are intentionally
included, so not every difference is caused by your vendor-app change. Redacted
values cannot reveal whether the underlying secret changed.

Both tools return 0 on success, 1 on capture/input failure, and 2 on invalid CLI
arguments. Comparison differences still return 0. On failure, no comparison JSON
is printed; a shell-redirected output file may exist but will be empty, not `[]`.
Missing, malformed, incomplete or unsupported-version snapshots are rejected.
These utilities were exercised only with synthetic snapshots and mocked HTTP;
no real controller capture or real-data sanitisation validation is claimed.

## Related Projects

- [ecoNET-300 Home Assistant Integration](https://github.com/jontofront/ecoNET-300-Home-Assistant-Integration) -- A similar project for different ecoNET hardware (pellet boilers). Some API knowledge was referenced from this project.

## License

MIT
