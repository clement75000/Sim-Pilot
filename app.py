"""Sim Pilot: plan a flight for the sim-pilot skill in your browser.

    python app.py [--repo <folder>] [--skill <folder>] [--port 4391] [--no-open]

--repo   the repository whose out/media holds the runs, the one you use Claude Code in. The app
         remembers it, so it is needed once.
--skill  the sim-pilot skill's folder, if the app doesn't find it (or set SIM_PILOT_SKILL).

Ctrl+C stops the app. Your work is saved as you go.
"""
import argparse
import json
import os
import sys
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True


def main():
    if sys.version_info < (3, 10):
        sys.exit("Sim Pilot needs Python 3.10 or later.")
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--repo")
    a.add_argument("--skill")
    a.add_argument("--port", type=int, default=4391)
    a.add_argument("--no-open", action="store_true")
    o = a.parse_args()
    from simpilot import skill
    try:
        if o.skill:
            skill.choose(o.skill)
        skill.find()
    except skill.NoSkill as e:
        claude = skill.find_claude()
        if o.skill or os.environ.get("SIM_PILOT_SKILL") or not claude or not sys.stdin or not sys.stdin.isatty():
            sys.exit(str(e))
        print("The sim-pilot skill is not on this computer yet. It is in the media plugin of github.com/clement75000/Claude-Skills.")
        if input("Install it now with Claude Code? [Y/n] ").strip().lower() not in ("", "y", "yes"):
            sys.exit(str(e))
        print("Installing...", flush=True)
        wrong = skill.install(claude, HERE)
        if wrong:
            sys.exit(f"The skill could not be installed: {wrong}")
    from simpilot import server, store
    memory = os.path.join(store.data_folder(), "settings.json")
    try:
        with open(memory, encoding="utf-8") as f:
            last = json.load(f).get("repo")
    except (OSError, ValueError, AttributeError):
        last = None
    repo = o.repo or last
    if not repo or not os.path.isdir(repo):
        sys.exit((f"{repo} is not a folder. " if repo else "") + "Say which repository holds the runs: python app.py --repo <folder>")
    repo = os.path.abspath(repo)
    if repo != last:
        os.makedirs(os.path.dirname(memory), exist_ok=True)
        store.write_file(memory, json.dumps({"repo": repo}).encode("utf-8"))
    try:
        app = server.App(repo, port=o.port)
    except OSError:  # taken, perhaps by another Sim Pilot: any free port will do
        app = server.App(repo)
    try:
        claude = app.claude.program()[-1]
    except store.Refused:
        claude = "not found. You can plan by hand, but ideas and the steps need it: https://code.claude.com/docs"
    print(f"Runs:  {app.runs.root}\nSkill: {skill.find()}\nClaude Code: {claude}\nOpen:  {app.url}", flush=True)
    if app.lan_http:
        where = ", ".join(app.lan_view()["addresses"]) or "no network found"
        print(f"Other devices: {where} (pair them under Settings, Other devices)", flush=True)
    elif app.lan.state["on"]:
        print(f"Other devices: {app.lan_error}", flush=True)
    print("Ctrl+C stops the app.", flush=True)
    if not o.no_open:
        webbrowser.open(app.url)
    try:
        app.http.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.http.server_close()


if __name__ == "__main__":
    main()
