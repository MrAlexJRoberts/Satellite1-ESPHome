# Satellite1-ESPHome on ESPHome 2026.11 (and the four-mic XMOS firmware)

Branch `dev/esphome-2026.11-compat` (based on develop 8520815). A backport
for the v0.2.1 YAML is on `dev/v0.2.1-esphome-2026.11-compat`; it is for
stock v1.0.x XMOS images only (see "XMOS versions" below).

## Compatibility

| ESPHome | This branch | How it was checked |
|---|---|---|
| 2026.10.2 | OK (product YAML) | config validation, code generation, host syntax check of every external-component file |
| 2026.11.2 (latest stable on 2026-12-04) | OK | full ESP-IDF 5.5.6 compile and link of `config/satellite1.yaml` and of `config/deploy/satellite1-d8ba24.yaml` with all diagnostics; the three device YAMLs validate and generate |
| 2026.12.0b1 (beta) | OK as far as checked | config validation and code generation of the product and device YAMLs; host syntax check of every external-component file. No full build: 2026.12 moves to ESP-IDF 6.1.1, which was not set up here |
| develop / v0.2.1 unmodified on 2026.11.2 | fails | `audio_dac_` removed; `driver/i2s_std.h` missing |

Local builds used placeholder sounds, wake-word models and XMOS images
(the asset hosts are not reachable from the build environment), so their
binaries are not distributed; only compile/link results and sizes are
reported. The CI workflow `esphome_compat_matrix.yaml` builds the product
YAML with the real assets on every supported version.

Image sizes from the local ESP-IDF 5.5.6 builds (app partition 0x7C0000 =
8,126,464 bytes): product YAML 2,565,808 bytes (4 KB placeholder instead of
the XMOS image; the released v1.1.0-beta.2 image adds about 213 KB);
d8ba24 device YAML with XMOS diagnostics and task-load diagnostic
2,213,968 bytes (no BLE Improv, see below). Internal RAM (DIRAM) used:
171,112 / 341,760 and 150,816 / 341,760 bytes.

### What broke and what changed

* **Multi-DAC speaker API (2026.11, esphome#21260).** `Speaker::audio_dac_`
  became `audio_dacs_`, the list of every DAC fed by a speaker. The custom
  `i2s_audio` speaker writes to every DAC in the list through version-gated
  helpers (single pointer before 2026.11), keeps its order (mute, gain,
  unmute only after every DAC accepted the gain) and no longer stops at the
  first failing DAC. On Satellite1 the list has one entry, the DAC proxy,
  which still owns output selection, per-output volume limits and
  jack-driven switching.
* `AudioDac::on_audio_started()` (≥ 2026.10) is called when the speaker task
  reports the I2S channel running; the DAC proxy forwards it.
* ESPHome excludes ESP-IDF's `esp_driver_i2s` unless a component asks for
  it; the custom `i2s_audio` asks, as upstream does.
* **Radar (2026.12).** 2026.12 builds its entity lists at code generation;
  `App.register_*()` is gone and entities created at run time fail a static
  assertion. `satellite1_radar` now declares all radar entities (both
  radar models, three LD2450 zones) in code generation with the names the
  run-time entities had, and hides the ones that do not apply to the fitted
  radar before the API starts. Home Assistant keeps the same entities.
* `requirements.txt` pins ESPHome 2026.11.2; `min_version` of the product
  YAML stays 2026.10.2; the device YAMLs need 2026.11.2
  (`micro_wake_word: ring_buffer_duration`).

### Windows

Nothing in the external components depends on POSIX paths, symlinks, case
or shell scripts. The CI workflow has a native Windows job (no Docker or
WSL); it has not run yet, so native Windows builds are untested.

## Deploying on your Satellite1

`config/deploy/satellite1-d8ba24.yaml`, `-2e5c84.yaml` and `-2e5984.yaml` are
complete device configurations (d8ba24 and 2e5984: four-mic `bf`; 2e5c84:
`bf_wwomni`). They follow the ESPHome dashboard flavour
(`satellite1.base.yaml` + `dashboard_build.yaml`, as
`satellite1.dashboard.yaml`): no BLE Improv and no HTTP update entity, which
only the release firmware (`satellite1.yaml`) has.

What each keeps from your current device:

* **Identity**: name `satellite1-<suffix>` and friendly name
  `Satellite1 <suffix>`, written out with `name_add_mac_suffix: false`, which
  is what the dashboard's `satellite1` + MAC suffix produces. Home Assistant
  keeps the device and its entities.
* **Wi-Fi**: no network in the YAML. ESPHome stores the network provisioned
  over Improv under a fixed key when the YAML defines no network, so it
  survives the update. If the YAML you build the device from today has a
  `wifi:` block with `ssid`/`password`, copy that block in unchanged:
  switching between the two loses the stored network (the device then
  falls back to Improv provisioning over USB).
* **API encryption**: `key: !secret satellite1_<suffix>_api_key`. Rename the
  secret to the name your current YAML uses. If your device has no key in
  YAML today (key provisioned by Home Assistant), delete the `key:` line.

Values to update after importing the branches (marked in the files):

* `ref:` — Satellite1-ESPHome commit 8621403 on your fork. It exists there
  only after you push `dev/esphome-2026.11-compat`.
* `xmos_fw_version` / `xmos_fw_commit` — `v1.1.0-dev.12` / `cf0742b`, the
  name the XMOS `Four-mic firmware` workflow gives its build of
  Satellite1-XMOS commit cf0742b. Take them from the workflow artifact if
  they differ.

Steps (the PowerShell guide in the delivery has them command by command):

1. Copy the device YAML next to `secrets.yaml` in your ESPHome config folder.
2. From the XMOS workflow artifact, copy
   `<target>-v1.1.0-dev.12-cf0742b.factory.bin` and `.factory.md5` into a
   folder `xmos` next to it and check the `.sha256`.
3. Validate (`esphome config`), build and install over Wi-Fi (OTA). The ESP32
   update does not touch the XMOS.
4. Check the log and Home Assistant: the device is back with the same name,
   "XMOS Firmware" still shows the old XMOS version.
5. Flash the XMOS separately: press **XMOS Flash Embedded FW**. The device
   flashes the embedded image (MD5-checked), reboots and should report
   `v1.1.0-dev.12`. Automatic flashing is off
   (`xmos_auto_flash_on_boot: "false"`).

Logging: compiled up to DEBUG, starts at WARN
(`common/production_logging.yaml`). Raise it with the **Logger level**
select while testing; it returns to WARN at reboot.

Diagnostics: `common/xmos_four_mic_diagnostics.yaml` (on in the device YAMLs)
adds Home Assistant diagnostic sensors from the XMOS array diagnostics
(levels, raw peak and clipping, beam and switches, VNR, DSP time, NS stage
time, deadline misses, dropped mic frames) and logs only on state changes.
`common/esp32_task_load.yaml` (commented out) logs CPU time per ESP32 task
at INFO every 30 s.

## XMOS versions

A device running four-mic XMOS firmware with the v0.2.1 ESPHome showed
"v0.1.1.4": the XMOS answered `[1, 1, 0, 4, 0]` (v1.1.0-dev) but v0.2.1 reads
the SPI reply one byte early since the XMOS control protocol changed its
read framing (protocol 0x11), giving `[0, 1, 1, 0, 4]`. Four-mic XMOS images
need this branch. The four-mic builds are now versioned `v1.1.0-dev.N`
(N = commits since the four-mic anchor); the device YAML's `image_version`
turns into the same five bytes the XMOS reports, so after flashing the
reported version matches the embedded one exactly. Details:
Satellite1-XMOS `docs/four-mic-wakeword-lane.md`.

## Rollback

* **ESP32**: build the previous YAML (or the previous `ref:`) and install it
  over OTA, or install the previous `.ota.bin` from ESPHome's build folder.
  If the device does not come up, ESPHome safe mode (entered after repeated
  failed boots) still accepts OTA, and USB flashing of a `.factory.bin`
  always works.
* **XMOS**: rebuild the ESP32 firmware with the previous XMOS image and MD5
  embedded (`xmos_fw_version`, `xmos_fw_commit`, files in `xmos/`), install
  it, press **XMOS Flash Embedded FW**. To return to the stock image, delete
  the `memory_flasher:` block and the `xmos_fw_version`, `xmos_fw_commit`
  and `xmos_target` substitutions from the device YAML: the base then embeds
  the released v1.1.0-beta.2 image (downloaded from the FutureProofHomes
  release when you build). "XMOS Full Erase and Reinstall"
  (`common/debug.yaml`) reinstalls the embedded image if the XMOS stops
  answering.
* **ESPHome version**: the product YAML still builds on 2026.10.2; the device
  YAMLs need 2026.11.2 or newer.

## Audio reliability: causes and what changed

None of this has been run on hardware. Mechanisms were traced in the code.

* **`TDM Clock Error!` (tas2780).** The XMOS is the I2S/TDM clock master.
  When it restarts or is flashed its clocks stop; the TAS2780 halts and
  latches a TDM clock error. That is expected, but it was logged at ERROR,
  one line per latched flag, and the latches were never cleared (later
  reports repeated stale flags). Now: one line per event, latches cleared,
  clock faults DEBUG while the XMOS is unavailable and WARN while it runs,
  protection faults (over-temperature, over-current, UVLO …) ERROR, at most
  one WARN/ERROR report per minute with a count. A DAC output that failed
  while the XMOS stayed available is retried 1, 2, 4, 8, 16 s later instead
  of staying silent until the next XMOS restart.
* **`Error reading from I2S microphone: ESP_ERR_TIMEOUT`.** Same cause: no
  frames while the clock master is down. Now DEBUG while the XMOS reports
  audio unavailable, WARN once per episode while it reports audio available,
  and a count when data resumes. A channel that delivers nothing for about
  3 s while the XMOS reports audio available is restarted (at most every
  30 s).
* **micro_wake_word "Not enough free bytes in ring buffer … Resetting".** The
  inference task runs at FreeRTOS priority 3, below the Sendspin decode task
  (6) and its HTTP/protocol tasks (5); at the start of a stream the decoder
  runs ahead of real time to fill its buffer. With the 120 ms default the
  wake-word buffer overflows when the decoder holds the CPU for longer. The
  device YAMLs set `ring_buffer_duration: 1s` (ESPHome's maximum). To
  confirm on a device, enable `common/esp32_task_load.yaml`, raise the log to
  INFO and compare the `mww` share and core idle time around stream starts.
  If overflows continue with 1 s and `mww` is not starved, the cause is
  elsewhere (e.g. the inference itself too slow): report the task-load lines.
* **Light sensor (ltr_als_ps).** One I2C failure during its delayed setup
  marked the sensor failed until reboot. Setup is now retried five times
  with back-off. The ranging and dark-reading fixes of 1721601 are kept.
* Consumers do not start early: the microphone starts only when the XMOS
  reports audio available, and the DAC output is prepared only then.

What to capture if a fault persists: timestamps, the XMOS diagnostics
(deadline misses, dropped mic frames, front-end/NS max time), whether audio
was playing, OTA or XMOS flashing, Wi-Fi reconnects, Sendspin/media start and
stop, and the task-load lines.
