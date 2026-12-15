import esphome.codegen as cg
import esphome.config_validation as cv
from esphome.components import esp32
from esphome.const import CONF_ID, CONF_PORT, CONF_UPDATE_INTERVAL
from esphome.core import CORE

DOMAIN = "mcz_maestro"
CONF_HOST = "host"

CODEOWNERS = ["@rmie"]

mcz_maestro_ns = cg.esphome_ns.namespace("mcz_maestro")
MaestroComponent = mcz_maestro_ns.class_("MaestroComponent", cg.Component)

CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(MaestroComponent),
        cv.Optional(CONF_HOST, default="192.168.120.1"): cv.string,
        cv.Optional(CONF_PORT, default=81): cv.int_range(1, 65535),
        cv.Optional(CONF_UPDATE_INTERVAL, default="15s"): cv.positive_time_period_milliseconds,
    }
).extend(cv.COMPONENT_SCHEMA)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)

    cg.add(var.set_host(config[CONF_HOST]))
    cg.add(var.set_port(config[CONF_PORT]))
    cg.add(var.set_update_interval(config[CONF_UPDATE_INTERVAL].total_milliseconds))

    if CORE.is_esp32:
        esp32.add_idf_component(name="espressif/esp_websocket_client", ref="^1.2.3")
        # esp-tls (pulled in transitively) needs mbedtls; keep the dep chain intact
        esp32.include_builtin_idf_component("esp_http_client")
