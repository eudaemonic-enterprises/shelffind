# Copyright 2026 Eudaemonic Enterprises Inc.
"""What the panel shows for a given state: a list of lines, each a list of (text, role) pieces.

Nothing here touches the terminal. A line never exceeds `cols - 1` cells.
"""
import re
import time
from dataclasses import dataclass
from pathlib import Path

from ..query import FILTER, split
from ..search import spans
from ..text import safe
from ..tui.report import format_role, grouped, human_size, page_mark, shorten_home, work_title
from ..tui.width import cells, clip, clip_start, take

SCOPE_LABELS = {"all": "ALL", "name": "NAMES", "text": "TEXT"}
SCOPE_BADGES = {"all": "badge.all", "name": "badge.name", "text": "badge.text"}
SIGNS = {
    True: {"marker": "▌", "crumb": " › ", "bar": "│", "bar_top": "╭", "bar_bot": "╰",
           "dots": "…", "dot": " · ", "chevron": "❯ ", "thumb": "┃", "track": "│"},
    False: {"marker": ">", "crumb": " > ", "bar": "|", "bar_top": "|", "bar_bot": "|",
            "dots": "...", "dot": " - ", "chevron": "> ", "thumb": "#", "track": "|"},
}
QUERY_TOKEN = re.compile(r'"[^"]*"?|\S+|\s+')
ACTION_KEYS = {
    "open": "open", "apps": "open-with", "reveal": "reveal",
    "copy": "copy", "address": "address", "passages": "passages",
}
HELP = [
    ("open", "open the document, at the page of the passage"),
    ("address", "put its address on the command line"),
    ("scope", "everything, names only, passages only"),
    ("passages", "the passages of the document; again, read the page"),
    ("actions", "everything that can be done with the result"),
    ("up", "move up"), ("down", "move down"),
    ("earlier-search", "recall an earlier search"),
    ("open-with", "open with another program"),
    ("reveal", "show in the file manager"),
    ("copy", "copy the address"),
    ("folder", "one folder or all"), ("format", "one format or all"), ("source", "one source or all"),
    ("exact", "the words exactly as typed, or approximately"),
    ("quit", "leave"),
]
HELP_EXTRAS = [
    ("alt-1..9", "open one of the nine best results at once"),
    ("ext: in: src: -word", "filter by format, folder, source or excluded word"),
]


@dataclass(frozen=True)
class Look:
    preview: int = 4
    help: bool = True
    unicode: bool = True
    home: str = ""                       # written as ~ in addresses
    keys: tuple = ()                     # (action, keys) pairs, for the hints and the help
    slow: tuple = ()                     # the places whose files come through a network
    pills: bool = False                  # solid coloured scope pills & surface bars (e.g. tokyo-night-moon)

    def sign(self, name):
        return SIGNS[self.unicode][name]

    def key(self, action):
        return dict(self.keys).get(action, "").split(" ")[0]


def width_of(pieces):
    return sum(cells(text) for text, _ in pieces)


def cut(pieces, width, dots="…"):
    """Keep the pieces that fit in `width` cells; end with `dots` when something was removed."""
    if width_of(pieces) <= width:
        return list(pieces)
    out, room = [], max(0, width - cells(dots))
    for text, role in pieces:
        if cells(text) <= room:
            out.append((text, role))
            room -= cells(text)
        else:
            head, _ = take(text, room)
            if head:
                out.append((head, role))
            break
    if width >= cells(dots):
        out.append((dots, out[-1][1] if out else None))
    return out


def fill(pieces, width):
    """Pad with spaces to exactly `width` cells."""
    missing = width - width_of(pieces)
    return list(pieces) + ([(" " * missing, None)] if missing > 0 else [])


def sides(left, right, width, dots="…"):
    """`left` at the start of the line and `right` at its end; the left part gives way."""
    right = cut(right, width, dots)
    left = cut(left, max(0, width - width_of(right) - (1 if right else 0)), dots)
    gap = width - width_of(left) - width_of(right)
    return left + [(" " * gap, None)] + right


def marked(text, ranges, role, hot="match"):
    """Text as pieces, the given ranges in the `hot` role."""
    out, position = [], 0
    for start, end in ranges:
        start, end = max(position, start), min(len(text), end)
        if start > position:
            out.append((text[position:start], role))
        if end > start:
            out.append((text[start:end], hot))
            position = end
    if position < len(text):
        out.append((text[position:], role))
    return out


def wrapped(pieces, width, lines, dots="…"):
    """Break pieces into at most `lines` lines of `width` cells, at spaces where possible."""
    words, apart = [], True                       # (text, role, joined to the previous word)
    for text, role in pieces:
        for run in re.findall(r"\s+|\S+", text):
            if run.isspace():
                apart = True
            else:
                words.append((run, role, not apart))
                apart = False
    out, current, used = [], [], 0
    for word, role, joined in words:
        space = 0 if not current or joined else 1
        gap = [(" ", None)] * space              # a space never takes the colour of a match
        if used + space + cells(word) > width and current:
            if len(out) == lines - 1:
                out.append(cut(current + gap + [(word, role)], width, dots))
                return out
            out.append(current)
            current, used, space, gap = [], 0, 0, []
        current.extend(gap + [(word, role)])
        used += space + cells(word)
    if current and len(out) < lines:
        out.append(cut(current, width, dots))
    return out


def crumbs(hit, look):
    """Where a result lives: its folders for a file; for a record of a source, what its title
    does not say already."""
    if hit["source"] != "files":
        parts = [hit.get("venue") if hit.get("title") else hit.get("byline"), hit.get("availability")]
        return look.sign("dot").join(safe(p) for p in parts if p)
    try:
        inner = Path(hit["path"]).relative_to(hit["root"]).parent.parts
    except ValueError:
        inner = ()
    return look.sign("crumb").join(safe(p) for p in (Path(hit["root"]).name, *inner))


def title(hit):
    """What names a result on its row: the work when a record tells it (authors, year, title),
    else the name of the file without its extension."""
    linked = work_title(hit)
    if linked:
        return linked
    name = safe(hit["name"])
    kind = hit.get("format") or ""
    if hit["source"] == "files" and kind and name.lower().endswith("." + kind):
        name = name[:-len(kind) - 1]
    return name


def label(hit):
    """The short word at the start of a row: the format of a file, the name of a source."""
    return safe((hit.get("format") or "file") if hit["source"] == "files" else hit["source"])


def _badge(text, role, look):
    if look.pills:
        return [(f" {text} ", role), (" ", None)]
    return [(f"[ {text} ] ", role)]


def _styled_query(shown, inside):
    """Highlight typed filters (`ext:`, `in:`, `src:`, `-word`, `"phrase"`) while preserving the cursor."""
    roles = ["prompt"] * len(shown)
    for match in QUERY_TOKEN.finditer(shown):
        token = match.group()
        if token.isspace():
            continue
        if token.startswith('"'):
            role = "query.phrase"
        elif FILTER.fullmatch(token):
            role = "query.filter"
        elif len(token) > 1 and token[0] == "-" and (token[1].isalnum() or token[1] == '"'):
            role = "query.exclude"
        else:
            role = "prompt"
        for i in range(match.start(), match.end()):
            roles[i] = role
    out = []

    def emit(start, end):
        if start >= end:
            return
        cur_start, cur_role = start, roles[start]
        for i in range(start + 1, end):
            if roles[i] != cur_role:
                out.append((shown[cur_start:i], cur_role))
                cur_start, cur_role = i, roles[i]
        out.append((shown[cur_start:end], cur_role))

    emit(0, min(inside, len(shown)))
    under = shown[inside:inside + 1] or " "
    out.append((under, "cursor"))
    emit(min(inside + 1, len(shown)), len(shown))
    return out


def row(hit, chosen, model, look, width, label_room=4, rank=0, place_cap=None):
    """One result. The nine best carry their rank, which Alt and that digit open at once."""
    base = "selected" if chosen else None
    first = (look.sign("marker") + " ", "marker") if chosen else \
        (f"{rank} " if 0 < rank < 10 else "  ", "hint")
    lead = [first, (clip(label(hit), label_room, "").ljust(label_room + 2), format_role(hit))]
    where = clip(page_mark(hit), 8).rjust(8)
    room = width - width_of(lead) - cells(where)
    name = title(hit)
    try:
        ranges = spans(name, split(model.query).words, hit.get("match") or "")
    except ValueError:
        ranges = []
    place = crumbs(hit, look)
    if room < 44 or not place:
        name_room = room
    elif place_cap is not None and room >= 92:
        # On wide terminals let long titles breathe instead of stopping at 72 columns,
        # while keeping the folder column aligned across visible rows.
        name_room = max(36, room - place_cap - 2)
    else:
        name_room = min(72, max(24, room * 3 // 5))
    name_pieces = fill(cut(marked(name, ranges, "title" if chosen else None), name_room, look.sign("dots")),
                       name_room)
    place_room = room - name_room - 2
    if place_room > 6:
        shorten = clip_start if hit["source"] == "files" else clip      # keep the deepest folders
        shown = shorten(place, place_room, look.sign("dots"))
        try:
            lit = spans(shown, split(model.query).words)
        except ValueError:
            lit = []
        folder_role = "folder.selected" if chosen else "folder"
        place_pieces = [("  ", None)] + fill(marked(shown, lit, folder_role), place_room)
    else:
        place_pieces = [(" " * max(0, room - name_room), None)]
    return fill(lead + name_pieces + place_pieces + [(where, "page")], width), base


def application_names(model):
    """The applications offered, by the names people know them by where these are known."""
    return model.app_names if len(model.app_names) == len(model.apps) else model.apps


def _help_lines(model, look, width, rows):
    keys_map = dict(look.keys)
    entries = [(keys_map.get(action, ""), text) for action, text in HELP] + HELP_EXTRAS
    if width >= 84 and len(entries) > rows:
        half = (len(entries) + 1) // 2
        left_col, right_col = entries[:half], entries[half:]
        col_w = (width - 3) // 2
        key_w = min(20, max(cells(k) for k, _ in entries) + 2)
        lines = []
        for idx in range(half):
            lk, lt = left_col[idx]
            left_pieces = fill(cut([("  ", None), (lk.ljust(key_w), "keycap"), (lt, "text")], col_w, look.sign("dots")), col_w)
            if idx < len(right_col):
                rk, rt = right_col[idx]
                right_pieces = cut([("  ", None), (rk.ljust(key_w), "keycap"), (rt, "text")], width - col_w - 1, look.sign("dots"))
                lines.append((left_pieces + [(look.sign("bar"), "rule")] + right_pieces, None))
            else:
                lines.append((left_pieces, None))
        model.help_scroll = max(0, min(model.help_scroll, max(0, len(lines) - rows)))
        return lines[model.help_scroll:model.help_scroll + rows]
    key_w = min(22, max(cells(k) for k, _ in entries) + 2)
    table = [[("  ", None), (k.ljust(key_w), "keycap"), (text, "text")] for k, text in entries]
    model.help_scroll = max(0, min(model.help_scroll, max(0, len(table) - rows)))
    return [(cut(line, width, look.sign("dots")), None) for line in table[model.help_scroll:model.help_scroll + rows]]


def _scrollbar(total, visible, first, bottom, look):
    """One-cell vertical scrollbar column for each visible list row."""
    thumb_len = max(1, min(visible, round(visible * visible / total)))
    span = max(0, visible - thumb_len)
    frac = first / max(1, total - visible)
    top = (span - round(frac * span)) if bottom else round(frac * span)
    return [(look.sign("thumb"), "scrollbar.thumb") if top <= i < top + thumb_len else (look.sign("track"), "scrollbar")
            for i in range(visible)]


def listing(model, look, width, rows):
    """At most `rows` rows of the list. Under a prompt at the bottom the best match is the
    lowest row."""
    if model.mode == "help":
        return _help_lines(model, look, width, rows)
    if model.mode == "apps":
        first = max(0, model.app - rows + 1)
        suffix = " (opens it by default)"
        lines = []
        for index, name in enumerate(application_names(model)[first:first + rows], first):
            chosen = index == model.app
            clean = safe(name)
            if clean.endswith(suffix):
                head = clip(clean[:-len(suffix)], max(1, width - 2 - cells(suffix)), look.sign("dots"))
                body = [(head, "title" if chosen else None), (suffix, "ok")]
            else:
                body = [(clip(clean, max(1, width - 2), look.sign("dots")), "title" if chosen else None)]
            lines.append((fill([((look.sign("marker") if chosen else " ") + " ", "marker")] + body, width),
                          "selected" if chosen else None))
        return lines
    if model.mode == "actions":
        first = max(0, model.action - rows + 1)
        lines = []
        for index, (text, effect) in enumerate(model.actions[first:first + rows], first):
            chosen = index == model.action
            action_name = ACTION_KEYS.get(effect[0])
            shortcut = look.key(action_name) if action_name else ""
            lead = [((look.sign("marker") if chosen else " ") + " ", "marker"),
                    (text, "title" if chosen else None)]
            right = [(shortcut + " ", "keycap" if chosen else "hint")] if shortcut and width >= 36 else []
            lines.append((sides(lead, right, width, look.sign("dots")), "selected" if chosen else None))
        return lines
    if model.mode == "passages":
        first = max(0, model.passage - rows + 1)
        lines = []
        for index, item in enumerate(model.passages[first:first + rows], first):
            chosen = index == model.passage
            lead = [((look.sign("marker") if chosen else " ") + " ", "marker"),
                    (clip(place(item), 9).ljust(10), "page")]
            text = [(safe(piece), role) for piece, role in marked(item["snippet"], item["marks"], None)]
            lines.append((fill(lead + cut(text, width - width_of(lead), look.sign("dots")), width),
                          "selected" if chosen else None))
        return lines                        # in the order of the pages, whichever side the prompt is
    if model.mode == "reading":
        lines = page_lines(model, width)
        model.scroll = max(0, min(model.scroll, max(0, len(lines) - rows)))
        return [([("  ", None)] + line, None) for line in lines[model.scroll:model.scroll + rows]]
    first = max(0, model.selected - rows + 1)
    shown = model.results[first:first + rows]
    has_bar = len(model.results) > rows and width >= 26
    row_width = width - 2 if has_bar else width
    room = max(4, min(8, max((cells(label(hit)) for hit in shown), default=4)))
    needed_place = max((cells(crumbs(hit, look)) for hit in shown), default=0)
    place_cap = min(max(24, needed_place), max(24, row_width * 2 // 5)) if needed_place else None
    lines = [row(hit, index == model.selected, model, look, row_width, room, index + 1, place_cap=place_cap)
             for index, hit in enumerate(shown, first)]
    ordered = lines[::-1] if model.bottom else lines
    if has_bar:
        rail = _scrollbar(len(model.results), len(ordered), first, model.bottom, look)
        ordered = [(pieces + [(" ", None), cell], base) for (pieces, base), cell in zip(ordered, rail)]
    return ordered


def place(item):
    """Where a passage is: its page, else its section, else its rank in the document."""
    if item.get("page"):
        return page_mark(item)
    return safe(item["section"]) if item.get("section") else f"part {item['part']}"


def page_lines(model, width):
    """The page being read, wrapped to the width, the words of the query lit. The lines are kept
    with the page, since a page is long and the frame is drawn at every key."""
    page, inner = model.reading, max(8, width - 2)
    cached = page.get("lines")
    if cached is None or cached[0] != inner:
        words, lines = split(model.query).words, []
        for raw in safe_lines(page["text"]):
            try:
                lit = spans(raw, words) if words else []
            except ValueError:
                lit = []
            lines.extend(wrapped(marked(raw, lit, "passage"), inner, 1000) or [[]])
        while lines and not lines[-1]:
            lines.pop()
        page["lines"] = cached = (inner, lines)
    return cached[1]


def safe_lines(text):
    """The lines of a page, cleaned, with runs of empty lines reduced to one."""
    previous = True
    for raw in text.replace("\f", "\n").split("\n"):
        line = safe(raw).rstrip()
        if line or not previous:
            yield line
        previous = not line


def _hint_spans(hints, look):
    dot = look.sign("dot")
    pieces = []
    for idx, (key_text, verb) in enumerate(hints):
        if idx:
            pieces.append((dot, "rule" if look.pills else "hint"))
        pieces.append((key_text, "keycap" if look.pills else "hint"))
        pieces.append((" " + verb, "hint"))
    return pieces


def header(model, look, width):
    """The name and the size of the collection; the key hints give way first."""
    dot = look.sign("dot")
    if model.mode in ("passages", "reading") and model.document:
        left = [(title(model.document), "title")]
        if model.mode == "passages":
            count = len(model.passages)
            left.append((f"{dot}{count} passage{'s' * (count != 1)}", "muted"))
            hints = [("open", "open at the page"), ("passages", "read"), ("quit", "back")]
        else:
            page = model.reading
            left.append((f"{dot}{place(page)}{dot}part {page['part']} of {page['parts']}", "muted"))
            hints = [("page-down", "next page"), ("open", "open here"), ("quit", "back")]
    else:
        left = [("ShelfFind", "title"), (f"  {grouped(model.files)} files", "muted")]
        extra = [c for c in model.channels if c not in (None, "files")]
        if extra:
            left.append((dot + ", ".join(safe(c) for c in extra), "muted"))
        if model.company:
            left.append((dot + model.company, "muted"))
        if model.notice:
            left.append((dot + model.notice, "warning"))
        hints = [("open", "open"), ("address", "address"), ("scope", "scope"), ("help", "keys")]
    left = cut(left, max(1, width * 2 // 3 if model.mode in ("passages", "reading") else width), look.sign("dots"))
    pairs = [(look.key(action), word) for action, word in hints if look.key(action)]
    pad_right = [(" ", None)] if look.pills and width >= 20 else []
    while pairs and width_of(left) + 3 + width_of(_hint_spans(pairs, look) + pad_right) > width:
        pairs.pop()
    right = (_hint_spans(pairs, look) + pad_right) if pairs else []
    return sides(left, right, width, look.sign("dots")), "bar"


def prompt(model, look, width):
    dot = look.sign("dot")
    if model.mode == "help":
        left = _badge("KEYS", "badge.help", look) + [("Key bindings and typed filters", "muted")]
        right = _hint_spans([("up/down", "scroll"), ("esc", "close")], look)
        return sides(left, right, width, look.sign("dots")), "prompt.bar"
    if model.mode == "apps":
        left = _badge("OPEN WITH", "badge.apps", look) + [
            (clip(safe(application_names(model)[model.app]) if model.apps else "", max(4, width - 16)), "prompt")]
        return sides(left, _hint_spans([("enter", "choose"), ("esc", "back")], look), width), "prompt.bar"
    if model.mode == "actions":
        left = _badge("ACTIONS", "badge.actions", look) + [
            (clip(title(model.hit()) if model.hit() else "", max(4, width - 14)), "prompt")]
        return sides(left, _hint_spans([("enter", "choose"), ("esc", "back")], look), width), "prompt.bar"
    if model.mode == "passages":
        left = _badge("PASSAGES", "badge.passages", look) + [(clip(safe(model.query), max(4, width // 2)), "prompt")]
        count = [(f"{model.passage + 1} of {len(model.passages)}", "count")] if model.passages else []
        return sides(left, count, width, look.sign("dots")), "prompt.bar"
    if model.mode == "reading":
        lines = len(page_lines(model, width))
        tag = clip(place(model.reading), max(6, min(20, width // 3)), look.sign("dots"))
        tag_text = tag if look.pills else tag.upper()
        left = _badge(tag_text, "badge.reading", look) + [(clip(safe(model.query), max(4, width // 2)), "prompt")]
        return sides(left, [(f"line {min(lines, model.scroll + 1)} of {lines}", "count")], width,
                     look.sign("dots")), "prompt.bar"
    where = model.options.get("where", "all")
    left = _badge(SCOPE_LABELS[where], SCOPE_BADGES[where], look)
    facets = [
        ("exact", True) if model.options.get("exact") else None,
        (Path(model.options["root"]).name, False) if model.options.get("root") else None,
        (model.options.get("fmt"), False) if model.options.get("fmt") else None,
        (model.options.get("source"), False) if model.options.get("source") else None,
    ]
    for item in facets:
        if item:
            facet, is_exact = item
            role = "chip.exact" if is_exact else "chip"
            if look.pills:
                left.extend([(f" {safe(facet)} ", role), (" ", None)])
            else:
                left.append((safe(facet) + " ", role))
    if look.pills:
        left.append((look.sign("chevron"), "chevron"))
    if model.message:
        status = [(safe(model.message), model.message_role)]
    elif model.busy:
        status = [("searching" + look.sign("dots"), "count")]
    elif model.results:
        took = f"{dot}{model.seconds * 1000:.0f} ms" if model.seconds is not None else ""
        status = [(f"{model.selected + 1} of {len(model.results)}{took}", "count")]
    else:
        status = []
    status = cut(status, max(0, width // 2), look.sign("dots"))
    if status and look.pills and width >= 20:
        status = status + [(" ", None)]
    room = max(4, width - width_of(left) - width_of(status) - 2)
    query, caret = model.query, model.caret
    start = caret                                   # show the part of the query around the cursor
    while start > 0 and cells(query[start - 1:caret]) < room - 1:
        start -= 1
    shown, _ = take(query[start:], room - 1 if caret == len(query) else room)
    inside = caret - start
    typed = _styled_query(shown, inside)
    if not query and look.pills and room > 14:
        hint = clip("Search names, folders, or passages", room - 2, look.sign("dots"))
        typed.append((hint, "placeholder"))
    return sides(left + typed, status, width, look.sign("dots")), "prompt.bar"


def address_of(hit, look):
    """The address of a file, written from the home folder when it lies there."""
    return shorten_home(hit["path"], look.home)


def _facts_line(facts, warnings, inner, look):
    """Render the preview metadata line, always reserving room for `warnings` (retracted/unverified)."""
    dot = look.sign("dot")
    warn_pieces = []
    for idx, flag in enumerate(warnings):
        if idx:
            warn_pieces.append((dot, "muted"))
        warn_pieces.append((flag, "error" if flag == "retracted" else "warning"))
    warn_w = (cells(dot) + width_of(warn_pieces)) if warn_pieces else 0
    budget = max(0, inner - warn_w) if warn_pieces else inner
    fact_pieces = []
    for text, role in facts:
        if not text:
            continue
        sep = [(dot, "muted")] if fact_pieces else []
        if width_of(fact_pieces) + width_of(sep) + cells(text) <= budget:
            fact_pieces.extend(sep + [(text, role)])
        else:
            rem = budget - width_of(fact_pieces) - width_of(sep)
            if rem > cells(look.sign("dots")):
                fact_pieces.extend(sep + [(clip(text, rem, look.sign("dots")), role)])
            break
    if warn_pieces:
        if fact_pieces:
            return fact_pieces + [(dot, "muted")] + warn_pieces
        return cut(warn_pieces, inner, look.sign("dots"))
    return fact_pieces


def preview(model, look, width, rows):
    """Under the prompt: the passage in its context, the address, and a line of facts."""
    if rows <= 0:
        return []
    inner = max(1, width - 2)
    hit = model.hit() if model.mode != "help" else None
    lines = []
    if model.mode == "passages" and model.passages:
        item = model.passages[model.passage]
        lead_label = [(place(item) + "  ", "page")]
        text = [(safe(piece), role) for piece, role in marked(item["snippet"], item["marks"], "passage")]
        indent = width_of(lead_label)
        for index, line in enumerate(wrapped(text, max(1, inner - indent), max(1, rows - 1), look.sign("dots"))):
            lines.append((lead_label if index == 0 else [(" " * indent, None)]) + line)
        if len(lines) < rows:
            lines.append([(clip_start(address_of(model.document, look), inner, look.sign("dots")), "path")])
    elif hit is None:
        if not model.query:
            lines.append([("Type a name, a few letters or a passage.", "muted")])
    else:
        facts = []
        if hit["source"] == "files":
            address = address_of(hit, look)
            if hit.get("size") is not None:
                facts.append((human_size(hit["size"]), "muted"))
            if hit.get("mtime"):
                stamp = time.localtime(hit["mtime"] / 1e9)
                facts.append((time.strftime("%Y-%m-%d", stamp), "muted"))
            if hit.get("copies"):
                facts.append((f"{len(hit['copies']) + 1} copies", "muted"))
            if hit.get("fast") and any(hit["path"].startswith(slow) for slow in look.slow):
                facts.append(("a copy on this disk", "ok"))
        else:
            address = look.sign("dot").join(safe(p) for p in (hit["source"], hit.get("byline"),
                                                                hit.get("availability")) if p)
        if hit.get("match"):
            facts.append((safe(hit["match"]), "muted"))
        if hit.get("notes"):
            facts.append((f"{hit['notes']} note{'s' * (hit['notes'] != 1)}", "accent"))
        warnings = [safe(flag) for flag in (hit.get("flags") or [])]
        passage_rows = max(0, rows - 2) if rows >= 3 else (1 if rows == 2 else 0)
        if hit.get("snippet") and passage_rows:
            where = page_mark(hit)
            lead_label = [(clip(where, 14) + "  ", "page")] if where else []
            text = [(safe(piece), role)
                    for piece, role in marked(hit["snippet"], hit.get("marks") or [], "passage")]
            indent = width_of(lead_label)
            for index, line in enumerate(wrapped(text, max(1, inner - indent), passage_rows, look.sign("dots"))):
                lines.append((lead_label if index == 0 else [(" " * indent, None)]) + line)
        if len(lines) < rows:
            lines.append([(clip_start(address, inner, look.sign("dots")), "path")])
        if len(lines) < rows:
            fact_line = _facts_line(facts, warnings, inner, look)
            if fact_line:
                lines.append(fact_line)
    used = lines[:rows]
    out = []
    for idx, line in enumerate(used):
        if look.pills and len(used) >= 2:
            glyph = look.sign("bar_top") if idx == 0 else (look.sign("bar_bot") if idx == len(used) - 1 else look.sign("bar"))
        else:
            glyph = look.sign("bar")
        out.append(([(glyph + " ", "gutter")] + line, None))
    out += [([], None)] * (rows - len(out))
    return out


def frame(model, cols, rows, look):
    """The whole panel: `rows` lines of at most `cols - 1` cells. What is shown is kept together
    next to the prompt; the unused lines of the band stay empty on the far side."""
    width = max(1, cols - 1)
    below = 0 if model.mode in ("help", "reading") else min(look.preview, max(0, rows - 5))
    top = 1 if look.help and rows - below >= 4 else 0
    body = max(1, rows - top - 1 - below)
    model.page = max(1, body - 1)           # the step of PgUp and PgDn follows the list shown
    parts = {
        "header": [header(model, look, width)] if top else [],
        "list": listing(model, look, width, body),
        "prompt": [prompt(model, look, width)],
        "preview": preview(model, look, width, below),
    }
    order = ("header", "list", "prompt", "preview") if model.bottom else ("prompt", "list", "preview", "header")
    lines = [line for name in order for line in parts[name]]
    empty = [([], None)] * max(0, rows - len(lines))
    lines = empty + lines if model.bottom else lines + empty
    return [(cut(pieces, width, look.sign("dots")), base) for pieces, base in lines][:rows]


def plain(lines):
    """The text of a frame without its roles, for tests and for reading."""
    return ["".join(text for text, _ in pieces).rstrip() for pieces, _ in lines]
