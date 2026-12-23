"""Stands in for the GitHub CLI: keeps pull requests in the file FAKE_GH names."""
import json
import os
import sys

path, args = os.environ["FAKE_GH"], sys.argv[1:]
rows = json.load(open(path)) if os.path.exists(path) else []
if args[:2] == ["pr", "list"]:
    print(json.dumps([{k: r[k] for k in ("headRefName", "url")} for r in rows]))
elif args[:2] == ["pr", "create"]:
    rows.append({"headRefName": args[args.index("--head") + 1], "url": f"https://github.com/x/y/pull/{len(rows) + 1}", "args": args})
    json.dump(rows, open(path, "w"))
    print(rows[-1]["url"])
else:
    sys.exit("unknown")
