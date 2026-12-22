"""Asks the running simulator for one airport and prints it as JSON. Its own process, so a silent
simulator can't block the app.

    python -I airport_job.py <the skill's scripts folder> LOWI
"""
import json
import sys

sys.path.insert(0, sys.argv[1])
from sim import Sim, SimError

if __name__ == "__main__":
    try:
        sim = Sim("Sim Pilot app")
        try:
            print(json.dumps(sim.airport(sys.argv[2])))
        finally:
            sim.close()
    except SimError as e:
        sys.exit(str(e))
    except (AttributeError, OSError) as e:  # not Windows, or the DLL does not load
        sys.exit(f"SimConnect is not available here: {e}")
