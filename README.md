# Sim Pilot

A desk for the [sim-pilot skill](https://github.com/clement75000/Claude-Skills): invent a flight for Microsoft Flight
Simulator, shape it, have it flown and filmed, then review, cut and score it. You use screens and buttons, not a chat.
Claude Code does the work behind them, with your own account.

- **Concepts first.** Ask for three flights, pick a card, and only then does the skill do the full work.
- **A timeline you can edit.** Terrain, route, waypoints and shots on one axis, checked as you drag. A map, too.
- **Ideas where you need them.** Other stories, routes, light, shots, a fix for a problem, or a critic. Each idea is
  tried against the terrain and the skill's rules, previewed on the timeline, and used with one click. Undo works.
- **The skill's steps as buttons.** Invent, film, review, cut, music, finish. Shots to review, music samples and videos
  come back as cards to look at, listen to and pick.
- **What it costs, always in sight.** Tokens and estimated cost of each request, flight, step and model, what a step
  usually costs before you start it, your plan's limits, a model choice and a cost limit.

## Install on Windows

Download `sim-pilot-<version>-win-x64.zip` from the [latest release](https://github.com/clement75000/Sim-Pilot/releases/latest),
unzip it, and double-click **Sim Pilot.cmd**. The **Sim Pilot launcher** opens and installs Sim Pilot for you only, in
`%LOCALAPPDATA%\Programs\Sim Pilot`: no administrator rights, a Start menu shortcut (and one on the desktop if you
like), and an entry in **Settings, Apps** to remove it. Then the zip can go. From the Start menu, the launcher:

- **checks what Sim Pilot needs**, each with a fix: Claude Code (install, sign in), the sim-pilot skill (installed
  through Claude Code), the flights folder (a folder picker), and for filming and the cut ffmpeg, Node.js and the
  simulator. The installs go through winget, each in its own window.
- **starts Sim Pilot** and opens it in your browser, by itself if you like; **Stop** ends the app only, never a step
  Claude is doing or a flight being flown.
- **pairs other devices**: turns them on or off, shows the address and the 6-digit pairing code (and a new one),
  and lists the paired devices with **Remove**, as **Settings, Other devices** does in the app.
- **updates** to the latest **Stable** release or to **Development** (the newest commit on `master`), and goes back
  to the previous version. While this repository is private, updates need the GitHub CLI, signed in (`gh auth login`).
- **uninstalls**, and if you choose deletes the settings and paired devices too. Your flights always stay.

Nothing in the zip is a program of ours: it brings the official embeddable Python, signed by the Python Software
Foundation, and the rest is Python, HTML and one `.cmd`. Windows' Smart App Control blocks unsigned programs it
doesn't know; it lets these run. Sim Pilot's steps use that Python too when the computer has no other.

To release, set `__version__` in `simpilot/__init__.py`, merge, and push the tag `v<version>`: the **release**
workflow tests, builds with `installer/build.py`, checks every program in the zip is signed, tries an install and
publishes the release. Run it by hand to get the zips as an artifact only.

The release also holds `sim-pilot-<version>-hangar.zip`, which Hangar, a private installer, starts from `hangar.json`.
Every push to `master` refreshes the same zip in the `dev-build` prerelease.

## Start from this folder

You need Windows with the simulator for filming (planning works anywhere), Python 3.10 or later, and
[Claude Code](https://code.claude.com/docs), signed in once: the `claude` command, or else its VS Code extension. The skill comes from the `media` plugin of Claude-Skills:
the app offers to install it when it is missing.

On Windows, in PowerShell, from this folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

The first time, it asks which repository to keep the flights in (Enter for this one, where git ignores them), and the
app remembers it. To choose another folder, change it under **Settings, Files**, or add
`-Repo <folder>`. Flights already made stay in the old one. If the skill isn't found, add `-Skill <folder of the sim-pilot skill>`. The app opens in your browser,
and Ctrl+C stops it. Once the repository is known, a double-click on `sim-pilot.cmd` starts the app too.

On another system, planning works with:

```bash
python app.py --repo <the repository you use the skill in>
```

## How it works

- Every flight is `out/media/<date>-<name>/scenario.json` in your repository, the same file the skill uses in Claude
  Code. Change it in either place: the app shows outside changes, and asks before anything of yours is overwritten.
- The app imports the skill's own scripts for its checks and never changes them.
- **Camera moves** are all of Shot Director's, new ones too: its built-in takes and sequences, its packs, the skill's
  `epic-*` takes, and the takes you save as files. They are read from a `Shot-Director` checkout beside this repository
  (or `SD_REPO`; it needs Node.js and `pnpm install` there), else from the installed add-on when it ships its list, else
  from a copy in the app. A sequence made in Shot Director's panel appears once you press **Save file** there. Before
  filming, the app puts the takes a flight uses into its `takes` folder.
- **Steps** run Claude Code in your repository. It may read and edit files there, search the web, and run Python, Node
  and ffmpeg. Any other command stops it, and you decide on screen.
- **Ideas** are small separate requests with no tools. They can change nothing until you choose one.
- **Stop** tells the pilot to hand the aircraft back before Claude Code is ended. Closing the app stops nothing: open it
  again and the work is still there.

## Make a camera move

On a shot, **Make a variant of this one** or **Make a new camera move**, and say what the camera should do. Claude draws
three, shown from above and from the side. **Use for** the shot, or **Keep for later**: it then stays under Made here,
for every flight.

To share one in Shot Director's `cinematic-flight` pack, it has to be tested first:

1. **Test it in the simulator** plays it on the aircraft you have loaded and records it (Windows, with Shot Director and
   ffmpeg). The app never flies for this: it waits up to 5 minutes for the aircraft to be in the air, or as the move
   needs it. A recording of the flight that shows the move to its end counts too.
2. Watch the recording, then **It looks right**, or **Change it** to draw three more from it.
3. **Add to the Shot Director pack** opens a pull request to `dev` in the `Shot-Director` checkout's repository, or joins
   the one still open. It needs git, the GitHub CLI signed in, and Node.js, and never touches your checkout. Nothing is
   added without a passed test, and a move changed since has to be tested again.

## Sounds

A new flight comes with a short list of sounds: one music track and a few effects. The **Sounds** tab gives, for each,
the words to search in the YouTube Audio Library, the filters, the length, and the shots it is for.

1. Download into `in/media` in your flights folder (**Open the folder**), under the names YouTube gives.
2. Choose the file and its licence on the sound's card, or **Do without it**.

Filming doesn't wait. The Cut step asks about whatever is still missing, and the Music step fits the track to every
cut and mixes the effects in. Without a track, it makes samples to pick from. The files stay for your later flights,
and are never committed. Tracks that need no attribution are for videos on YouTube: Publish says which videos those are.

## Publish

The **Publish** tab holds only what gets posted, from the `publish/` folder that the Cut step writes. Everything Claude
made along the way stays under **Work files**.

- **One card per piece**: the YouTube video, each Short, the Reddit post, then the other posts. Each card has the
  video and the thumbnails to download, and on the computer **Show in folder**, to drag a file into an upload page.
- **Every text to paste**, with its own Copy key and its length against the platform's limit. That covers the
  10 titles (the recommended one first), the description and the tags. A Short has a title, a description and a
  caption for each of TikTok, Reels and Facebook. Reddit has a title, and a body in Markdown.
- **Fill in once.** A placeholder such as `[FLIGHTSIM.TO LINK]` is typed once, kept for later flights too, and put
  into every text you copy.
- **Read the file** opens any copy file in the app, formatted. The whole file, each section and each block to paste
  have their own Copy key.
- **Posted on…** keeps a tick, the date and an optional link for each place a piece is posted to. The Publish
  tab's badge counts the places left.

The app never changes the copy files, and it uploads nothing: you post.

## Free up space, start again

- **Files, Free up space** deletes what a flight made, by kind: temporary files, edit working files, checks, logs, raw
  footage, music, finished videos, camera moves, your saved flight, lessons, the conversation, or the whole flight. Downloaded sounds stay.
  What needs you or the simulator to make again is not ticked by default. Nothing is deleted while Claude works on the
  flight or the pilot flies it.
- **Make it, Clear the flight plan** empties the story, scene, route, shots or sounds, and keeps the files. Undo brings them back.
- **Make it, Start this flight again from scratch** deletes everything the flight made and its conversation, so the
  steps start again from Invent. It keeps the plan and your saved flight unless you untick them.

## Costs

The amounts are Claude Code's estimates at API prices, not a bill. With a subscription, requests count against your
plan's limits, which Claude Code reports with each request. Ideas use Sonnet and stop at $0.50 each; change both under
Settings. A cost limit for steps never applies to filming, reviewing or finishing: it would leave an aircraft flying.

## Other devices

To use the app from a tablet or phone, such as one beside the simulator, turn on **Settings, Other devices**. It then
also listens on your local network and shows its address and a 6-digit pairing code. Open the address on the device
and type the code. A code works for one device, for 10 minutes, and stops after 5 wrong tries; new codes, removing
devices and turning it off are done on the computer only. A paired device can do all you can, Claude's steps
included, so pair only your own. The connection is not encrypted: use it on a network you trust, such as your home.
Windows may ask whether Python may use the network the first time: allow it for private networks.

## Privacy

The app listens on your computer only, unless you turn on other devices (above). Coordinates of your route go to
open-meteo.com for ground heights, place searches go there too, and the map loads tiles from OpenTopoMap or
OpenStreetMap (choose "No map" to stop that). What you ask, and the flight, go to Claude through Claude Code.

## Licence

GPL-3.0. Preact and htm (MIT and Apache-2.0) and the B612 font (OFL) are in `web/vendor`, with their licences.
