# Copyright 2026 Eudaemonic Enterprises Inc.
"""What the commands print at a terminal: themed tables, results with colours and links, live
indexing progress, and styled reports. A pipe always receives the plain forms instead."""
import re
import time
from pathlib import Path

from .. import config
from ..query import split
from ..search import spans
from ..text import safe
from . import style
from .width import cells, clip, clip_start

LINK, UNLINK = "\x1b]8;;{}\x1b\\", "\x1b]8;;\x1b\\"
STATES = {"read": ("indexed", "needs-ocr", "covered"), "waiting": ("pending",), "scans": ("needs-ocr",),
          "problems": ("error", "ocr-error")}
TEXT_FORMATS = frozenset({"txt", "md", "rst", "tex", "typ", "bib"})
DOC_FORMATS = frozenset({"docx", "odt", "fb2"})
WEB_FORMATS = frozenset({"html", "htm"})
BLOCKS = " ▏▎▍▌▋▊▉█"


def grouped(number):
    return f"{number:,}".replace(",", " ")


def human_size(size):
    for unit in ("B", "kB", "MB", "GB"):
        if size < 1000 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" or size >= 100 else f"{size:.1f} {unit}"
        size /= 1000


def format_role(hit):
    if hit["source"] != "files":
        return "format.source"
    kind = (hit.get("format") or "").lower()
    if kind in ("pdf", "djvu", "epub"):
        return f"format.{kind}"
    if kind.startswith("ps"):
        return "format.ps"
    if kind in TEXT_FORMATS:
        return "format.text"
    if kind in DOC_FORMATS:
        return "format.doc"
    if kind in WEB_FORMATS:
        return "format.web"
    return "format.other"


def page_mark(item):
    """The location of a passage: printed page label, counted page number, or section name."""
    shown = item.get("page_label") or item.get("page")
    if shown:
        return f"p. {safe(str(shown))}"
    if item.get("section"):
        return safe(str(item["section"]))
    return ""


def shorten_home(path, home=""):
    shown = safe(path)
    base = home.rstrip("/") if home else ""
    if base and (shown == base or shown.startswith(base + "/")):
        return "~" + shown[len(base):]
    return shown


def work_title(hit):
    """Display title of a linked work: authors (year) title, or empty when unlinked."""
    if not hit.get("title"):
        return ""
    lead, year = clip(safe(hit.get("byline") or ""), 30), str(hit.get("year") or "")
    if year and year not in lead:
        lead = f"{lead} ({year})" if lead else f"({year})"
    return (lead + " " if lead else "") + safe(hit["title"])


def marked(text, ranges, role, hot="match"):
    """Text as (text, role) pieces, the given ranges in the `hot` role, everything cleaned."""
    out, position = [], 0
    for start, end in ranges:
        start, end = max(position, start), min(len(text), end)
        if start > position:
            out.append((safe(text[position:start]), role))
        if end > start:
            out.append((safe(text[start:end]), hot))
            position = end
    if position < len(text):
        out.append((safe(text[position:]), role))
    return out


def _linked(rendered, path, links=True):
    if not links:
        return rendered
    return LINK.format(Path(path).as_uri()) + rendered + UNLINK


def _pad(text, width):
    return text + " " * max(0, width - cells(text))


def results(hits, theme, links=True, home="", query=""):
    """Lines of `search --list` at a terminal: aligned format badges, linked work titles,
    clickable file links, query match highlights, and passage snippets."""
    words = split(query).words if query else ""
    labels = [safe((hit.get("format") or "file") if hit["source"] == "files" else hit["source"])
              for hit in hits]
    badge_w = max(5, min(8, max((cells(name) for name in labels), default=5)))
    indent = " " * (badge_w + 1)
    for hit, badge in zip(hits, labels):
        badge_text = _pad(clip(badge, badge_w, ""), badge_w)
        badge_out = theme.render([(badge_text, format_role(hit))])
        if hit["source"] == "files":
            shown = shorten_home(hit["path"], home)
            title_text = work_title(hit)
            flags = [safe(f) for f in (hit.get("flags") or [])]
            if title_text:
                try:
                    lit = spans(title_text, words, hit.get("match") or "") if words else []
                except ValueError:
                    lit = []
                pieces = marked(title_text, lit, "title")
                for flag in flags:
                    pieces.extend([("  ", None), (flag, "error" if flag == "retracted" else "warning")])
                yield f"{badge_out} {theme.render(pieces)}"
                addr = _linked(theme.render([(shown, "path")]), hit["path"], links)
                yield f"{indent}{addr}"
            else:
                slash = shown.rfind("/")
                if slash >= 0:
                    folder_part, name_part = shown[:slash + 1], shown[slash + 1:]
                else:
                    folder_part, name_part = "", shown
                try:
                    lit = spans(name_part, words, hit.get("match") or "") if words else []
                except ValueError:
                    lit = []
                pieces = ([(folder_part, "path")] if folder_part else []) + marked(name_part, lit, "text")
                addr = _linked(theme.render(pieces), hit["path"], links)
                flag_tail = ""
                if flags:
                    flag_spans = []
                    for flag in flags:
                        flag_spans.extend([("  ", None), (flag, "error" if flag == "retracted" else "warning")])
                    flag_tail = theme.render(flag_spans)
                yield f"{badge_out} {addr}{flag_tail}"
        else:
            status_text = hit.get("availability") or hit.get("match") or ""
            name_text = safe(hit["name"])
            try:
                lit = spans(name_text, words) if words else []
            except ValueError:
                lit = []
            pieces = [(badge_text + " ", "format.source")] + marked(name_text, lit, "title")
            if status_text:
                pieces.append((f"  ({safe(status_text)})", "muted"))
            yield theme.render(pieces)
            if hit.get("byline"):
                yield theme.render([(indent + safe(hit["byline"]), "muted")])
        if hit.get("snippet"):
            where = page_mark(hit)
            page = [(f"{clip(where, 14)}  ", "page")] if where else []
            yield theme.render([(indent, None)] + page + marked(hit["snippet"], hit.get("marks") or [], "passage"))


def bar(part, whole, width, unicode=True):
    """A progress bar of `width` cells: smooth 8-step blocks in Unicode, # and . in ASCII."""
    if width <= 0:
        return "", ""
    if not whole or part <= 0:
        return "", ("─" if unicode else ".") * width
    if part >= whole:
        return ("█" if unicode else "#") * width, ""
    if not unicode:
        full = max(1, min(width, round(width * part / whole)))
        return "#" * full, "." * (width - full)
    eighths = max(1, min(width * 8, round(width * 8 * part / whole)))
    full, rem = divmod(eighths, 8)
    done = "█" * full + (BLOCKS[rem] if rem else "")
    return done, "─" * (width - len(done))


def _status_layout(rows, width):
    names = [safe(row.get("name") or Path(row["path"]).name) for row in rows]
    longest = max((cells(n) for n in names), default=6)
    if len(rows) > 1:
        longest = max(longest, cells("Total"))
    # Fixed numeric columns (Files 8, Waiting 8, Scans 7, Problems 8, pct 4, read 7) + gaps = 55 cells.
    fixed = 55
    usable = max(30, width - 1)
    bar_w = max(8, min(20, usable - fixed - max(8, min(longest, 18))))
    name_room = max(6, min(max(cells("Folder"), longest), max(8, usable - fixed - bar_w)))
    return names, name_room, bar_w


def status_label_width(rows, width=100):
    """Left column width shared by the `Sources` and `Machines` footer lines of `status`."""
    if not rows:
        return 10
    _, name_room, _ = _status_layout(rows, width)
    return max(name_room, 8) + 2


def _status_row(label, label_role, files, count, readable, name_room, bar_w, unicode):
    done, rest = bar(count["read"], readable, bar_w, unicode)
    pct = f"{round(100 * count['read'] / readable):>3}%" if readable else ("  — " if unicode else "  - ")
    pct_role = "ok" if readable and count["read"] >= readable else "muted"
    shown = clip(label, name_room)
    return [
        (_pad(shown, name_room), label_role),
        (f"  {grouped(files):>8}  ", "text" if files else "muted"),
        (done, "bar.fill"),
        (rest, "bar.track"),
        (f" {pct}", pct_role),
        (f" {grouped(count['read']):>7}", "text" if count["read"] else "muted"),
        (f"  {grouped(count['waiting']):>8}", "accent" if count["waiting"] else "muted"),
        (f"  {grouped(count['scans']):>7}", "warning" if count["scans"] else "muted"),
        (f"  {grouped(count['problems']):>8}", "error" if count["problems"] else "muted"),
    ]


def status(rows, theme, version, sources, unicode=True, width=100):
    """Lines of `status` at a terminal: one row per folder with fractional bars, totals, and
    aligned footer metadata."""
    dot = " · " if unicode else " - "
    rule_ch = "─" if unicode else "-"
    total_files = sum(row["files"] for row in rows)
    yield theme.render([(f"ShelfFind {version}", "title"),
                        (f"{dot}{grouped(total_files)} files in {len(rows)} folder{'s' * (len(rows) != 1)}", "muted")])
    if not rows:
        yield theme.render([("No folder is registered: shelffind roots add FOLDER", "warning")])
        return
    yield ""
    names, name_room, bar_w = _status_layout(rows, width)
    text_col = bar_w + 13
    head = (f"{'Folder':<{name_room}}  {'Files':>8}  {'Text at hand':<{text_col}}"
            f"  {'Waiting':>8}  {'Scans':>7}  {'Problems':>8}")
    table_w = min(max(20, width - 1), cells(head))
    yield theme.render([(head, "muted")])
    yield theme.render([(rule_ch * table_w, "rule")])

    totals = {key: 0 for key in STATES}
    total_readable = 0
    for row, name in zip(rows, names):
        count = {key: sum(row["states"].get(state, 0) for state in states) for key, states in STATES.items()}
        readable = row["files"] - row["states"].get("name-only", 0)
        total_readable += readable
        for key in STATES:
            totals[key] += count[key]
        yield theme.render(_status_row(name, "title", row["files"], count, readable, name_room, bar_w, unicode))
        if not row["available"] or row["problem"]:
            yield theme.render([("  " + safe(row["problem"] or "not reachable now; its last inventory stays searchable"),
                                 "warning")])
        for fault in row.get("errors", []):
            rel = safe(fault["rel"])
            err = safe(fault["error"])
            room = max(20, width - 3)
            if cells(rel) + 2 + cells(err) <= room:
                yield theme.render([("  ", None), (rel, "path"), (": ", "muted"), (err, "warning")])
            else:
                yield theme.render([("  " + clip(f"{rel}: {err}", room), "warning")])
    if len(rows) > 1:
        yield theme.render([(rule_ch * table_w, "rule")])
        yield theme.render(_status_row("Total", "section", total_files, totals, total_readable,
                                       name_room, bar_w, unicode))
    yield ""
    label_w = status_label_width(rows, width)
    yield theme.render([("Sources".ljust(label_w), "muted"), (dot.join(["files", *sources]), "text")])


def ago(seconds):
    """A span of time in the largest unit that fits: 40 s, 12 min, 3 h, 5 days."""
    for unit, size in (("days", 86400), ("h", 3600), ("min", 60)):
        if seconds >= size:
            return f"{int(seconds // size)} {unit}"
    return f"{int(max(0, seconds))} s"


def company(here, last, now=None, names=None, texts=None, unicode=True):
    """The machines and how long ago this one took their texts, as one clause for the band."""
    now = time.time() if now is None else now
    names = names or {}
    dot = " · " if unicode else " - "
    others = sorted(((names.get(label) or card.get("name") or "?", card)
                     for label, card in last.get("machines", {}).items()), key=lambda found: found[0])
    told = [f"{safe(names.get(here['id']) or here['name'])} (here)"] + [
        f"{safe(name)}, shared {ago(now - card.get('updated', 0))} ago" for name, card in others]
    when = f"last exchange {ago(now - last['synced'])} ago" if last.get("synced") else "no exchange yet"
    if texts:
        when += f", texts {ago(now - texts)} ago"
    return dot.join(told) + dot + when


def machines(here, last, theme, unicode=True, now=None, names=None, texts=None, label_width=10):
    """The line of `status` on the machines that share their journals with this one. `names` gives
    the names that the settings choose, by label, over those that the machines give themselves."""
    now = time.time() if now is None else now
    names = names or {}
    dot = " · " if unicode else " - "
    others = sorted(((names.get(label) or card.get("name") or "?", card)
                     for label, card in last.get("machines", {}).items()), key=lambda found: found[0])
    told = [f"{safe(names.get(here['id']) or here['name'])} (here)"] + [
        f"{safe(name)}, shared {ago(now - card.get('updated', 0))} ago" for name, card in others]
    when = f"last exchange {ago(now - last['synced'])} ago" if last.get("synced") else "no exchange yet: shelffind sync"
    if texts:
        when += f", texts {ago(now - texts)} ago"
    yield theme.render([("Machines".ljust(max(10, label_width)), "muted"), (dot.join(told), "text"),
                        (dot + when, "muted")])


def doctor(rows, failures, theme, version="", unicode=True, width=100, home=""):
    """Themed lines of `shelffind doctor` at a terminal, keeping the literal status tokens."""
    dot = " · " if unicode else " - "
    arrow = "↳ " if unicode else "-> "
    marks = {
        "ok": ("[ ok ]", "ok"),
        "note": ("[note]", "accent"),
        "warn": ("[warn]", "warning"),
        "fail": ("[fail]", "error"),
    }
    if version:
        yield theme.render([(f"ShelfFind {version}", "title"), (f"{dot}Installation check", "muted")])
        yield ""
    label_w = max(14, max((cells(safe(row["label"])) for row in rows), default=14))
    for row in rows:
        mark, role = marks[row["status"]]
        label = _pad(safe(row["label"]), label_w)
        detail = shorten_home(row["detail"], home) if home and row["detail"].startswith(home) else safe(row["detail"])
        label_role = "title" if row["status"] in ("warn", "fail") else "text"
        detail_role = "error" if row["status"] == "fail" else ("warning" if row["status"] == "warn" else "muted")
        if row["status"] == "ok":
            detail_role = "text"
        yield theme.render([(mark, role), (" ", None), (label, label_role), ("  ", None), (detail, detail_role)])
        if row["remedy"]:
            pad = " " * (7 + label_w + 2)
            yield theme.render([(pad, None), (arrow, "warning" if row["status"] != "fail" else "error"),
                                (safe(row["remedy"]), "muted")])
    yield ""
    if failures:
        sign = "✗ " if unicode else ""
        yield theme.render([(f"{sign}{failures} problem(s) found. Correct the [fail] lines above, then run doctor again.",
                             "error")])
    else:
        sign = "✓ " if unicode else ""
        yield theme.render([(f"{sign}Everything needed to search is in place.", "ok")])


def _swatch(spec, colours):
    """Render a 2-cell preview swatch for a theme role spec."""
    try:
        parsed = style.parse(spec)
    except ValueError:
        return None
    if parsed.fg is not None and parsed.bg is not None:
        return style.Theme({"s": spec}, colours).render([("Aa", "s")])
    if parsed.bg is not None:
        return style.Theme({"s": spec}, colours).render([("  ", "s")])
    if parsed.fg is not None:
        return style.Theme({"s": spec}, colours).render([("██", "s")])
    return None


def config_show(settings, theme, unicode=True, width=100, home=""):
    """Themed, grouped lines of `shelffind config show` at a terminal, with theme swatches."""
    dot = " · " if unicode else " - "
    arrow = "↳ " if unicode else "-> "
    where = shorten_home(str(settings.file), home) if settings.file else "defaults"
    yield theme.render([("ShelfFind settings", "title"), (f"{dot}{where}", "muted")])

    sections = {}
    for key in config.SETTINGS:
        head, _, inner = key.partition(".")
        sections.setdefault(head, []).append((inner, config.toml_value(settings.values[key]), settings.origins[key]))

    usable = max(40, width - 1)
    for section, items in sections.items():
        yield ""
        yield theme.render([(f"[{section}]", "section")])
        key_w = max(cells(k) for k, _, _ in items)
        val_w = min(32, max(cells(v) for _, v, _ in items))
        for inner, value, origin in items:
            custom = origin != "default"
            shown_origin = shorten_home(origin, home) if origin.startswith("/") else safe(origin)
            key_role = "title" if custom else "text"
            val_role = "accent" if custom else "muted"
            orig_role = "muted" if custom else "hint"
            left_len = 2 + key_w + 3 + max(val_w, cells(value))
            if left_len + 3 + cells(shown_origin) <= usable:
                yield theme.render([
                    ("  ", None),
                    (_pad(inner, key_w), key_role),
                    (" = ", "rule"),
                    (_pad(value, val_w), val_role),
                    ("   ", None),
                    (shown_origin, orig_role),
                ])
            else:
                yield theme.render([("  ", None), (_pad(inner, key_w), key_role), (" = ", "rule"), (value, val_role)])
                yield theme.render([("    " + arrow, "rule"), (shown_origin, orig_role)])

    for table_name in config.TABLES:
        entries = settings.tables[table_name]
        if not entries:
            continue
        if table_name == "theme":
            for tname, roles in entries.items():
                origin = settings.table_origins[f"theme.{tname}"]
                shown_origin = shorten_home(origin, home) if origin.startswith("/") else safe(origin)
                yield ""
                yield theme.render([(f"[theme.{safe(tname)}]", "section"), ("  ", None), (shown_origin, "muted")])
                role_w = max((cells(safe(r)) for r in roles), default=8)
                for role_name, spec in roles.items():
                    swatch = _swatch(spec, theme.colours) if role_name != "base" and theme.colours > 0 else None
                    prefix = (swatch + " ") if swatch else ("   " if theme.colours > 0 else "")
                    line = theme.render([("  ", None)]) + prefix + theme.render([
                        (_pad(safe(role_name), role_w), "text"),
                        (" = ", "rule"),
                        (config.toml_value(spec), "accent"),
                    ])
                    yield line
            continue
        yield ""
        yield theme.render([(f"[{table_name}]", "section")])
        key_w = max(cells(safe(k)) for k in entries)
        for inner, content in entries.items():
            value = config.toml_value(content)
            origin = settings.table_origins[f"{table_name}.{inner}"]
            shown_origin = shorten_home(origin, home) if origin.startswith("/") else safe(origin)
            line_len = 2 + key_w + 3 + cells(value) + 3 + cells(shown_origin)
            if line_len <= usable:
                yield theme.render([
                    ("  ", None),
                    (_pad(safe(inner), key_w), "title"),
                    (" = ", "rule"),
                    (value, "accent"),
                    ("   ", None),
                    (shown_origin, "muted"),
                ])
            else:
                yield theme.render([("  ", None), (_pad(safe(inner), key_w), "title"), (" = ", "rule"), (value, "accent")])
                yield theme.render([("    " + arrow, "rule"), (shown_origin, "muted")])


def curate(what, rows, theme, unicode=True, width=100, home="", links=True):
    """Themed lines of `shelffind report copies|unlinked|names` at a terminal."""
    dot = " · " if unicode else " - "
    arrow = "↳ " if unicode else "-> "
    if what == "copies":
        for row in rows:
            size = human_size(row["size"]).rjust(9)
            heading = safe(row["title"] or Path(row["paths"][0]).name)
            yield theme.render([(size, "accent"), ("  ", None), (heading, "title"),
                                (f"{dot}{len(row['paths'])} copies", "muted")])
            for path in row["paths"]:
                shown = shorten_home(path, home)
                yield "           " + _linked(theme.render([(shown, "path")]), path, links)
    elif what == "unlinked":
        state_w = max((cells(safe(r["state"])) for r in rows), default=7)
        for row in rows:
            state = safe(row["state"])
            role = "ok" if state == "indexed" else ("warning" if state in ("pending", "needs-ocr") else "error")
            shown = shorten_home(row["path"], home)
            size = human_size(row["size"]).rjust(8)
            left = theme.render([(_pad(state, state_w), role), ("  ", None), (size, "muted"), ("  ", None)])
            yield left + _linked(theme.render([(shown, "text")]), row["path"], links)
    else:
        for row in rows:
            shown = shorten_home(row["path"], home)
            yield _linked(theme.render([(shown, "text")]), row["path"], links)
            work = " ".join(str(part) for part in (row["byline"], f"({row['year']})" if row["year"] else "",
                                                   row["title"]) if part)
            yield theme.render([
                ("    ", None),
                (arrow + "lacks ", "muted"),
                (", ".join(safe(x) for x in row["lacks"]), "warning"),
                (dot, "muted"),
                (safe(work), "title"),
            ])


def source_check(rows, theme):
    """Themed lines of `shelffind sources check`."""
    marks = {"ok": ("[ ok ]", "ok"), "warn": ("[warn]", "warning"), "fail": ("[fail]", "error")}
    for verdict, what, detail in rows:
        mark, role = marks.get(verdict, (f"[{verdict:^4}]", "muted"))
        yield theme.render([(mark, role), (" ", None), (f"{safe(what):<9}", "title"), (" ", None),
                            (safe(detail), "error" if verdict == "fail" else "text")])


def apps_list(choices, theme):
    """Themed lines of `shelffind apps`."""
    id_w = max((cells(safe(name)) for name, _ in choices), default=12)
    suffix = " (opens it by default)"
    for name, shown in choices:
        clean = safe(shown)
        if clean.endswith(suffix):
            base = clean[:-len(suffix)]
            yield theme.render([(_pad(safe(name), id_w), "muted"), ("  ", None), (base, "title"),
                                (suffix, "ok")])
        else:
            yield theme.render([(_pad(safe(name), id_w), "muted"), ("  ", None), (clean, "text")])


def cheatsheet(text, theme, unicode=True):
    """Theme `helptext.CHEATSHEET` while keeping a single source of truth for its words."""
    lines = text.splitlines()
    in_panel = False
    for index, line in enumerate(lines):
        if index == 0:
            yield theme.render([(line, "title")])
            continue
        if not line.strip():
            in_panel = False
            yield ""
            continue
        if not line.startswith(" "):
            if ":" in line and line.startswith(("Exit codes:", "Safety:")):
                head, _, rest = line.partition(":")
                yield theme.render([(head + ":", "section"), (rest, "muted")])
            else:
                in_panel = line.strip() == "In the panel"
                yield theme.render([(line, "section")])
            continue
        if in_panel:
            pieces = [("  ", None)]
            parts = line.strip().split("  ·  ")
            sep = " · " if unicode else " - "
            for idx, part in enumerate(parts):
                if idx:
                    pieces.append((sep, "rule"))
                key, _, desc = part.partition(" ")
                pieces.append((key, "keycap"))
                if desc:
                    pieces.append((" " + desc, "muted"))
            yield theme.render(pieces)
            continue
        match = re.match(r"^(\s+)(shelffind(?:\s+\S+.*?)*?)(\s{2,})(.+)$", line)
        if match:
            lead, cmd, gap, desc = match.groups()
            yield theme.render([(lead, None), (cmd, "text"), (gap, None), (desc, "muted")])
        else:
            yield theme.render([(line, "text")])


def error_line(text, theme):
    return theme.render([("shelffind: ", "error"), (safe(text), "text")])


class Pace:
    """What a log gets of the reading of documents: one line, with the time, when `seconds` have
    passed since the last, so that a reading of hours can be followed and timed from its log."""

    def __init__(self, say, seconds=60, clock=time.monotonic):
        self.say, self.seconds, self.clock = say, seconds, clock
        self.last = None

    def document(self, done, total, name):
        now = self.clock()
        if self.last is None or now - self.last >= self.seconds:
            self.last = now
            share = f"{100 * done // total}%" if total else ""
            self.say(f"{time.strftime('%H:%M:%S')}  reading {grouped(done + 1)} of {grouped(total)}  {share}  {safe(name)}")


class Progress:
    """One line that follows the reading of documents; messages scroll above it."""

    def __init__(self, write, size, theme, unicode=True):
        self.write, self.size, self.theme, self.unicode = write, size, theme, unicode
        self.shown = False

    def document(self, done, total, name):
        cols = max(20, self.size()[0])
        share = f"{100 * done // total:>3}%" if total else ""
        head = f"Reading {grouped(done + 1)} of {grouped(total)}  "
        pieces = [(head, "accent")]
        used = cells(head)
        if total and cols >= 54:
            fill_part, track_part = bar(done, total, 12, self.unicode)
            pieces.extend([(fill_part, "bar.fill"), (track_part, "bar.track"), (f" {share}  ", "count")])
            used += 12 + 1 + cells(share) + 2
        elif share:
            pieces.append((f"{share}  ", "count"))
            used += cells(share) + 2
        tail = clip_start(safe(name), max(8, cols - 1 - used))
        pieces.append((tail, "muted"))
        self.write("\r" + self.theme.render(pieces) + "\x1b[K")
        self.shown = True

    def message(self, text):
        self.clear()
        self.write(safe(text) + "\n")

    def clear(self):
        if self.shown:
            self.write("\r\x1b[K")
            self.shown = False
