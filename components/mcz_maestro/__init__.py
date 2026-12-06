import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import binary_sensor, esp32
from esphome.const import CONF_ID, CONF_PORT, CONF_UPDATE_INTERVAL
from esphome.core import CORE

DOMAIN = "mcz_maestro"
CONF_HOST = "host"

CONF_HA_API_HOST = "ha_api_host"
CONF_HA_API_PORT = "ha_api_port"
CONF_HA_TOKEN = "ha_token"
CONF_HA_POLL_INTERVAL = "ha_poll_interval"
CONF_HA_CONNECTED = "ha_connected"
CONF_HA_CONNECTED_ENTITY = "ha_connected_entity"
CONF_HA_RELEASED_ENTITY = "ha_released_entity"
CONF_AUTO_TAKEOVER = "auto_takeover"

CODEOWNERS = ["@rmie"]

mcz_maestro_ns = cg.esphome_ns.namespace("mcz_maestro")
MaestroComponent = mcz_maestro_ns.class_("MaestroComponent", cg.Component)

CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(MaestroComponent),
        cv.Optional(CONF_HOST, default="192.168.120.1"): cv.string,
        cv.Optional(CONF_PORT, default=81): cv.int_range(1, 65535),
        cv.Optional(CONF_UPDATE_INTERVAL, default="15s"): cv.positive_time_period_milliseconds,
        cv.Optional(CONF_HA_API_HOST): cv.string,
        cv.Optional(CONF_HA_API_PORT, default=8123): cv.int_range(1, 65535),
        cv.Optional(CONF_HA_TOKEN): cv.string,
        cv.Optional(CONF_HA_POLL_INTERVAL, default="5s"): cv.positive_time_period_milliseconds,
        cv.Optional(CONF_HA_CONNECTED): binary_sensor.binary_sensor_schema(),
        cv.Optional(CONF_HA_CONNECTED_ENTITY, default="binary_sensor.mcz_stove_connected"): cv.string,
        cv.Optional(CONF_HA_RELEASED_ENTITY, default="binary_sensor.mcz_stove_released"): cv.string,
        cv.Optional(CONF_AUTO_TAKEOVER, default=False): cv.boolean,
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)

    cg.add(var.set_host(config[CONF_HOST]))
    cg.add(var.set_port(config[CONF_PORT]))
    cg.add(var.set_update_interval(config[CONF_UPDATE_INTERVAL].total_milliseconds))

    if CONF_HA_API_HOST in config:
        cg.add(var.set_ha_api(config[CONF_HA_API_HOST], config[CONF_HA_API_PORT], config.get(CONF_HA_TOKEN, "")))
        cg.add(var.set_ha_poll_interval(config[CONF_HA_POLL_INTERVAL].total_milliseconds))
        cg.add(var.set_ha_entities(config[CONF_HA_CONNECTED_ENTITY], config[CONF_HA_RELEASED_ENTITY]))
    if CONF_HA_CONNECTED in config:
        sens = await binary_sensor.new_binary_sensor(config[CONF_HA_CONNECTED])
        cg.add(var.set_ha_connected_binary_sensor(sens))
    cg.add(var.set_auto_takeover(config[CONF_AUTO_TAKEOVER]))

    if CORE.is_esp32:
        esp32.add_idf_component(name="espressif/esp_websocket_client", ref="^1.2.3")
        esp32.include_builtin_idf_component("esp_http_client")
