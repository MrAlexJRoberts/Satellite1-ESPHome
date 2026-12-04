"""Regression tests for the device YAMLs in config/deploy/.

They check the properties the deployment depends on, without ESPHome:
identity, no Wi-Fi credentials, the API key only as a !secret reference,
WARN at boot, automatic XMOS flashing off, a pinned 40-hex package ref,
and XMOS image names that follow the four-mic CI naming
(<target>-v1.1.0-dev.N-<sha7>.factory.bin/.md5).
"""
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = sorted((ROOT / "config" / "deploy").glob("satellite1-*.yaml"))
TARGETS = {"satellite1_firmware_fixed_delay_4mic_bf", "satellite1_firmware_fixed_delay_4mic_bf_wwomni"}


class Loader(yaml.SafeLoader):
    pass


for tag in ("!secret", "!include", "!extend", "!lambda", "!remove"):
    Loader.add_constructor(tag, lambda loader, node, tag=tag: (tag, loader.construct_scalar(node)))


def load(path):
    return yaml.load(path.read_text(), Loader=Loader)


def test_three_devices():
    assert {p.stem for p in DEPLOY} == {"satellite1-d8ba24", "satellite1-2e5c84", "satellite1-2e5984"}


@pytest.mark.parametrize("path", DEPLOY, ids=lambda p: p.stem)
def test_device_yaml(path):
    cfg = load(path)
    subs = cfg["substitutions"]
    suffix = path.stem.split("-", 1)[1]
    # identity: explicit name with the MAC suffix written out, never added twice
    assert subs["node_name"] == path.stem
    assert subs["friendly_name"] == f"Satellite1 {suffix}"
    assert cfg["esphome"]["name"] == "${node_name}"
    assert cfg["esphome"]["name_add_mac_suffix"] is False
    # provisioned Wi-Fi kept: no wifi block with credentials
    assert "wifi" not in cfg
    assert "password" not in path.read_text().split("substitutions:")[1]
    # API key only as a secret reference
    key = cfg["api"]["encryption"]["key"]
    assert key[0] == "!secret" and suffix in key[1]
    # manual XMOS flashing only
    assert subs["xmos_auto_flash_on_boot"] == "false"
    files = cfg["packages"]["FutureProofHomes.Satellite1"]["files"]
    assert "config/common/dashboard_build.yaml" in files  # "XMOS Flash Embedded FW" button
    assert "config/common/production_logging.yaml" in files  # WARN at boot + level select
    assert re.fullmatch(r"[0-9a-f]{40}", cfg["packages"]["FutureProofHomes.Satellite1"]["ref"])
    # XMOS image naming = four-mic CI naming
    assert subs["xmos_target"] in TARGETS
    assert re.fullmatch(r"v1\.1\.0-dev\.([1-9]|[1-9][0-9])", subs["xmos_fw_version"])
    assert re.fullmatch(r"[0-9a-f]{7}", subs["xmos_fw_commit"])
    image = cfg["memory_flasher"][0]["embed_flash_image"]
    stem = "xmos/${xmos_target}-${xmos_fw_version}-${xmos_fw_commit}.factory"
    assert image["image_file"] == stem + ".bin" and image["md5_file"] == stem + ".md5"
    assert image["image_version"] == "${xmos_fw_version}"


def test_production_logging_package():
    cfg = load(ROOT / "config" / "common" / "production_logging.yaml")
    assert cfg["logger"]["initial_level"] == "WARN"
    assert cfg["logger"]["level"] == "DEBUG"
    assert any(s.get("platform") == "logger" for s in cfg["select"])


def test_base_still_defaults_auto_flash_and_deploys_override_it():
    # The base keeps the upstream default; every deployment YAML must override it.
    base = load(ROOT / "config" / "satellite1.base.yaml")
    assert "xmos_auto_flash_on_boot" in base["substitutions"]
    for path in DEPLOY:
        assert load(path)["substitutions"]["xmos_auto_flash_on_boot"] == "false"
