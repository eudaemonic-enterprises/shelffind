# Copyright 2026 Eudaemonic Enterprises Inc.
"""Colours by role. A theme maps roles (title, match, selected ...) to styles written as text,
for instance "bold yellow", "bright-black", "#e0af68 on #1f2335" or "reverse"."""
import re
from dataclasses import dataclass, replace

NAMES = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]
ATTRIBUTES = {"bold": 1, "dim": 2, "italic": 3, "underline": 4, "reverse": 7}

# The default theme uses the sixteen colours of the terminal itself, so the panel always
# agrees with the colour scheme the user has chosen there.
TERMINAL = {
    "text": "",
    "title": "bold",
    "muted": "bright-black",
    "hint": "bright-black",
    "accent": "cyan",
    "match": "bold yellow",
    "selected": "on bright-black",
    "marker": "bold cyan",
    "folder": "bright-black",
    "folder.selected": "bright-black",
    "page": "green",
    "kind": "bright-black",
    "scope": "bold cyan",
    "prompt": "bold",
    "cursor": "reverse",
    "count": "bright-black",
    "rule": "bright-black",
    "gutter": "bright-black",
    "scrollbar": "bright-black",
    "scrollbar.thumb": "cyan",
    "bar": "",
    "prompt.bar": "",
    "badge.all": "bold cyan",
    "badge.name": "bold green",
    "badge.text": "bold magenta",
    "badge.passages": "bold yellow",
    "badge.actions": "bold cyan",
    "badge.apps": "bold cyan",
    "badge.reading": "bold green",
    "badge.help": "bold cyan",
    "chip": "cyan",
    "chip.exact": "bold yellow",
    "query.filter": "cyan",
    "query.exclude": "red",
    "query.phrase": "yellow",
    "chevron": "bold cyan",
    "placeholder": "bright-black",
    "keycap": "cyan",
    "section": "bold cyan",
    "bar.fill": "green",
    "bar.track": "bright-black",
    "passage": "",
    "path": "bright-black",
    "ok": "green",
    "warning": "yellow",
    "error": "bold red",
    "format.pdf": "red",
    "format.djvu": "blue",
    "format.epub": "green",
    "format.ps": "magenta",
    "format.text": "yellow",
    "format.doc": "cyan",
    "format.web": "magenta",
    "format.other": "bright-black",
    "format.source": "cyan",
}

# Handcrafted for Tokyo Night Moon (#222436 canvas, #c8d3f5 ink, #2f334d highlight, #1b1d2b bars).
# Every foreground/background text pairing is verified to meet WCAG AA (>= 4.5:1) or AAA (>= 7:1).
TOKYO_NIGHT_MOON = {
    "text": "#c8d3f5",
    "title": "bold #c8d3f5",
    "muted": "#828bb8",
    "hint": "#636da6",
    "accent": "#86e1fc",
    "match": "bold #ffc777",
    "selected": "on #2f334d",
    "marker": "bold #82aaff",
    "folder": "#828bb8",
    "folder.selected": "#a9b8e8",
    "page": "#4fd6be",
    "kind": "#828bb8",
    "scope": "bold #82aaff",
    "prompt": "bold #c8d3f5",
    "cursor": "#1e2030 on #c8d3f5",
    "count": "#828bb8",
    "rule": "#3b4261",
    "gutter": "#444a73",
    "scrollbar": "#3b4261",
    "scrollbar.thumb": "#636da6",
    "bar": "on #1b1d2b",
    "prompt.bar": "on #1b1d2b",
    "badge.all": "bold #1e2030 on #82aaff",
    "badge.name": "bold #1e2030 on #c3e88d",
    "badge.text": "bold #1e2030 on #c099ff",
    "badge.passages": "bold #1e2030 on #ffc777",
    "badge.actions": "bold #1e2030 on #86e1fc",
    "badge.apps": "bold #1e2030 on #86e1fc",
    "badge.reading": "bold #1e2030 on #4fd6be",
    "badge.help": "bold #1e2030 on #4fd6be",
    "chip": "#86e1fc on #2f334d",
    "chip.exact": "bold #ff966c on #2f334d",
    "query.filter": "#4fd6be",
    "query.exclude": "#ff757f",
    "query.phrase": "#ffc777",
    "chevron": "bold #82aaff",
    "placeholder": "italic #636da6",
    "keycap": "#86e1fc",
    "section": "bold #82aaff",
    "bar.fill": "#c3e88d",
    "bar.track": "#3b4261",
    "passage": "#c8d3f5",
    "path": "#828bb8",
    "ok": "#c3e88d",
    "warning": "#ffc777",
    "error": "bold #ff757f",
    "format.pdf": "#ff757f",
    "format.djvu": "#82aaff",
    "format.epub": "#c3e88d",
    "format.ps": "#c099ff",
    "format.text": "#ffc777",
    "format.doc": "#4fd6be",
    "format.web": "#ff966c",
    "format.other": "#828bb8",
    "format.source": "#86e1fc",
}

# Light companion for Tokyo Night Day (#e1e2e7 canvas, #343b58 ink, #d0d5e3 highlight).
TOKYO_NIGHT_DAY = {
    "text": "#343b58",
    "title": "bold #343b58",
    "muted": "#565f89",
    "hint": "#6b739c",
    "accent": "#005575",
    "match": "bold #6e4a0d",
    "selected": "on #d0d5e3",
    "marker": "bold #1f5dc2",
    "folder": "#565f89",
    "folder.selected": "#3d4668",
    "page": "#075c4b",
    "kind": "#565f89",
    "scope": "bold #1f5dc2",
    "prompt": "bold #343b58",
    "cursor": "#f5f6fa on #343b58",
    "count": "#565f89",
    "rule": "#b4b8cc",
    "gutter": "#9fa4bc",
    "scrollbar": "#b4b8cc",
    "scrollbar.thumb": "#6b739c",
    "bar": "on #d5d7e0",
    "prompt.bar": "on #d5d7e0",
    "badge.all": "bold #f5f6fa on #1f5dc2",
    "badge.name": "bold #f5f6fa on #2c5c1a",
    "badge.text": "bold #f5f6fa on #652bb5",
    "badge.passages": "bold #f5f6fa on #6e4a0d",
    "badge.actions": "bold #f5f6fa on #005575",
    "badge.apps": "bold #f5f6fa on #005575",
    "badge.reading": "bold #f5f6fa on #075c4b",
    "badge.help": "bold #f5f6fa on #075c4b",
    "chip": "#005575 on #c4c8da",
    "chip.exact": "bold #8c4200 on #c4c8da",
    "query.filter": "#075c4b",
    "query.exclude": "#a81845",
    "query.phrase": "#6e4a0d",
    "chevron": "bold #1f5dc2",
    "placeholder": "italic #6b739c",
    "keycap": "#005575",
    "section": "bold #1f5dc2",
    "bar.fill": "#2c5c1a",
    "bar.track": "#b4b8cc",
    "passage": "#343b58",
    "path": "#565f89",
    "ok": "#2c5c1a",
    "warning": "#6e4a0d",
    "error": "bold #a81845",
    "format.pdf": "#a81845",
    "format.djvu": "#1f5dc2",
    "format.epub": "#2c5c1a",
    "format.ps": "#652bb5",
    "format.text": "#6e4a0d",
    "format.doc": "#075c4b",
    "format.web": "#8c4200",
    "format.other": "#565f89",
    "format.source": "#005575",
}

ROLE_FALLBACKS = {
    "bar": "text",
    "prompt.bar": "bar",
    "folder.selected": "folder",
    "gutter": "rule",
    "scrollbar": "rule",
    "scrollbar.thumb": "hint",
    "badge.all": "scope",
    "badge.name": "badge.all",
    "badge.text": "badge.all",
    "badge.passages": "badge.all",
    "badge.actions": "badge.all",
    "badge.apps": "badge.actions",
    "badge.reading": "badge.all",
    "badge.help": "badge.reading",
    "chip": "accent",
    "chip.exact": "warning",
    "query.filter": "accent",
    "query.exclude": "error",
    "query.phrase": "match",
    "chevron": "marker",
    "placeholder": "hint",
    "keycap": "accent",
    "section": "title",
    "bar.fill": "ok",
    "bar.track": "rule",
    "format.doc": "format.text",
    "format.web": "format.text",
}

KNOWN_ROLES = frozenset(TERMINAL)

THEMES = {
    "terminal": TERMINAL,
    "tokyo-night-moon": TOKYO_NIGHT_MOON,
    "tokyo-night-day": TOKYO_NIGHT_DAY,
    "plain": {role: ("reverse" if role in ("selected", "cursor") else
                     "bold" if role in ("title", "match", "prompt", "scope", "marker", "error",
                                        "section", "chevron", "badge.all", "badge.name", "badge.text",
                                        "badge.passages", "badge.actions", "badge.apps", "badge.reading",
                                        "badge.help", "chip.exact") else "")
              for role in TERMINAL},
}


@dataclass(frozen=True)
class Style:
    fg: object = None       # None, an index 0..15, or an (r, g, b) triple
    bg: object = None
    attributes: frozenset = frozenset()

    def over(self, base):
        """This style laid over `base`: what it leaves unset shows the base through. Text that
        would take the colour of its own background falls back to the base foreground."""
        fg = self.fg if self.fg is not None else base.fg
        bg = self.bg if self.bg is not None else base.bg
        if fg is not None and fg == bg:
            fg = base.fg if base.fg != bg else None
        return Style(fg, bg, self.attributes | base.attributes)


def colour(word):
    if re.fullmatch(r"#[0-9a-fA-F]{6}", word):
        return tuple(int(word[i:i + 2], 16) for i in (1, 3, 5))
    bright = word.startswith("bright-")
    name = word[7:] if bright else word
    if name in NAMES:
        return NAMES.index(name) + (8 if bright else 0)
    raise ValueError(f"Unknown colour: {word}")


def parse(spec):
    """Read a style such as "bold yellow on #202020"."""
    style, background = Style(), False
    for word in str(spec).lower().split():
        if word == "on":
            background = True
        elif word in ATTRIBUTES:
            style = replace(style, attributes=style.attributes | {word})
        elif word in ("default", "none"):
            background = False
        elif background:
            style, background = replace(style, bg=colour(word)), False
        else:
            style = replace(style, fg=colour(word))
    return style


def depth(environ, terminal=True):
    """How many colours may be used: 0, 16, 256 or 2**24."""
    if not terminal or environ.get("NO_COLOR") or environ.get("TERM", "dumb") == "dumb":
        return 0
    if environ.get("COLORTERM", "").lower() in ("truecolor", "24bit"):
        return 1 << 24
    return 256 if "256" in environ.get("TERM", "") else 16


def nearest(rgb):
    """The closest of the 256 indexed colours to a full colour."""
    r, g, b = rgb
    if abs(r - g) < 10 and abs(g - b) < 10:
        level = round((r + g + b) / 3)
        return 16 if level < 8 else 231 if level > 238 else 232 + round((level - 8) / 10)
    scale = lambda v: 0 if v < 48 else 1 if v < 115 else (v - 35) // 40
    return 16 + 36 * scale(r) + 6 * scale(g) + scale(b)


def sixteen(rgb):
    r, g, b = rgb
    bright = max(r, g, b) > 170
    code = (r > 100) | ((g > 100) << 1) | ((b > 100) << 2)
    return code + (8 if bright and code else 0)


def resolve_roles(roles=None, custom=None, seen=frozenset()):
    """Resolve a theme table, applying optional `base` inheritance and `ROLE_FALLBACKS`."""
    raw = dict(roles or {})
    base_name = raw.pop("base", None)
    if base_name is not None:
        if base_name in seen:
            raise ValueError(f"Theme inheritance cycle involving {base_name}")
        if custom and base_name in custom:
            ground = resolve_roles(custom[base_name], custom, seen | {base_name})
        elif base_name in THEMES:
            ground = dict(THEMES[base_name])
        else:
            raise ValueError(f"Unknown base theme: {base_name}")
    else:
        ground = dict(TERMINAL)

    merged = dict(ground)
    if base_name is None and raw:
        # A custom theme without an explicit `base` lets derived roles inherit from its own
        # core roles (for example `badge.all` from `scope`, `folder.selected` from `folder`).
        for role in KNOWN_ROLES:
            if role in raw:
                continue
            parent = ROLE_FALLBACKS.get(role)
            while parent:
                if parent in raw:
                    merged[role] = raw[parent]
                    break
                parent = ROLE_FALLBACKS.get(parent)
    merged.update(raw)
    return merged


class Theme:
    def __init__(self, roles=None, colours=1 << 24, custom=None):
        merged = resolve_roles(roles, custom)
        self.colours = colours
        self.styles = {role: parse(spec) for role, spec in merged.items()}
        self.cache = {}

    def style(self, role):
        return self.styles.get(role) or self.styles["text"]

    def _colour(self, value, background):
        if isinstance(value, tuple):
            if self.colours >= 1 << 24:
                return f"{48 if background else 38};2;{value[0]};{value[1]};{value[2]}"
            if self.colours >= 256:
                return f"{48 if background else 38};5;{nearest(value)}"
            value = sixteen(value)
        base = (40 if background else 30) if value < 8 else (100 if background else 90)
        return str(base + value % 8)

    def sgr(self, style):
        """The escape sequence that sets exactly this style, starting from a reset."""
        if self.colours == 0:
            style = Style(attributes=style.attributes & {"bold", "underline", "reverse"})
        found = self.cache.get(style)
        if found is None:
            codes = ["0"] + [str(ATTRIBUTES[a]) for a in sorted(style.attributes)]
            if style.fg is not None:
                codes.append(self._colour(style.fg, False))
            if style.bg is not None:
                codes.append(self._colour(style.bg, True))
            found = self.cache[style] = "\x1b[" + ";".join(codes) + "m"
        return found

    def render(self, spans, base=None):
        """Turn [(text, role), ...] into a string with its escape sequences."""
        ground = self.style(base) if base else Style()
        out, previous = [], None
        for text, role in spans:
            if not text:
                continue
            current = self.style(role).over(ground) if role else ground
            if current != previous:
                out.append(self.sgr(current))
                previous = current
            out.append(text)
        if out:
            out.append("\x1b[0m")
        return "".join(out)


def theme(name, custom, environ, terminal=True):
    """The theme called `name`: a built-in one, or a table of roles from the settings."""
    colours = depth(environ, terminal)
    if name in (custom or {}):
        resolved = resolve_roles(custom[name], custom, frozenset({name}))
        if colours == 0:
            # Validate role specs even when output has no colour, then use the plain theme so
            # selection and cursor stay visible in reverse video under NO_COLOR / TERM=dumb.
            for spec in resolved.values():
                parse(spec)
            return Theme(THEMES["plain"], 0)
        return Theme(resolved, colours)
    if name not in THEMES:
        raise ValueError(f"Unknown theme: {name}")
    return Theme(THEMES["plain" if colours == 0 else name], colours)
