# Satellite1-ESPHome on ESPHome 2026.11 (and the four-mic XMOS firmware)

Branch `dev/esphome-2026.11-compat` (based on develop 8520815). A backport
for the v0.2.1 YAML is on `dev/v0.2.1-esphome-2026.11-compat`.

## Compatibility

| ESPHome | develop + this branch | v0.2.1 + backport | How it was checked |
|---|---|---|---|
| 2026.10.2 | OK | OK | config validation, code generation, host syntax check of every external-component TU |
| 2026.11.2 (latest stable) | OK | OK | same, plus the four-mic example YAML and the diagnostics lambda |
| 2026.12.0b1 (beta) | `satellite1_radar` fails | `satellite1_radar` fails | same; the beta rejects entities created at run time |
| develop / v0.2.1 unmodified on 2026.11.2 | fails | fails | `audio_dac_` removed; `driver/i2s_std.h` missing |

"Host syntax check": each external-component `.cpp` from the generated build
tree compiled with GCC (32-bit) against ESP-IDF v5.5.6 headers, honouring the
build's excluded IDF components. It is not a firmware link: the generated
`main.cpp` was not compiled (it needs ESP Component Registry packages this
environment cannot reach), nothing was flashed or run. The CI workflow
`esphome_compat_matrix.yaml` does the real builds.

### What broke and what changed

* ESPHome 2026.11 (esphome#21260) replaced `Speaker::audio_dac_` with
  `audio_dacs_`, the list of every DAC fed by a speaker; every listed DAC gets
  the same volume and mute. The custom `i2s_audio` speaker now writes to every
  DAC in the list through version-gated helpers (single pointer before
  2026.11), keeps its existing order (mute, gain, unmute only after every DAC
  accepted the gain) and no longer stops at the first failing DAC.
  On Satellite1 the list has one entry, the DAC proxy, which still owns output
  selection (speaker / line out / both), per-output volume limits and
  jack-driven switching; none of that changed.
* `AudioDac::on_audio_started()` (ESPHome ≥ 2026.10) is now called when the
  speaker task reports the I2S channel running, and the DAC proxy forwards it
  to the active TAS2780 / PCM5122. Neither overrides it today, so behaviour is
  the same; a DAC that needs it will now get it.
* ESPHome excludes ESP-IDF's `esp_driver_i2s` unless a component asks for it;
  the custom `i2s_audio` now asks, as upstream `i2s_audio` does.
* v0.2.1 backport only: `satellite1_radar` re-enables IDF `json` and
  `esp_http_server`; `Speaker::state_` is loaded explicitly before logging
  (it becomes `std::atomic` in 2026.12).
* `requirements.txt` pins ESPHome 2026.11.2; `min_version` stays 2026.10.2.

Known: on 2026.12.0b1, `satellite1_radar` creates entities at run time, which
that beta forbids (`entity_types.h` static assert). With the `mmwave:` line
in `satellite1.base.yaml`'s packages commented out, the same check passes on
2026.12.0b1. No fix for the radar component here.

### Windows

Nothing in the external components depends on POSIX paths, symlinks, case
or shell scripts (checked). The CI workflow has a native Windows job
(no Docker/WSL); it has not run yet, so Windows is untested.

## Deploying on your Satellite1

Start from `config/deploy/satellite1.four-mic.example.yaml`:

1. Copy it next to your `secrets.yaml`, name it after your device and set
   `node_name` / `friendly_name` to your current values (keeps the HA device).
2. `secrets.yaml` needs `wifi_ssid`, `wifi_password` and `satellite1_api_key`
   (your existing key, so Home Assistant keeps the connection). The firmware
   you build then contains them: do not share that binary.
3. Pin `ref:` to the full commit SHA you build from (YAML and C++ components
   use the same anchor).
4. Put the XMOS `.factory.bin` and its `.md5` in `xmos/` next to the YAML and
   set `xmos_fw_version` to the version that image reports
   (`build-manifest.json`). Check the `.sha256` first.
5. Build and install over OTA. Automatic XMOS flashing is off; press
   **XMOS Flash Embedded FW** when ready.

Logging: compiled up to DEBUG, starts at WARN (`initial_level`). Raise it at
run time with the **Logger level** select (diagnostics package) when testing;
it returns to WARN on reboot.

Diagnostics: `config/common/xmos_four_mic_diagnostics.yaml` adds HA diagnostic
sensors from the XMOS array diagnostics (levels, raw peak and clipping, beam
and switches, VNR, DSP time, deadline misses, dropped mic frames) and logs only
on state changes. `common/xmos_array_trace.yaml` (development trace) still
works alongside it; both reset the XMOS peak holds when they read.

## Rollback

* ESP32: keep the previous `.ota.bin` (or its YAML + ref) and install it over
  OTA; if the device does not come up, ESPHome safe mode (it boots into it
  after repeated failed boots) still accepts OTA, and USB flashing of the
  previous `.factory.bin` always works.
* XMOS: rebuild with the previous image and MD5 embedded and press the flash
  button; "XMOS Full Erase and Reinstall" (debug package) reinstalls the
  embedded image if the XMOS stops answering.
* To go back to ESPHome 2026.10.2, nothing changes: this branch builds there.

## Audio reliability: what the logs mean and what to capture

These were reported but could not be reproduced without hardware; nothing
here is a fix.

* **`TDM Clock Error!` (tas2780, ERROR)**: logged when the amplifier is found
  in software shutdown and its latched interrupt register shows a TDM clock
  error, i.e. the I2S clocks from the XMOS stopped or changed while the amp
  was active (XMOS reset or reflash, sample-rate change, or the XMOS failing to
  keep its I2S output going). It is latched, so one event is logged once.
* **`Error reading from I2S microphone: ESP_ERR_TIMEOUT`**: the ESP32 got no
  microphone frame within twice the read period. Same likely cause when it
  coincides with the TDM error: the XMOS I2S clock stopped.
* **micro_wake_word "Not enough free bytes in ring buffer … Resetting"**: the
  inference task fell more than the ring buffer (120 ms default) behind the
  microphone, i.e. CPU starvation on the ESP32 or a burst after a stall.

Capture, with timestamps, around each occurrence: the XMOS diagnostics
(deadline misses, dropped mic frames, front-end/NS max time), whether audio
was playing, OTA/flash activity, Wi-Fi reconnects and Sendspin/media start
and stop. If deadline misses or dropped frames rise with the errors, the XMOS
DSP budget is the cause; if not, look at the ESP32 side (task priorities,
Sendspin/media decode load). Do not enlarge buffers until that is known.
