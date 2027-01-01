# CLAUDE.md

A local web app over the sim-pilot skill of `clement75000/Claude-Skills`. Start with `README.md`.

## Layout

- `app.py`: starts it (`start.ps1` on Windows; keep it ASCII and working in Windows PowerShell 5.1).
  `simpilot/`: the server, standard library only.
  - `plan.py` works out the timeline and every problem; the page only draws it.
  - `claude.py` runs the skill's steps through Claude Code; `ideas.py` asks for proposals as data and tries them.
  - `store.py` holds run files, ground heights and airports; `skill.py` finds the skill. `Relief` is the ground as a picture, from
    terrain tiles: it never uses `Heights`, whose service allows few points an hour and which the safety check needs, and no warning is ever worked out from it.
  - `takes.py` lists every camera move (Shot Director's, packs, the player's files, the skill's) and checks takes. Never
    list one by hand; `python -m simpilot.takes` renews `built-in.sdpack`, the copy used when nothing newer is found.
    `takes_job.mjs` asks a Shot Director checkout through its own code.
  - `tryout.py` plays a new take in the simulator with the skill's `director.py` (`tryout_job.py` lets it be stopped);
    `pack.py` sends it to Shot Director's pack as a pull request, from a worktree of its own.
  - `publish.py` reads a flight's `publish/` kit into pieces and fields to paste, and keeps what is filled in and posted.
    `kitfile.py` has the two files the apps share: `publish/<id>.json`, one video with the chosen title and picture, and
    `publish/posted.json`. The studio skill owns both formats: when they change, change it too. Its examples are the tests.
  - `sounds.py` lists and serves the sounds the user downloaded (`in/media`, never committed), through the skill's own `sounds.py`.
  - `lan.py` pairs other devices on the local network (off by default); only the computer manages them.
- `hangar.json`, `packaging/build.py`: how Hangar (`clement75000/Hangar`, private) installs, starts and pairs the app, and the
  zip it downloads. That zip holds no program of ours, only the official, signed embeddable Python, so Smart App Control
  lets it run: keep it that way. `release.yml` publishes a release when a new `__version__` reaches `master`, `dev-build.yml` on every push to `master`. Hangar reads
  the `Open:` line and calls `/api/lan`: change them together with it. It gives no flights folder: the page asks and
  the app remembers, since two places to choose it would overwrite each other.
- `web/`: Preact and htm without a build step. `editor.mjs` is the state (undo, saving, conflicts).
  `view3d.mjs` is the 3D view beside the map and `scene3d.mjs` its drawing: only it loads three.js, when 3D is first opened.
  `camera.mjs` works out where a shot's camera is, for the flat drawing and for 3D; `sky.mjs` where the sun is and its light.
  `take.mjs` draws, asks for and tests camera moves. `sounds.mjs` is the Sounds tab, `publish.mjs` the Publish tab; `reader.mjs` shows a Markdown file with Copy keys (`md.mjs` in copy mode).
- `.claude/settings.json`: enables the skill (`media`) and the UI skills (`ui:design`, `ui:verify`) here, from the `claude-skills` marketplace.
- `tests/`: `python -B -m unittest discover -s tests`. `fake_claude.py` stands in for Claude Code.

## Rules

- **Never copy or change the skill's scripts.** Import them, or tell the user what the skill lacks.
- `scenario.json` is shared with Claude Code: keep unknown keys, never overwrite a newer version.
- A take leaves this computer only after its test: played to its end, then confirmed by the user (`Tryouts.passed`).
- Never end Claude Code while the pilot flies, and never put a cost limit on a step that may fly.
- No dependencies to install. Vendored files need a licence that allows use in an app that is not open source (MIT, Apache-2.0, OFL…, never GPL), kept beside them.
- The page's CSP allows no inline script or style in HTML; set styles through DOM properties.
- Costs of a continued session are running totals: take the difference (`claude.usage`).
- Tests must not call the real Claude Code or the network, nor read this computer's Shot Director (`helpers.library`).
- Never commit secrets, email addresses or local paths. Conventional Commits with a scope (`feat(plan): …`).

## Git workflow

When asked to commit, ship or merge, follow every step without asking again:

1. Never commit on `master`: branch first (`feat/…`, `fix/…`, `docs/…`).
2. Commit all changes, one commit per concern; run the tests before.
3. Push and open a pull request into `master` with `gh pr create`: what changes, and how it was tested.
4. Wait for the CI checks (`gh pr checks --watch`); fix any failure on the branch.
5. Merge with a merge commit, deleting the branch: `gh pr merge --merge --delete-branch`.
6. Switch back to `master`, pull, and delete the local branch if it is still there (`git branch -d <branch>`).
