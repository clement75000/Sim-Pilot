"""Runs the skill's director.py so that it can be stopped from outside without a console: python tryout_job.py <director.py> <shot list> <stop file>

When the stop file appears, the director gets the Ctrl+C it knows: it stops the take and closes the recording properly."""
import _thread
import json
import os
import runpy
import sys
import threading
import time

director, film, stop = sys.argv[1:]
with open(film, encoding="utf-8") as f:
    plan = json.load(f)
log = os.path.join(plan["project"], "logs", plan["name"] + ".shots.jsonl")
video = os.path.join(plan["project"], "raw", plan["name"] + ".mkv")


def watch():
    while not os.path.exists(stop):
        time.sleep(0.1)
    # Between starting the recording and its first shot, the director doesn't close it when interrupted: wait until it can.
    seen = None
    while seen is None or time.time() - seen < 2.5:
        if os.path.exists(log):
            seen = seen or time.time()
        elif not os.path.exists(video):
            break
        time.sleep(0.1)
    _thread.interrupt_main()


threading.Thread(target=watch, daemon=True).start()
sys.argv = [director, film, "--record"]
sys.path[0] = os.path.dirname(director)
runpy.run_path(director, run_name="__main__")
