"""Convert a local timing file into path-free, aggregate run rows.

This intentionally does not retain prompts, answers, commands, or transcript text.
"""
import json
import sys


def main(path):
    rows = []
    with open(path) as handle:
        for line in handle:
            question, run, wall_s, status = line.rstrip("\n").split("\t")
            rows.append({"question": question, "run": run, "wall_s": round(float(wall_s), 2),
                         "exit_code": int(status)})
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
