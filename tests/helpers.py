import json
import math
import os
import struct
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
from simpilot import plan, store, takes as moves
from sim import offset

LOWI = (47.2602, 11.3440)


def airport(length=2000.0):
    """Innsbruck as the simulator would describe it, simplified."""
    return {"icao": "LOWI", "LATITUDE": LOWI[0], "LONGITUDE": LOWI[1], "ALTITUDE": 581.0,
            "RUNWAY": [{"LATITUDE": LOWI[0], "LONGITUDE": LOWI[1], "ALTITUDE": 581.0, "HEADING": 82.0, "LENGTH": length, "WIDTH": 45.0,
                        "SLOPE": 0.0, "SURFACE": 4, "PRIMARY_NUMBER": 8, "PRIMARY_DESIGNATOR": 0, "SECONDARY_NUMBER": 26, "SECONDARY_DESIGNATOR": 0}],
            "TAXI_POINT": [], "TAXI_PARKING": [], "TAXI_PATH": []}


def hill(lat, lon):
    """A valley floor at 600 m with a 1,200 m saddle in the north-west."""
    d = math.hypot((lat - 47.33) * 111, (lon - 11.19) * 75)
    return 575 + 625 * math.exp(-(d / 5) ** 2)


def hills(points):
    return [round(hill(a, b), 1) for a, b in points]


def tile(z, x, y):
    """A terrain square with these hills, in every way a PNG may pack its rows."""
    size, chunk = 256, lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    packed, above = b"", bytes(3 * size)
    for r in range(size):
        lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + (r + 0.5) / size) / 2 ** z))))
        line = bytearray()
        for c in range(size):
            v = round((hill(lat, (x + (c + 0.5) / size) / 2 ** z * 360 - 180) + 32768) * 256)
            line += bytes((v >> 16, v >> 8 & 255, v & 255))
        how, row = r % 5, bytearray()
        for i, v in enumerate(line):
            a, b, c = line[i - 3] if i > 2 else 0, above[i], above[i - 3] if i > 2 else 0
            row.append((v - (0, a, b, (a + b) // 2, min((a, b, c), key=lambda k: abs(a + b - c - k)))[how]) & 255)
        packed, above = packed + bytes([how]) + row, line
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(packed)) + chunk(b"IEND", b"")


TAKES = ["epic-lead-in", "epic-pull-back", "epic-wide-orbit", "side-arc", "epic-silhouette", "epic-fly-through", "epic-top-down",
         "tail-chase", "epic-swoop", "high-orbit", "epic-flypast", "air-flyby", "epic-corkscrew", "low-hang"]


def scenario():
    """A complete scenario, as the app writes it."""
    s = store.blank()
    s.update(slug="out-through-seefeld", project="out/media/x", pilot="out/media/x/pilot", premise="A Skyhawk looks for the low way out of the Inn valley.",
             title="Cessna Skyhawk G1000 Asobo", hook="The aircraft, tiny against the ridge", place={"name": "Innsbruck", "lat": LOWI[0], "lon": LOWI[1]},
             axes={"terrain": "alps", "light": "golden hour", "weather": "few clouds", "story": "an escape", "season": "autumn"},
             date="2026-09-20", start={"at": "runway", "airport": "LOWI", "runway": "26"},
             weather={"clouds": [{"bottom_m": 2500, "top_m": 3200, "cover": 0.2, "density": 0.8}], "wind": {"from": 250, "kt": 5}, "temp_c": 15, "haze": 1.0},
             shorts=[{"question": "Can it clear the saddle?", "answer": "Yes, with room", "shots": ["s6"]}, {"question": "How low is final?", "answer": "This low", "shots": ["s14"]}])
    s["legs"] = [{"do": "takeoff", "airport": "LOWI", "runway": "26"},
                 {"do": "route", "points": [{"lat": 47.262, "lon": 11.20, "alt_ft": 3700, "kt": 100, "name": "Zirl"},
                                            {"lat": 47.33, "lon": 11.17, "alt_ft": 5000, "kt": 100, "name": "Seefeld"},
                                            {"lat": 47.32, "lon": 11.10, "alt_ft": 5200, "kt": 100, "name": "Moesern"},
                                            {"lat": 47.295, "lon": 11.02, "alt_ft": 4400, "kt": 100, "name": "Telfs"}]},
                 {"do": "land", "airport": "LOWI", "runway": "08"}]
    cues = [("flaps-up", 2), ("flaps-up", 22), ("flaps-up", 44), ("wp-Zirl", 2), ("wp-Zirl", 22), ("wp-Zirl", 50), ("wp-Zirl", 72), ("wp-Zirl", 95),
            ("wp-Seefeld", 25), ("wp-Moesern", 2), ("wp-Moesern", 28), ("wp-Moesern", 50), ("wp-Telfs", 2), ("wp-Telfs", 24)]
    s["shots"] = [{"name": f"s{i + 1}", "take": t, "cue": c, "delaySec": d, "stable": True} for i, (t, (c, d)) in enumerate(zip(TAKES, cues))]
    for n, b in enumerate(s["story"]["beats"]):
        b["viewer"] = "something"
        b["shots"] = [f"s{i + 1}" for i in range(14) if i * 5 // 14 == n]
    s["story"].update(question="Is there a way out without climbing over the mountains?", answer="Yes: the Seefeld saddle.")
    return s


def takes():
    return library(os.path.join(ROOT, "no-such-folder")).all()


def library(data, checkout=None, shipped=(), player=(), node=None):
    """The takes that come with the app and the skill: tests never look at this computer's Shot Director or simulator."""
    return moves.Library(data, checkout, (list(shipped), list(player)), node)


def assess(s, known=True, heights=hills, past=()):
    return plan.assess(s, takes(), lambda icao: airport() if known and icao == "LOWI" else None, heights, past)


def codes(r):
    return [p["code"] for p in r["problems"]]


KIT = {
    "README.md": """# Publish: a flight over the saddle

| Media | Video | Miniatures | Copy |
|---|---|---|---|
| YouTube | `videos/flight.mp4` | `miniatures/flight-thumb-1-ridge.jpg` | `youtube-flight.md` |

## Before posting (yours)

1. **The livery.** Fill in `[LIVERY CREDIT]` in `youtube-flight.md`.
2. Read each subreddit's rules.

## Order

1. The video.
2. The Short the day after.

## Not verified

- How the thumbnail does in the feed.
""",
    "youtube-flight.md": """# YouTube: the flight

- **Video:** `videos/flight.mp4`, 4:10 at 1920×1080.
- **Thumbnail:** `miniatures/flight-thumb-2-valley.jpg`. Test & compare with the others.
- **Settings:** category Gaming, not made for kids.

## Titles

| # | Title | Chars |
|---|---|---|
| 1 | Over the Saddle | 15 |
| 2 | **Can a Skyhawk Clear the Seefeld Saddle?** ← recommended | 39 |

## Description

Paste everything between the lines.

---

A Skyhawk looks for the low way out of the Inn valley.
Livery: [LIVERY CREDIT]

CHAPTERS
0:00 Take-off
---

## Tags

```
msfs 2020, cessna 172, innsbruck
```
""",
    "short-s1-saddle.md": """# Short S1: the saddle

- **Video:** `videos/short-s1-saddle.mp4`, 1080×1920.
- **Pick: cover 2.**

## YouTube Shorts
- Title (24 characters): `Can it clear the saddle?`
- Description:
  > Line one.
  > Line two #MSFS2020

## TikTok
> A caption for TikTok #msfs

## Facebook Reels

Use the Instagram caption.
""",
    "social.md": """# Social

### X / Bluesky

**Post 1** (link):
> Out now. [VIDEO LINK]

> Second post.

### Reddit (r/flightsim, r/MicrosoftFlightSim)

Read each subreddit's rules first.

**Title:** I flew a Skyhawk through the Seefeld saddle

**Body:**
> The saddle is at 1,200 m.
>
> Video: [VIDEO LINK]
""",
    "odd.md": "\x00\x01 nothing here | ---\n```\nunclosed",
}


def publish_kit(root):
    """A publish/ folder as the studio skill lays it out, with a video, a thumbnail pick and Short covers."""
    folder = os.path.join(root, "publish")
    for name, text in KIT.items():
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(text)
    for name in ["videos/flight.mp4", "videos/short-s1-saddle.mp4", "miniatures/flight-thumb-1-ridge.jpg", "miniatures/flight-thumb-2-valley.jpg",
                 "miniatures/short-s1-saddle-cover-1-a.png", "miniatures/short-s1-saddle-cover-2-b.png", "miniatures/card-1200x630.png"]:
        os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
        with open(os.path.join(folder, name), "wb") as f:
            f.write(b"x" * 10)
    return folder
