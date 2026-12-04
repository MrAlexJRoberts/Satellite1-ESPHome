import gzip
from pathlib import Path

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import (
    binary_sensor,
    button,
    mdns,
    sensor,
    socket,
    switch,
    uart,
)
# Aliased: importing this package's text_sensor platform (text_sensor.py) sets
# the package attribute "text_sensor", which would shadow the component module.
from esphome.components import text_sensor as text_sensor_comp
from esphome.components.esp32 import include_builtin_idf_component
from esphome.const import (
    CONF_DISABLED_BY_DEFAULT,
    CONF_ESPHOME,
    CONF_ID,
    CONF_NAME,
    DEVICE_CLASS_DISTANCE,
    DEVICE_CLASS_ILLUMINANCE,
    DEVICE_CLASS_OCCUPANCY,
    ENTITY_CATEGORY_DIAGNOSTIC,
    STATE_CLASS_MEASUREMENT,
    UNIT_CENTIMETER,
    UNIT_PERCENT,
    Framework,
)
from esphome.core import HexInt
import esphome.final_validate as fv

CODEOWNERS = ["@FutureProofHomes"]
DEPENDENCIES = ["network","uart"]
AUTO_LOAD = ["binary_sensor", "button", "sensor", "switch", "text_sensor"]
MULTI_CONF = False


def _consume_sockets(config):
    """Register socket needs for this component."""
    # Example: 1 web-server
    socket.consume_sockets(1, "satellite1_radar")(config)
    return config


CONF_LD2410_HTML_ID = "ld2410_html_id"
CONF_LD2450_HTML_ID = "ld2450_html_id"
CONF_SATELLITE1_RADAR_ID = "satellite1_radar_id"

satellite1_radar_ns = cg.esphome_ns.namespace("satellite1_radar")
Satellite1Radar = satellite1_radar_ns.class_(
    "Satellite1Radar", cg.Component, uart.UARTDevice
)
Satellite1RadarButton = satellite1_radar_ns.class_("Satellite1RadarButton", button.Button)
Satellite1RadarTunerSwitch = satellite1_radar_ns.class_(
    "Satellite1RadarTunerSwitch", switch.Switch
)

# Radar entities, declared here for both radar models because ESPHome 2026.12
# builds its entity lists at compile time (entities cannot be added at run
# time). The component hides the ones that do not apply to the fitted radar
# before the API starts. Names match the entities earlier releases registered
# at run time, so Home Assistant keeps the same entities. Each can be renamed
# or overridden under satellite1_radar: <key>: in YAML.
# key: (schema, default config, C++ setter)
_DIAG = ENTITY_CATEGORY_DIAGNOSTIC


def _distance_sensor(**kw):
    return sensor.sensor_schema(
        unit_of_measurement=UNIT_CENTIMETER,
        accuracy_decimals=0,
        device_class=DEVICE_CLASS_DISTANCE,
        state_class=STATE_CLASS_MEASUREMENT,
        **kw,
    )


def _energy_sensor():
    return sensor.sensor_schema(
        unit_of_measurement=UNIT_PERCENT,
        accuracy_decimals=0,
        state_class=STATE_CLASS_MEASUREMENT,
        entity_category=_DIAG,
        icon="mdi:signal",
    )


def _count_sensor(icon):
    return sensor.sensor_schema(
        accuracy_decimals=0, state_class=STATE_CLASS_MEASUREMENT, icon=icon
    )


RADAR_ENTITIES = {
    # both models
    "presence": (
        binary_sensor.binary_sensor_schema(device_class=DEVICE_CLASS_OCCUPANCY),
        {CONF_NAME: "Room Presence"},
        "set_presence_binary_sensor",
    ),
    "firmware": (
        text_sensor_comp.text_sensor_schema(entity_category=_DIAG, icon="mdi:chip"),
        {CONF_NAME: "Radar Firmware"},
        "set_firmware_text_sensor",
    ),
    "target": (
        text_sensor_comp.text_sensor_schema(icon="mdi:motion-sensor"),
        {CONF_NAME: "Radar Target"},
        "set_target_text_sensor",
    ),
    "factory_reset": (
        button.button_schema(Satellite1RadarButton, entity_category=_DIAG, icon="mdi:factory"),
        {CONF_NAME: "Radar Factory Reset"},
        "set_factory_reset_button",
    ),
    "restart": (
        button.button_schema(Satellite1RadarButton, entity_category=_DIAG, icon="mdi:restart"),
        {CONF_NAME: "Radar Restart"},
        "set_restart_button",
    ),
    "tuner": (
        switch.switch_schema(
            Satellite1RadarTunerSwitch,
            entity_category=_DIAG,
            icon="mdi:tune-vertical",
            default_restore_mode="ALWAYS_OFF",
        ),
        {CONF_NAME: "Radar Tuner WebUI"},
        "set_tuner_switch",
    ),
    # LD2410
    "moving_distance": (
        _distance_sensor(),
        {CONF_NAME: "Radar Moving Distance"},
        "set_moving_distance_sensor",
    ),
    "still_distance": (
        _distance_sensor(),
        {CONF_NAME: "Radar Still Distance"},
        "set_still_distance_sensor",
    ),
    "moving_energy": (
        _energy_sensor(),
        {CONF_NAME: "Radar Moving Energy", CONF_DISABLED_BY_DEFAULT: True},
        "set_moving_energy_sensor",
    ),
    "still_energy": (
        _energy_sensor(),
        {CONF_NAME: "Radar Still Energy", CONF_DISABLED_BY_DEFAULT: True},
        "set_still_energy_sensor",
    ),
    "detection_distance": (
        _distance_sensor(entity_category=_DIAG),
        {CONF_NAME: "Radar Detection Distance", CONF_DISABLED_BY_DEFAULT: True},
        "set_detection_distance_sensor",
    ),
    "illuminance": (
        sensor.sensor_schema(
            device_class=DEVICE_CLASS_ILLUMINANCE,
            state_class=STATE_CLASS_MEASUREMENT,
            entity_category=_DIAG,
        ),
        {CONF_NAME: "Radar Illuminance", CONF_DISABLED_BY_DEFAULT: True},
        "set_illuminance_sensor",
    ),
    "update_sensors": (
        button.button_schema(
            Satellite1RadarButton, entity_category=_DIAG, icon="mdi:database-refresh"
        ),
        {CONF_NAME: "Radar Update Sensors"},
        "set_update_sensors_button",
    ),
    # LD2450
    "targets_total": (
        _count_sensor("mdi:account-multiple"),
        {CONF_NAME: "Radar Targets Total"},
        "set_targets_total_sensor",
    ),
    "targets_still": (
        _count_sensor("mdi:account"),
        {CONF_NAME: "Radar Targets Still"},
        "set_targets_still_sensor",
    ),
    "targets_moving": (
        _count_sensor("mdi:account-arrow-right"),
        {CONF_NAME: "Radar Targets Moving"},
        "set_targets_moving_sensor",
    ),
}
ZONE_KEYS = ("zone_1", "zone_2", "zone_3")
for _i, _key in enumerate(ZONE_KEYS):
    RADAR_ENTITIES[_key] = (
        text_sensor_comp.text_sensor_schema(icon="mdi:motion-sensor"),
        {CONF_NAME: f"Radar Zone {_i + 1}"},
        None,
    )

CONFIG_SCHEMA = cv.All(
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(Satellite1Radar),
            cv.GenerateID(CONF_LD2410_HTML_ID): cv.declare_id(cg.uint8),
            cv.GenerateID(CONF_LD2450_HTML_ID): cv.declare_id(cg.uint8),
            **{
                cv.Optional(key, default=default): schema
                for key, (schema, default, _) in RADAR_ENTITIES.items()
            },
        }
    )
    .extend(cv.COMPONENT_SCHEMA)
    .extend(uart.UART_DEVICE_SCHEMA),
    cv.only_with_framework(Framework.ESP_IDF),
    _consume_sockets,
)

def _final_validate(config):
    full_config = fv.full_config.get()[CONF_ESPHOME]
    if "web_server" not in full_config:
        mdns.COMPONENTS_WITH_MDNS_SERVICES = (
            *mdns.COMPONENTS_WITH_MDNS_SERVICES,
            "satellite1_radar",
        )
    return config

FINAL_VALIDATE_SCHEMA = _final_validate

async def to_code(config):
    include_builtin_idf_component("json")
    include_builtin_idf_component("esp_http_server")
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await uart.register_uart_device(var, config)

    # Expose lightweight tuner HTTP endpoint to Home Assistant device info
    # so HA can show the Web UI link without enabling full web_server component.
    cg.add_define("USE_WEBSERVER")
    cg.add_define("USE_WEBSERVER_PORT", 80)

    for key, (_, _, setter) in RADAR_ENTITIES.items():
        conf = config[key]
        if key in ZONE_KEYS:
            ent = await text_sensor_comp.new_text_sensor(conf)
            cg.add(var.set_zone_text_sensor(ZONE_KEYS.index(key), ent))
            continue
        if key == "presence":
            ent = await binary_sensor.new_binary_sensor(conf)
        elif key in ("firmware", "target"):
            ent = await text_sensor_comp.new_text_sensor(conf)
        elif key in ("factory_reset", "restart", "update_sensors"):
            ent = await button.new_button(conf)
        elif key == "tuner":
            ent = await switch.new_switch(conf)
        else:
            ent = await sensor.new_sensor(conf)
        cg.add(getattr(var, setter)(ent))

    base_dir = Path(__file__).parent
    ld2410_path = base_dir / "tuner_ui" / "radar_tuner_ld2410.html"
    ld2450_path = base_dir / "tuner_ui" / "radar_tuner_ld2450.html"

    ld2410_gz = gzip.compress(ld2410_path.read_bytes(), compresslevel=9)
    ld2450_gz = gzip.compress(ld2450_path.read_bytes(), compresslevel=9)

    ld2410_progmem = cg.progmem_array(
        config[CONF_LD2410_HTML_ID],
        tuple(map(HexInt, ld2410_gz)),
    )
    ld2450_progmem = cg.progmem_array(
        config[CONF_LD2450_HTML_ID],
        tuple(map(HexInt, ld2450_gz)),
    )

    cg.add(var.set_ld2410_html(ld2410_progmem, len(ld2410_gz)))
    cg.add(var.set_ld2450_html(ld2450_progmem, len(ld2450_gz)))
    return var
