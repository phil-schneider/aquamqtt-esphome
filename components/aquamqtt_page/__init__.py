"""The page of web_server version 3 with two additions.

- A working switch between light and dark: the page of ESPHome only changes the color of the text, the background keeps
  the one of the browser, and it forgets the choice.
- Save and load the settings of the device.

Everything else is the page which comes with the installed ESPHome.
"""

import gzip
import json
from pathlib import Path
import re

import esphome.codegen as cg
from esphome.components import web_server, web_server_base
from esphome.components.web_server_base import CONF_WEB_SERVER_BASE_ID
import esphome.config_validation as cv
from esphome.const import CONF_ID, CONF_NAME, CONF_RAW_DATA_ID, CONF_VERSION
import esphome.final_validate as fv
from esphome.types import ConfigType

CODEOWNERS = ["@phil-schneider"]
DEPENDENCIES = ["web_server"]

aquamqtt_page_ns = cg.esphome_ns.namespace("aquamqtt_page")
WebPage = aquamqtt_page_ns.class_("WebPage", cg.Component)

STYLE = "<style>html{background:Canvas;color:CanvasText}</style>"
SCRIPTS = ("theme.js", "settings.js")

CONF_SETTINGS = "settings"

CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(WebPage),
        cv.GenerateID(CONF_WEB_SERVER_BASE_ID): cv.use_id(web_server_base.WebServerBase),
        # The settings which are saved and loaded, as in the addresses of web_server: domain/name
        cv.Optional(CONF_SETTINGS, default=[]): cv.ensure_list(cv.string_strict),
        cv.GenerateID(CONF_RAW_DATA_ID): cv.declare_id(cg.uint8),
    }
).extend(cv.COMPONENT_SCHEMA)


def _final_validate(config: ConfigType) -> None:
    if fv.full_config.get()["web_server"][CONF_VERSION] != 3:
        raise cv.Invalid("aquamqtt_page needs version 3 of web_server")
    for setting in config[CONF_SETTINGS]:
        domain, _, name = setting.partition("/")
        if name not in (entity.get(CONF_NAME) for entity in fv.full_config.get().get(domain, [])):
            raise cv.Invalid(f"There is no entity {setting}", [CONF_SETTINGS])


FINAL_VALIDATE_SCHEMA = _final_validate


def page(settings: list[str]) -> str:
    header = (Path(web_server.__file__).parent / "server_index_v3.h").read_text(encoding="utf-8")
    content = re.search(r"INDEX_GZ\[\][^{]*\{([^}]*)\}", header)
    if content is None:
        raise cv.Invalid("The page of this version of ESPHome is not known")
    html = gzip.decompress(bytes(int(byte, 0) for byte in content[1].split(",") if byte.strip())).decode()
    if html.count("</head>") != 1 or "<esp-app>" not in html:
        raise cv.Invalid("The page of this version of ESPHome is not known")
    scripts = "".join((Path(__file__).parent / name).read_text(encoding="utf-8") for name in SCRIPTS)
    placeholder = "const SETTINGS = [];"
    assert scripts.count(placeholder) == 1
    scripts = scripts.replace(placeholder, f"const SETTINGS = {json.dumps(settings)};".replace("</", "<\\/"))
    return html.replace("</head>", f"{STYLE}<script>{scripts}</script></head>")


async def to_code(config: ConfigType) -> None:
    content = cg.progmem_array(config[CONF_RAW_DATA_ID], list(gzip.compress(page(config[CONF_SETTINGS]).encode(), mtime=0)))
    base = await cg.get_variable(config[CONF_WEB_SERVER_BASE_ID])
    var = cg.new_Pvariable(config[CONF_ID], base, content, cg.RawExpression(f"sizeof({content})"))
    await cg.register_component(var, config)
