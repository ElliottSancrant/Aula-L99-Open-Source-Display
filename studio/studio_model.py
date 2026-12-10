"""Portable projects and the RAM layout shared by L99 Studio and its compiler."""

import base64
import binascii
import hashlib
import io
import json
import re
from urllib.parse import urlsplit

from studio_codex import is_codex_source, thread_slot


PAGE_NUMBERS = (1, 24, 29)
COMMAND, COOKIE = 0x0600, 0x5354
SIGNATURE_ADDRESS = COMMAND + 2
TEXT_WORDS = 20
MAX_WIDGETS = 32
NATIVE = frozenset(("settings", "display", "lighting", "music", "stats", "memo",
                    "keypad", "calculator", "touchpad", "gif", "factory-menu"))
MEDIA = {"mute": 0xad, "volumedown": 0xae, "volumeup": 0xaf,
         "next": 0xb0, "previous": 0xb1, "playpause": 0xb3}
ICONS = frozenset(("chat", "gamepad", "calculator", "clock", "music", "keyboard",
                   "bolt", "settings", "grid", "monitor", "folder", "activity", "external",
                   "globe", "layers", "terminal", "home", "sun", "moon", "play", "note",
                   "arrow", "heart", "headphones", "sliders"))
PNG_PREFIX = "data:image/png;base64,"
MAX_IMAGE_BYTES = 2 * 1024 * 1024


def command_id(page_index, widget_index):
    return 0x5100 + page_index * MAX_WIDGETS + widget_index


def local_page(page):
    return all(w["type"] != "value" and w.get("action", {}).get("type", "none")
               in ("none", "native", "page") for w in page["widgets"])


def value_address(page_index, widget_index):
    return 0x0800 + (page_index * MAX_WIDGETS + widget_index) * TEXT_WORDS


def _obj(value, field):
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object.")
    return value


def _string(value, field, limit, *, optional=False):
    if not isinstance(value, str) or len(value) > limit or (not optional and not value.strip()):
        raise ValueError(f"{field} must be text of at most {limit} characters.")
    if any(ord(c) < 32 or ord(c) == 127 or 0xd800 <= ord(c) <= 0xdfff for c in value):
        raise ValueError(f"{field} contains an unsupported character.")
    return value


def _identifier(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError(f"{field} needs an ID using letters, digits, hyphens or underscores.")
    return value


def _color(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError(f"{field} needs a six-digit hex color.")
    return value.lower()


def _integer(value, field, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{field} must be a whole number between {low} and {high}.")
    return value


def _binding_name(value):
    name = _string(value, "Connection name", 80).strip()
    if any(c in name for c in "/\\:"):
        raise ValueError("Use a connection name. Choose its local file in Connections.")
    return name


def _web_url(value):
    if any(c.isspace() for c in value) or "\\" in value:
        raise ValueError("Use a complete web address without spaces.")
    try:
        url = urlsplit(value)
        valid = (url.scheme.lower() in ("http", "https") and url.hostname
                 and url.username is None and url.password is None)
        _ = url.port
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Use an http or https address with a hostname.")
    return value


def _action(raw):
    raw = _obj(raw, "Button action")
    kind = raw.get("type")
    target = _string(raw.get("target", ""), "Button target", 2048, optional=True).strip()
    if kind == "none":
        target = ""
    elif kind == "native":
        if target not in NATIVE:
            raise ValueError("Choose a built-in L99 tool.")
    elif kind == "page":
        target = _identifier(target, "Destination page")
    elif kind in ("app", "focus"):
        target = _binding_name(target)
    elif kind == "counter":
        target = _string(target, "Counter name", 80).strip()
    elif kind == "event":
        target = _string(target, "Event name", 80).strip()
    elif kind == "media":
        if target not in MEDIA:
            raise ValueError("Choose a playback or volume control.")
    elif kind == "steam":
        if not re.fullmatch(r"[1-9][0-9]{0,9}", target) or int(target) > 4294967295:
            raise ValueError("Steam needs the numeric app ID from the game's store link.")
    elif kind == "discord":
        if target and not re.fullmatch(
                r"https://discord\.com/channels/(?:@me|[0-9]{1,20})(?:/[0-9]{1,20}){0,2}/?", target):
            raise ValueError("Paste a Discord channel link or leave it blank for Discord Home.")
    elif kind == "url":
        target = _web_url(target)
    else:
        raise ValueError("Choose a supported button action.")
    return {"type": kind, "target": target}


def _source(raw):
    raw = _obj(raw, "Live value source")
    kind, target = raw.get("type"), raw.get("target", "")
    if kind == "clock":
        if target not in ("", "HH:mm", "HH:mm:ss", "date"):
            raise ValueError("Choose a supported clock format.")
        return {"type": kind, "target": target or "HH:mm"}
    if kind == "counter":
        return {"type": kind, "target": _string(target, "Counter name", 80).strip()}
    if kind not in ("text", "json", "running"):
        raise ValueError("Choose a clock, app status, text file or JSON field.")
    source = {"type": kind, "target": _binding_name(target)}
    if kind == "json":
        key = _string(raw.get("key", ""), "JSON field", 180, optional=True).strip()
        if key and any(not item for item in key.split(".")):
            raise ValueError("Separate JSON keys with single dots, for example player.score.")
        source["key"] = key
    return source


def _png(value):
    from PIL import Image
    if (not isinstance(value, str) or not value.startswith(PNG_PREFIX)
            or len(value) - len(PNG_PREFIX) > 4 * ((MAX_IMAGE_BYTES + 2) // 3)):
        raise ValueError("Select a PNG image of 2 MiB or less.")
    try:
        raw = base64.b64decode(value[len(PNG_PREFIX):], validate=True)
        if len(raw) > MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds 2 MiB.")
        with Image.open(io.BytesIO(raw), formats=("PNG",)) as image:
            if image.width * image.height > 4_000_000:
                raise ValueError("Resize the image to four megapixels or less.")
            if getattr(image, "is_animated", False):
                raise ValueError("Choose a still PNG for the image widget.")
            image.verify()
    except (binascii.Error, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("The image could not be read as a PNG.") from exc
    return value


def _widget(raw):
    raw = _obj(raw, "Widget")
    kind = raw.get("type")
    if kind not in ("label", "button", "value", "image"):
        raise ValueError("Choose a supported widget type.")
    x = _integer(raw.get("x"), "Left", 0, 319)
    y = _integer(raw.get("y"), "Top", 0, 479)
    widget = {
        "id": _identifier(raw.get("id"), "Widget"), "type": kind,
        "x": x, "y": y,
        "w": _integer(raw.get("w"), "Width", 1, 320-x),
        "h": _integer(raw.get("h"), "Height", 1, 480-y),
        "label": _string(raw.get("label", ""), "Label", 200, optional=True),
        "size": _integer(raw.get("size", 20), "Font size", 8, 72),
        "color": _color(raw.get("color", "#26333f"), "Widget background"),
        "textColor": _color(raw.get("textColor", "#ffffff"), "Text color"),
    }
    icon = raw.get("icon", "")
    if icon:
        if not isinstance(icon, str) or icon not in ICONS:
            raise ValueError("Choose a Studio icon.")
        widget["icon"] = icon
    if kind == "button":
        widget["action"] = _action(raw.get("action"))
    elif kind == "value":
        if widget["w"] < 32 or widget["h"] < 44:
            raise ValueError("A live value needs at least 32 × 44 pixels.")
        widget["source"] = _source(raw.get("source"))
        if "action" in raw:
            action = _action(raw["action"])
            if action["type"] == "page":
                widget["action"] = action
            elif (action["type"] == "event" and is_codex_source(widget["source"])
                  and thread_slot(action["target"]) is not None
                  and widget["source"]["key"].startswith(f'threads.{thread_slot(action["target"])}.')):
                widget["action"] = action
            else:
                raise ValueError("Choose a page or the matching Codex thread for this live value.")
    elif kind == "image":
        widget["image"] = _png(raw.get("image"))
    if kind in ("button", "value") and "textAlign" in raw:
        if raw["textAlign"] != "center":
            raise ValueError("Choose a supported text alignment.")
        widget["textAlign"] = "center"
    return widget


def required_bindings(project):
    """Map portable connection names to the type of local file they require."""
    result = {}
    for page in project["pages"]:
        for widget in page["widgets"]:
            definition = widget.get("source") or widget.get("action") or {}
            kind = definition.get("type")
            if kind in ("running", "focus"):
                kind = "app"
            if kind in ("app", "text", "json"):
                name = definition["target"]
                if name in result and result[name] != kind:
                    raise ValueError(f"Use different connection names for the two types of “{name}”.")
                result[name] = kind
    return result


def validate_project(raw):
    """Validate portable data from disk or the editor and return its canonical form."""
    raw = _obj(raw, "Project")
    if type(raw.get("version")) is not int or raw["version"] != 1:
        raise ValueError("This project needs L99 Studio project format 1.")
    pages = raw.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= len(PAGE_NUMBERS):
        raise ValueError("Create one to three pages, starting with Home.")
    result = {"version": 1, "name": _string(raw.get("name"), "Project name", 100), "pages": []}
    page_ids = set()
    for raw_page in pages:
        page = _obj(raw_page, "Page")
        page_id = _identifier(page.get("id"), "Page")
        if page_id in page_ids:
            raise ValueError("Each page needs a unique ID.")
        page_ids.add(page_id)
        widgets = page.get("widgets")
        if not isinstance(widgets, list) or len(widgets) > MAX_WIDGETS:
            raise ValueError(f"Each page can contain up to {MAX_WIDGETS} widgets.")
        normalized = []
        seen = set()
        for raw_widget in widgets:
            w = _widget(raw_widget)
            if w["id"] in seen:
                raise ValueError("Each widget on a page needs a unique ID.")
            seen.add(w["id"])
            normalized.append(w)
        result["pages"].append({
            "id": page_id, "name": _string(page.get("name"), "Page name", 80),
            "background": _color(page.get("background", "#10161f"), "Page background"),
            "widgets": normalized,
        })
    for page in result["pages"]:
        for w in page["widgets"]:
            action = w.get("action", {})
            if action.get("type") == "page" and action["target"] not in page_ids:
                raise ValueError(f"“{w['label']}” refers to a missing destination page.")
            if action == {"type":"native", "target":"factory-menu"} and len(page_ids) == len(PAGE_NUMBERS):
                raise ValueError("The factory menu needs one display page. Use up to two custom pages with it.")
    required_bindings(result)
    return result


def project_digest(project):
    normalized = validate_project(project)
    data = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def project_signature(project):
    digest = project_digest(project)
    return tuple(int(digest[i:i+4], 16) or 1 for i in (0, 4))
