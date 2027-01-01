"""One finished video to post, as Flight-Studio, Sim Pilot and Shorts-Studio share it: publish/<id>.json, and
publish/posted.json with what is posted where.

The studio skill owns both formats (references/publish-schema/) and makes the text to read, <id>.md, from the first. Only
what the user chooses is written here. Fields nobody knows are kept.
"""
import datetime
import json
import os
import pathlib
import re
import shutil
import subprocess

from . import skill, store

ID = re.compile(r"(youtube|highlight|short)-[a-z0-9_-]+")
PREFIX = {"video": "youtube", "highlight": "highlight", "short": "short"}
CAPTIONS = {"tiktok": "TikTok", "instagram": "Instagram Reels", "facebook": "Facebook Reels"}
SITES = ("youtube", *CAPTIONS)
LONGEST_SHORT = 180
AT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)")


def flat(text):
    return " ".join(text.split())


def tag_count(tags):
    """As YouTube counts them: commas between tags, quotes around a tag of more than one word."""
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(0, len(tags) - 1)


def _text(v, most=None, bad=None):
    return isinstance(v, str) and bool(v) and (most is None or len(v) <= most) and not (bad and re.search(bad, v))


def _list(v, good, least=0):
    return isinstance(v, list) and len(v) >= least and all(good(x) for x in v) and len({json.dumps(x) for x in v}) == len(v)


def _in(folder, ends):
    return lambda v: isinstance(v, str) and bool(re.fullmatch(rf"{folder}/[A-Za-z0-9_.-]+\.({ends})", v))


def _number(v, least):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v > least


def title_ok(v):
    return _text(v, 100, r"[<>\r\n]")


def fault(x, stem):
    """Why this can't be used as the file of one video, or None."""
    part = lambda k: x[k] if isinstance(x.get(k), dict) else {}
    if not isinstance(x, dict) or x.get("schema") != "publish/1":
        return "it is not a publish/1 file"
    video, pics, y, rights, kind = part("video"), part("pictures"), part("youtube"), part("rights"), x.get("kind")
    picture, prose = _in("miniatures", "jpg|png"), y.get("description")
    posts, platforms, credits = x.get("posts", []), rights.get("platforms"), rights.get("credits")
    checks = [
        ("id", x.get("id") == stem and bool(ID.fullmatch(stem)) and isinstance(kind, str) and stem.startswith(PREFIX.get(kind, "?") + "-")),
        ("source", _text(part("source").get("app")) and _text(part("source").get("project"))),
        ("language", _text(x.get("language"))),
        ("video.file", _in("videos", "mp4|mov")(video.get("file"))),
        ("video.sha256", isinstance(video.get("sha256"), str) and bool(re.fullmatch(r"[0-9a-f]{64}", video["sha256"]))),
        ("video", all(_number(video.get(k), 0) for k in ("seconds", "width", "height"))
         and (kind != "short" or (video["width"] <= video["height"] and video["seconds"] <= LONGEST_SHORT))),
        ("pictures.all", _list(pics.get("all"), picture)),
        ("pictures.pick", "pick" in pics and (pics["pick"] in pics["all"] if pics.get("pick") is not None else not pics.get("all")) if isinstance(pics.get("all"), list) else False),
        ("youtube.title", title_ok(y.get("title"))),
        ("youtube.titles", _list(y.get("titles"), title_ok, 1)),
        ("youtube.description", _text(prose, 5000, r"[<>]") and not re.search(r"^(\s*([-*_])(\s*\2){2,}\s*|#{1,6}\s.*)$", prose, re.M)),
        ("youtube.tags", _list(y.get("tags"), lambda t: _text(t, None, r"[<>,\r\n]")) and tag_count(y["tags"]) <= 500),
        ("youtube.category", _text(y.get("category"))),
        ("youtube.madeForKids", isinstance(y.get("madeForKids"), bool)),
        ("youtube.isAiGeneratedContent", isinstance(y.get("isAiGeneratedContent"), bool)),
        *((k, k not in x or _text(part(k).get("caption"), 2200)) for k in CAPTIONS),
        ("posts", isinstance(posts, list) and all(isinstance(p, dict) and _text(p.get("where"), None, r"[#\r\n]") and _text(p.get("text"))
                                                  and ("title" not in p or _text(p["title"], 300, r"[\r\n]")) for p in posts)),
        ("rights.platforms", _list(platforms, lambda p: p in SITES, 1) and all(k in platforms for k in SITES if k in x)),
        ("rights.credits", isinstance(credits, list) and all(_text(c) for c in credits)
         and all(isinstance(prose, str) and flat(line) in flat(prose) for c in credits for line in c.split("\n"))),
        ("notes", isinstance(x.get("notes", ""), str)),
    ]
    return next((f"{name} is missing or not as it should be" for name, good in checks if not good), None)


def load(path):
    """The JSON of a file, or None."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def write(path, data):
    store.write_file(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode())


def read(folder, stem):
    """(the file of one video, None), (None, why it can't be used), or (None, None) when there is none."""
    path = os.path.join(folder, stem + ".json")
    if not ID.fullmatch(stem) or not os.path.isfile(path):
        return None, None
    x = load(path)
    why = fault(x, stem) if isinstance(x, dict) else "it is not valid JSON"
    return (None, why) if why else (x, None)


def choose(folder, stem, title=None, picture=None):
    """Puts the title or the picture to post in the video's file. False: it isn't one to choose from."""
    x, _ = read(folder, stem)
    if x is None:
        return False
    if title is not None:
        if title not in [x["youtube"]["title"], *x["youtube"]["titles"]]:
            return False
        x["youtube"]["title"] = title
    if picture is not None:
        if not _in("miniatures", "jpg|png")(picture) or not os.path.isfile(os.path.join(folder, picture)):
            return False
        x["pictures"]["pick"] = picture
        if picture not in x["pictures"]["all"]:
            x["pictures"]["all"].append(picture)
    write(os.path.join(folder, stem + ".json"), x)
    remake(folder, x)
    return True


CODE = ("const m = await import(process.argv[1]); let t = ''; for await (const d of process.stdin.setEncoding('utf8')) t += d;"
        "const x = JSON.parse(t); process.stdout.write(JSON.stringify({ text: m.copyFile(x), mark: m.madeFrom(x.id) }));")


def script():
    """The studio skill's own code for these files; None when the skill is older than they are."""
    try:
        path = os.path.join(os.path.dirname(skill.find()), "studio", "scripts", "publish-json.mjs")
    except skill.NoSkill:
        return None
    return path if os.path.isfile(path) else None


def remake(folder, x):
    """The text to read, made again by the skill. One written by hand is never replaced. Without Node.js or a newer skill
    it stays behind: the page reads the JSON, and the skill's own check says so."""
    code, node, path = script(), shutil.which("node"), os.path.join(folder, x["id"] + ".md")
    if not code or not node:
        return
    try:
        r = subprocess.run([node, "--input-type=module", "-e", CODE, pathlib.Path(code).as_uri()], input=json.dumps(x), capture_output=True, text=True, encoding="utf-8",
                           timeout=30, creationflags=0x08000000 if os.name == "nt" else 0)
        made = json.loads(r.stdout)
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                if made["mark"] not in f.read():
                    return
        store.write_file(path, made["text"].encode())
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return


# What is posted where --------------------------------------------------------------------------------------
def site_of(piece, place):
    """(id, site) of a tick in posted.json, or None for one that stays with the app: Reddit, a page, a thing to do."""
    stem = piece[:-3] if piece.endswith(".md") else ""
    if not ID.fullmatch(stem):
        return None
    site = "youtube" if place == youtube(stem) else next((k for k, name in CAPTIONS.items() if name == place), None)
    return (stem, site) if site else None


def youtube(stem):
    """What the page calls YouTube for a video."""
    return "YouTube Shorts" if stem.startswith("short-") else "YouTube"


def _posted(folder):
    x = load(os.path.join(folder, "posted.json"))
    good = isinstance(x, dict) and x.get("schema") == "posted/1" and isinstance(x.get("posted"), dict)
    return x if good and all(isinstance(v, dict) for v in x["posted"].values()) else None


def posted(folder):
    """The ticks of posted.json, as the page names them: {"<id>.md|<place>": {at, link}}."""
    out = {}
    for stem, sites in ((_posted(folder) or {}).get("posted") or {}).items():
        for site, m in sites.items():
            place = youtube(stem) if site == "youtube" else CAPTIONS.get(site)
            at = m.get("at") if isinstance(m, dict) else None
            if not place or not isinstance(at, str) or not AT.fullmatch(at):
                continue
            try:
                t = datetime.datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
            out[f"{stem}.md|{place}"] = {"at": t, "link": m["url"] if isinstance(m.get("url"), str) else ""}
    return out


def address(link):
    """A link as it was typed, with its beginning when that was left out. Refuses what is not on the web."""
    link = link.strip()
    if re.match(r"[\w-]+(\.[\w-]+)+([/?#]|$)", link):
        link = "https://" + link
    if link and not re.match(r"https?://[^\s/]", link):
        raise store.Refused(422, "This is not an address on the web. Copy it from the site, or leave it empty.")
    return link


def mark(folder, changes):
    """Writes ticks, {(id, site): {at, link} or None}. What other apps wrote stays as it is."""
    path, x = os.path.join(folder, "posted.json"), _posted(folder)
    if x is None:
        if os.path.exists(path):
            raise store.Refused(409, "publish/posted.json can't be read, so nothing was changed in it. Another app may have written a newer version: "
                             "update Sim Pilot, or move that file away.")
        x = {"schema": "posted/1", "posted": {}}
    for (stem, site), m in changes.items():
        sites = x["posted"].setdefault(stem, {})
        if m is None:
            sites.pop(site, None)
        else:
            had = sites.get(site) if isinstance(sites.get(site), dict) else {}
            at = datetime.datetime.fromtimestamp(m["at"], datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            sites[site] = {**{k: v for k, v in had.items() if k != "url"}, "at": at, **({"url": m["link"]} if m["link"] else {})}
        if not sites:
            del x["posted"][stem]
    write(path, x)
