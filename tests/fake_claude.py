"""Stands in for Claude Code in the tests: the same stream, no account. What it does depends on the words it gets."""
import json
import os
import sys
import time

text, args = sys.stdin.read(), sys.argv[1:]
session = args[args.index("--resume") + 1] if "--resume" in args else "s-1"
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": args, "text": text, "cwd": os.getcwd()}) + "\n")


def send(e):
    print(json.dumps({**e, "session_id": session}), flush=True)


def used(n):
    """A continued session reports the total of its requests so far."""
    return {"total_cost_usd": 0.25 * n, "modelUsage": {"claude-test": {"inputTokens": 10 * n, "outputTokens": 100 * n, "cacheReadInputTokens": 1000 * n,
                                                                       "cacheCreationInputTokens": 50 * n, "costUSD": 0.25 * n}}}


with open(os.environ["FAKE_LOG"], encoding="utf-8") as f:
    turn = 0
    for line in f:
        turn += "--json-schema" not in json.loads(line)["args"]


def end(say, block=None, **more):
    tail = "\n```sim-pilot\n" + json.dumps(block) + "\n```" if block is not None else ""
    send({"type": "result", "subtype": "success", "is_error": False, "result": say + tail, **used(turn), **more})


send({"type": "system", "subtype": "init"})
send({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "rateLimitType": "five_hour", "utilization": 0.42, "resetsAt": int(time.time()) + 7200,
                                                            "unifiedWindows": {"seven_day": {"utilization": 0.21, "resetsAt": int(time.time()) + 86400, "status": "allowed"}}}})
if "--json-schema" in args:
    time.sleep(float(os.environ.get("FAKE_WAIT", "0")))
    change = lambda path, v: {"op": "set", "path": path, "json": json.dumps(v)}
    if '"moves"' in args[args.index("--json-schema") + 1]:
        orbit = {"kind": "orbit", "durationSec": 16, "radius": 34, "height": 9, "fromDeg": 200, "toDeg": 20, "look": {"kind": "target", "point": [0, 0, 1]}}
        dive = {"kind": "path", "durationSec": 12, "ease": "in", "keys": [[-70, 60, -90], [-30, 26, -40], [-14, 7, -6], [-9, 2, 16]]}
        move = lambda title, description, text, large, **j: {"title": title, "description": description, "text": text, "large": large, "json": json.dumps(j)}
        data = {"moves": [move("Ridge reveal", "Sweeps from behind the tail to ahead of the nose as the ridge slides past.", "The far ridge moves against the wing, so the valley feels deep.", True, when={"onGround": False}, shots=[orbit]),
                          move("Dive and settle", "Falls onto the left wing from high behind, then circles away.", "The drop gives the height, the turn gives the calm after it.", False, when={"onGround": False}, shots=[dive, {**orbit, "fromDeg": -30, "toDeg": 150}]),
                          move("Broken", "x", "x", False, when={}, shots=[{**orbit, "radius": 9000}])]}
    elif '"concepts"' in args[args.index("--json-schema") + 1]:
        data = {"concepts": [{"title": t, "pitch": p, "question": q, "answer": "Yes, with minutes to spare.", "place": where, "airport": icao, "aircraft": "c172", "light": light,
                              "different": "A storm drives the story, and the route has no way back."} for t, p, q, where, icao, light in (
            ("Out through Seefeld", "A Skyhawk is boxed in by the Inn valley as cloud closes both ends. There is one low saddle left.", "Is there a way out without climbing over the mountains?", "Innsbruck, Austria", "LOWI", "September, an hour before sunset, clouds building"),
            ("The last strip north", "A supply flight follows a fjord to a gravel strip before the polar night comes down.", "Will there be light left to land?", "Svolvaer, Norway", "ENSH", "Late November, noon, a red sun on the horizon"),
            ("Dust on the canyon rim", "A lone aircraft races a sandstorm along the edge of a canyon to the only runway.", "Who gets to the runway first?", "Page, Arizona", "KPGA", "April, late afternoon, blowing dust"))]}
    else:
        data = {"proposals": [{"title": "Climb over the saddle earlier", "text": "Seefeld is crossed with 300 m to spare, and the climb starts right after Zirl.", "changes": [change("/legs/1/points/1/alt_ft", 5000)]},
                              {"title": "Somewhere else", "text": "x", "changes": [change("/project", "elsewhere")]}]}
    send({"type": "result", "subtype": "success", "is_error": False, "result": "", "structured_output": data, "total_cost_usd": 0.03,
          "modelUsage": {"claude-test-quick": {"inputTokens": 6000, "outputTokens": 900, "costUSD": 0.03}}})
    sys.exit()
send({"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 10, "output_tokens": 5}, "content": [{"type": "tool_use", "name": "Bash", "input": {"command": "python x", "description": "Look at what was filmed before"}}]}})
folder = text.split("This run's folder is `")[1].split("`")[0]
if "invent a new scenario" in text:
    time.sleep(float(os.environ.get("FAKE_WAIT", "0")))
    path = os.path.join(folder, "scenario.json")
    with open(path, encoding="utf-8") as f:
        old = json.load(f)
    with open(os.environ["FAKE_SCENARIO"], encoding="utf-8") as f:
        new = json.load(f)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({**new, "project": old["project"], "pilot": old["pilot"]}, f)
    end("A Skyhawk is boxed in by the Inn valley, and finds the low way out through Seefeld.",
        {"question": "Is this the story you want to film?", "options": ["Yes, keep it", "Another story"], "files": [], "done": True})
elif "back up the user's flight" in text:
    time.sleep(60)
elif "I allowed" in text:
    end("The samples are ready.", {"question": "Which music do you pick?", "options": ["Piano", "Strings"], "files": ["music/a.wav"], "pick": "one", "done": False, "cards": [
            {"title": "Piano", "text": "Quiet, then wide at the turn", "file": "music/a.wav"}, {"title": "Strings", "text": "Tense all the way", "file": "music/b.wav"}]})
elif "I pick" in text:
    end("The score is mixed into the video.", {"question": "", "options": [], "files": [], "done": True})
elif "close the run" in text:
    end("Remembered, restored, and no new takes.", {"question": "", "options": [], "files": [], "done": True, "steps": ["finish", "fly", "ask"]})
elif "music skill" in text:
    end("I need one more tool.", {"question": "", "options": [], "files": [], "done": False},
        permission_denials=[{"tool_name": "Bash", "tool_input": {"command": "curl https://example.com/a.wav"}}])
elif "review what was filmed" in text:
    end("12 shots work. Two need another try.", {"question": "Which shots shall I film again?", "options": [], "pick": "many", "files": [], "done": True, "cards": [
        {"title": "ridge-wide", "text": "Steady, the aircraft tiny against the ridge", "file": "review/a.png", "mark": "good"},
        {"title": "low-pass", "text": "The aircraft leaves the frame after 3 s", "file": "review/b.png", "mark": "bad"}]})
elif "please fail" in text:
    sys.exit("Invalid API key")
else:
    end("Plain words without a block.")
