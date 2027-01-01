"""What a flight hands over to post: the studio skill's publish/ folder, read into pieces and fields to paste.

The skill writes one file per video to post (youtube-<slug>.json, short-<slug>.json, see kitfile.py) with a .md made from it to
read, other copy as Markdown (social.md, ...) beside videos/ and miniatures/, and README.md as the index. A kit from before the
.json files has the .md files only. Odd files never raise: what can't be read as fields stays as notes.
"""
import os
import re
import textwrap

from . import kitfile, store

VIDEO = (".mp4", ".mov", ".webm")
PICTURE = (".jpg", ".jpeg", ".png", ".webp")
# Platforms, by the words of a heading, in the order they are posted.
PLATFORMS = [("YouTube Shorts", r"shorts"), ("TikTok", r"tiktok"), ("Instagram Reels", r"instagram reels|^reels"),
             ("Facebook Reels", r"facebook reels"), ("Reddit", r"reddit"), ("X / Bluesky", r"\bx\b|bluesky|twitter"),
             ("Discord", r"discord"), ("Instagram / Facebook", r"instagram|facebook"), ("flightsim.to", r"flightsim\.to"),
             ("YouTube", r"youtube|titles|description|tags|chapters")]
# What each platform takes, in characters, by the field's label.
LIMITS = {("YouTube", "title"): 100, ("YouTube", "description"): 5000, ("YouTube", "tags"): 500,
          ("YouTube Shorts", "title"): 100, ("YouTube Shorts", "tags"): 500, ("YouTube Shorts", "description"): 5000,
          ("TikTok", "caption"): 2200, ("Instagram Reels", "caption"): 2200, ("Facebook Reels", "caption"): 2200,
          ("Instagram / Facebook", "caption"): 2200, ("Reddit", "title"): 300, ("Reddit", "body"): 40000,
          ("X / Bluesky", "post"): 280, ("Discord", "post"): 2000}
CALLED = {"X / Bluesky": "Post", "Discord": "Post", "Instagram / Facebook": "Caption", "TikTok": "Caption", "Instagram Reels": "Caption",
          "Facebook Reels": "Caption", "YouTube Shorts": "Description", "Reddit": "Body"}  # a quote with no label above it
PASTE = re.compile(r"title|caption|post|description|body|text|tags|hashtags|subject|comment|message|teaser", re.I)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
FENCE = re.compile(r"^\s*```")
LABEL = re.compile(r"^\s*(?:[-*+]\s+)?\*\*([^*]+?)\*\*\s*(\([^)]*\))?\s*:?\s*(.*)$")
PLAIN = re.compile(r"^\s*(?:[-*+]\s+)?([A-Z][\w/ -]{0,30}?)\s*(\([^)]*\))?\s*:\s*(.*)$")  # "- Title (42 characters): `...`"
PATH = re.compile(r"(?:videos|miniatures|screenshots)/[^\s`'\")|]+")
HOLE = re.compile(r"\[([A-Z0-9][A-Z0-9 .'/&_-]*[A-Z0-9])\](?!\()")
ORDER = {"youtube": 0, "short": 1, "highlight": 2, "reddit": 3, "social": 4, "flightsim": 5, "other": 6}


def platform(name, default=None):
    low = name.lower()
    for p, words in PLATFORMS:
        if re.search(words, low):
            return p
    return default


def tag_count(text):
    """The tags field as YouTube counts it: commas between tags, quotes around a tag of more than one word."""
    tags = [t.strip() for t in text.replace("\n", ",").split(",") if t.strip()]
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def field(label, text, where, **more):
    text = text.strip("\n")
    key = label.lower().rstrip("s") if label.lower() not in ("tags", "hashtags") else label.lower()
    kind = next((k for k in ("hashtag", "title", "description", "tags", "caption", "body", "post") if k in key), key)
    if kind == "hashtag":
        text = text.rstrip(". ")
    limit = LIMITS.get((where, kind))
    if limit is None and kind == "post" and where:
        limit = LIMITS.get((where, "post"))
    return {"label": label.strip().rstrip(":"), "text": text, "count": tag_count(text) if kind == "tags" else len(text), "limit": limit, **more}


def strip_md(cell):
    return re.sub(r"\*\*|__|`", "", cell).replace("←", "").replace("recommended", "").strip(" -—–")


def table(lines):
    """A table with a Title column: its titles, the recommended one first."""
    row = lambda line: [c.strip() for c in line.strip().strip("|").split("|")]
    head = [strip_md(c).lower() for c in row(lines[0])]
    col = next((i for i, c in enumerate(head) if c in ("title", "titles")), None)
    if col is None:
        return None
    options = []
    for line in lines[2:]:
        cells = row(line)
        if col < len(cells) and strip_md(cells[col]):
            options.append({"text": strip_md(cells[col]), "best": "←" in line or "recommended" in line.lower() or cells[col].startswith("**")})
    if options and not any(o["best"] for o in options):
        options[0]["best"] = True
    return sorted(options, key=lambda o: not o["best"])


def fields_of(lines, name, where):
    """The parts of a section to paste, and the rest as notes."""
    out, notes, i, label = [], [], 0, None
    while i < len(lines):
        line = lines[i]
        if RULE.match(line) and any(RULE.match(x) for x in lines[i + 1:]):  # text between two rules: a description
            end = next(j for j in range(i + 1, len(lines)) if RULE.match(lines[j]))
            out.append(field("Description" if where in ("YouTube", "YouTube Shorts", None) else label or name, "\n".join(lines[i + 1:end]), where))
            i, label = end + 1, None
            continue
        if FENCE.match(line):
            end = next((j for j in range(i + 1, len(lines)) if FENCE.match(lines[j])), len(lines))
            out.append(field(label or name, textwrap.dedent("\n".join(lines[i + 1:end])), where))
            i, label = end + 1, None
            continue
        if line.lstrip().startswith(">"):
            body = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                body.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            word = CALLED.get(where, name)
            out.append(field(label or (f"{word} {len(out) + 1}" if out else word), "\n".join(body), where))
            label = None
            continue
        if "|" in line and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{3,}", lines[i + 1]):
            end = i + 2
            while end < len(lines) and "|" in lines[end] and lines[end].strip():
                end += 1
            options = table(lines[i:end])
            if options:
                out.append(field("Title", options[0]["text"], where, options=[{**o, "count": len(o["text"])} for o in options]))
            notes += lines[i:end]
            i = end
            continue
        m = LABEL.match(line) or PLAIN.match(line)
        rest = m.group(3).strip() if m else ""
        code = re.fullmatch(r"`([^`]+)`\.?", rest)
        listed = re.match(r"^\s*[-*+]\s", line)  # "- **Video:** ..." is about the piece, not text to paste
        if m and not (PASTE.search(m.group(1)) and len(m.group(1).split()) <= 4):
            m = None
        if m and not rest.startswith((",", ";")) and not (listed and rest and not code):
            name_ = m.group(1).strip().rstrip(":")
            if code or rest:  # the text is on the same line
                out.append(field(name_, code.group(1) if code else rest, where))
                label = None
            else:  # the quote or block under it is its text
                label = name_
            i += 1
            continue
        if line.strip():
            notes.append(line)
            label = None
        elif notes and notes[-1].strip():
            notes.append("")
        i += 1
    return out, "\n".join(notes).strip()


def sections(text, fallback):
    """The file's headings, each with its lines; what comes before the first heading is the file's own top."""
    lines, title, out = text.replace("\r", "").split("\n"), "", []
    cur, fence = {"name": "", "level": 1, "lines": []}, False
    for line in lines:
        if FENCE.match(line):
            fence = not fence
        h = None if fence else HEADING.match(line)
        if h and len(h.group(1)) == 1 and not title:
            title = h.group(2)
            continue
        if h:
            out.append(cur)
            cur = {"name": h.group(2).strip(), "level": len(h.group(1)), "lines": [], "raw": [line]}
            continue
        cur["lines"].append(line)
        cur.setdefault("raw", []).append(line)
    out.append(cur)
    found = []
    for s in out:
        if not s["name"] and not any(x.strip() for x in s["lines"]):
            continue
        where = platform(s["name"], fallback) if s["name"] else fallback
        fields, notes = fields_of(s["lines"], s["name"] or "Text", where)
        found.append({"name": s["name"], "level": s["level"], "platform": where, "fields": fields, "notes": notes, "raw": "\n".join(s.get("raw", []))})
    return title, found


def kind_of(name):
    stem = name[:-3].lower()
    for k in ("youtube", "short", "highlight"):
        if stem.startswith(k + "-"):
            return k, stem[len(k) + 1:]
    return {"social": ("social", "social"), "flightsim-to": ("flightsim", "flightsim-to")}.get(stem, ("other", stem))


def pictures(folder, kind, slug, stem, text):
    """The miniatures of a piece: the one picked first, then the others named after it."""
    have = sorted(n for n in _list(os.path.join(folder, "miniatures")) if n.lower().endswith(PICTURE))
    if kind in ("social", "reddit"):
        mine = [n for n in have if n.startswith(("card-", "square-"))]
    else:
        mine = [n for n in have if n.startswith((stem + "-", slug + "-"))] if slug else []
        if kind == "youtube":
            mine = [n for n in mine if not n.startswith("short-")]
    named = [p.split("/", 1)[1] for p in PATH.findall(text) if p.startswith("miniatures/")]
    pick = None
    m = re.search(r"\bpick\b[^\n]*?\b(cover|thumbnail|thumb)\s*(\d+)", text, re.I)
    if m:
        n = m.group(2)
        pick = next((x for x in mine if re.search(rf"-(cover|thumb)-{n}(-|\.)", x)), None)
    pick = pick or next((x for x in named if x in mine), None) or (mine[0] if mine else None)
    return [f"miniatures/{x}" for x in ([pick] if pick else []) + [x for x in mine if x != pick]]


def _list(folder):
    try:
        return os.listdir(folder)
    except OSError:
        return []


def piece(folder, name, text):
    kind, slug = kind_of(name)
    title, secs = sections(text, {"youtube": "YouTube", "short": "YouTube Shorts", "highlight": "YouTube", "flightsim": "flightsim.to"}.get(kind))
    page = next((i for i, s in enumerate(secs) if s["name"].lower().strip("` ") == "page text"), None)
    if kind == "flightsim" and page is not None:  # the page's text runs to the end of the file, headings and all
        whole = "\n".join(s["raw"] for s in secs[page + 1:]).strip("\n")
        secs = secs[:page] + [{**secs[page], "fields": [field("Page text", whole, "flightsim.to")], "notes": secs[page]["notes"]}]
    for s in secs:
        s.pop("raw", None)
    videos = [p for p in dict.fromkeys(PATH.findall(text)) if p.startswith("videos/") and p.lower().endswith(VIDEO) and os.path.isfile(os.path.join(folder, p))]
    if not videos and slug:
        videos = [f"videos/{n}" for n in sorted(_list(os.path.join(folder, "videos"))) if n.lower().endswith(VIDEO) and n[:-4] in (slug, name[:-3])]
    return {"id": name, "file": f"publish/{name}", "kind": kind, "slug": slug, "title": title or name[:-3], "video": videos[0] if videos else None,
            "pictures": pictures(folder, kind, slug, name[:-3].lower(), text), "sections": secs}


def described(folder, x):
    """A piece from the file of one video, whose fields need no guessing."""
    stem, y, pics = x["id"], x["youtube"], x["pictures"]
    kind, slug = kind_of(stem + ".md")
    here, yes = kitfile.youtube(stem), lambda b: "yes" if b else "no"
    titles = list(dict.fromkeys([*y["titles"], y["title"]]))
    options = [{"text": t, "best": i == 0, "count": len(t)} for i, t in enumerate(titles)]
    names = {"youtube": "YouTube", **kitfile.CAPTIONS}
    about = [f"- **Settings:** category {y['category'].replace('_', ' ').capitalize()}; made for kids: {yes(y['madeForKids'])}; "
             f"altered or synthetic content: {yes(y['isAiGeneratedContent'])}",
             f"- **May be posted on:** {', '.join(names[p] for p in x['rights']['platforms'])}"]
    secs = [("", None, [], "\n".join(about) + ("\n\n" + x["notes"].strip() if x.get("notes", "").strip() else "")),
            (here, here, [field("Title", y["title"], here, options=options, chosen=titles.index(y["title"])), field("Description", y["description"], here)]
             + ([field("Tags", ", ".join(y["tags"]), here)] if y["tags"] else []), "")]
    secs += [(f"{name} caption", name, [field("Caption", x[k]["caption"], name)], "") for k, name in kitfile.CAPTIONS.items() if k in x]
    for p in x.get("posts", []):
        where = platform(p["where"], p["where"])
        secs.append((p["where"], where, ([field("Title", p["title"], where)] if "title" in p else []) + [field(CALLED.get(where, "Post"), p["text"], where)], ""))
    found = [p for p in pictures(folder, kind, slug, stem, "") if p not in pics["all"]]  # made since, by another app
    there = lambda p: os.path.isfile(os.path.join(folder, p))
    mine = [p for p in dict.fromkeys([pics["pick"], *pics["all"]]) if p and there(p)]
    sections_ = [{"name": n, "level": 2, "platform": w, "fields": f, "notes": notes} for n, w, f, notes in secs]
    return {"id": stem + ".md", "file": f"publish/{stem}.md" if there(stem + ".md") else f"publish/{stem}.json", "kind": kind, "slug": slug, "title": y["title"],
            "video": x["video"]["file"] if there(x["video"]["file"]) else None, "pictures": mine + found, "sections": sections_,
            "places": list(dict.fromkeys(w for _, w, f, _ in secs if f)), "saves": True}


def where_posted(p):
    """The places a piece is posted to, each one ticked on its own."""
    if p["kind"] == "youtube" or p["kind"] == "highlight":
        return ["YouTube"]
    if p["kind"] == "reddit":
        subs = list(dict.fromkeys(re.findall(r"\br/\w+", " ".join(s["name"] for s in p["sections"]))))
        return subs or ["Reddit"]
    seen = [s["platform"] for s in p["sections"] if s["platform"] and s["fields"]]
    return list(dict.fromkeys(seen)) or [{"flightsim": "flightsim.to"}.get(p["kind"], "Posted")]


def readme(text):
    """The index: what to do before posting, the order, and the rest as notes."""
    _, secs = sections(text, None)
    out = {"before": [], "order": [], "notes": []}
    for s in secs:
        low = s["name"].lower()
        key = "before" if "before" in low else "order" if low.startswith("order") else None
        body = "\n".join(x for x in [s["notes"]] + [f["text"] for f in s["fields"]] if x)
        if key:
            items, cur = [], None
            for line in body.split("\n"):
                m = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$", line)
                if m:
                    cur = m.group(1)
                    items.append(cur)
                elif line.strip() and items and line.startswith((" ", "\t")):
                    items[-1] += " " + line.strip()
                elif line.strip():
                    items.append(line.strip())
            out[key] += items
        elif s["name"] and s["name"].lower() != "media":
            out["notes"].append({"name": s["name"], "text": body})
    return out


def loose(root):
    """Finished files the cut left outside publish/: what to show when there is no kit."""
    found = []
    for path, size in store.walk(root):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        top, name = rel.split("/")[0], rel.rsplit("/", 1)[-1]
        if top in ("publish", "package", "raw") or not name.lower().endswith(VIDEO + PICTURE):
            continue
        if store.group_of(top, name, "/" in rel) == "finals" or ("/" not in rel and name.lower().endswith(VIDEO)):
            found.append(rel)
    return sorted(found)[:40]


def _strings(v):
    """Every text in a file, to look for placeholders in."""
    if isinstance(v, str):
        yield v
    for x in v.values() if isinstance(v, dict) else v if isinstance(v, list) else ():
        yield from _strings(x)


def kit(root):
    """Everything to post for one flight, from its publish/ folder."""
    folder = os.path.join(root, "publish")
    have = [n for n in _list(folder) if os.path.isfile(os.path.join(folder, n))]
    names = sorted({n for n in have if n.lower().endswith(".md")} | {n[:-5] + ".md" for n in have if n.endswith(".json") and kitfile.ID.fullmatch(n[:-5])})
    pieces, holes, index = [], {}, {"before": [], "order": [], "notes": []}
    for name in names:
        x, fault = kitfile.read(folder, name[:-3])
        try:
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                text = f.read(2_000_000)
        except OSError:
            if not x and not fault:
                continue
            text = ""
        if x:
            text = "\n".join(_strings(x))
        for h in HOLE.findall(text):
            if re.search(r"[A-Z]{2}", h):
                holes.setdefault(f"[{h}]", []).append(name)
        if name.lower() == "readme.md":
            index = readme(text)
            continue
        if x:
            pieces.append(described(folder, x))
            continue
        p = piece(folder, name, text)
        if fault:
            p["fault"] = (f"{name[:-3]}.json can't be used: {fault}. " + ("Its text file is shown instead. " if p["sections"] else "")
                          + "Ask Claude to correct it and run the studio skill's publish check.")
        if p["kind"] == "social":  # Reddit is posted on its own, the rest together
            red = [s for s in p["sections"] if s["platform"] == "Reddit"]
            if red:
                pieces.append({**p, "id": f"{name}#reddit", "kind": "reddit", "title": "Reddit", "sections": red})
                p = {**p, "title": "Other social", "sections": [s for s in p["sections"] if s["platform"] != "Reddit"]}
        if p["sections"] or fault:
            pieces.append(p)
    pieces.sort(key=lambda p: (ORDER.get(p["kind"], 9), p["file"]))
    for p in pieces:
        p.setdefault("places", where_posted(p))
    return {"ready": bool(pieces), "folder": "publish", "readme": index, "pieces": pieces,
            "placeholders": [{"name": k, "files": sorted(set(v))} for k, v in holes.items()], "loose": [] if pieces else loose(root)}


class Publishing:
    """What the user filled in for the placeholders (the same for every flight), and what is posted where.

    A video's ticks are in the flight's publish/posted.json, which the other apps read too. The rest (Reddit, a page, a thing
    to do before posting) is the app's own. Ticks from before posted.json are read from there, and move with the next one.
    """

    def __init__(self, folder):
        self.path, self.lock = os.path.join(folder, "publishing.json"), store.threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                data = store.json.load(f)
        except (OSError, ValueError):
            data = {}
        self.values = data.get("values") if isinstance(data.get("values"), dict) else {}
        self.posted = data.get("posted") if isinstance(data.get("posted"), dict) else {}

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        store.write_file(self.path, store.json.dumps({"values": self.values, "posted": self.posted}, indent=1).encode())

    def fill(self, values):
        with self.lock:
            for k, v in values.items():
                if not HOLE.fullmatch(str(k)):
                    continue
                v = str(v or "")[:2000]
                if v.strip():
                    self.values[k] = v
                else:
                    self.values.pop(k, None)
            self.save()
            return dict(self.values)

    def mark(self, run, piece, place, posted, link="", folder=None):
        """`folder`: the flight's publish/."""
        piece, place, link = str(piece)[:200], str(place)[:100], str(link or "")[:500]
        key, shared = f"{piece}|{place}", folder and os.path.isdir(folder)
        with self.lock:
            had = self._of(run, folder).get(key) or {}
            tick = {"at": had.get("at") or store.time.time(), "link": link} if posted else None
            mine = self.posted.get(run, {})
            move = {site: (k, m) for k, m in mine.items() if k != key and shared and (site := kitfile.site_of(*k.split("|", 1)))}
            site = kitfile.site_of(piece, place) if shared else None
            if site:
                if tick:
                    tick["link"] = kitfile.address(link)
                there = kitfile.posted(folder)
                # Old ticks go along, except where posted.json has said something since. Theirs may be any text as a link.
                old = {s: {"at": m["at"], "link": m["link"] if re.match(r"https?://[^\s/]", m.get("link") or "") else ""}
                       for s, (k, m) in move.items() if k not in there}
                kitfile.mark(folder, {**old, site: tick})
                for k in [key, *(k for k, _ in move.values())]:
                    mine.pop(k, None)
            elif tick:
                mine = self.posted.setdefault(run, mine)
                mine[key] = tick
            else:
                mine.pop(key, None)
            if not mine:
                self.posted.pop(run, None)
            self.save()
            return self._of(run, folder)

    def _of(self, run, folder):
        return {**self.posted.get(run, {}), **(kitfile.posted(folder) if folder else {})}

    def of(self, run, folder=None):
        with self.lock:
            return self._of(run, folder)
