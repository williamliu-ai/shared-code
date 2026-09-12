"""Shared helpers: default roots, streaming JSONL, masking, timestamps, percentiles."""
import json
import os
import re
import datetime


def default_roots():
    home = os.path.expanduser("~")
    return {
        "claude_root": os.path.join(home, ".claude", "projects"),
        "codex_root": os.path.join(home, ".codex", "sessions"),
    }


def iter_jsonl(path, stats=None):
    """Yield parsed JSON objects line by line. Never loads the file whole."""
    with open(path, "r", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                if stats is not None:
                    stats["bad_lines"] = stats.get("bad_lines", 0) + 1
                continue
            if stats is not None:
                stats["records"] = stats.get("records", 0) + 1
            yield obj


def mask(value, max_keys=40):
    """Structural example: strings -> <...>, numbers -> <num>, lists truncated to first element."""
    if isinstance(value, dict):
        return {k: mask(v, max_keys) for k, v in list(value.items())[:max_keys]}
    if isinstance(value, list):
        return [mask(value[0], max_keys)] if value else []
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return "<num>"
    if isinstance(value, str):
        return "<...>"
    return "<?>"


def to_iso(ts):
    """Accept ISO strings, epoch seconds, or epoch milliseconds; return ISO-8601 UTC string or None."""
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        if ts > 1e11:
            ts = ts / 1000.0
        try:
            return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(ts, str):
        return ts
    return None


def iso_to_epoch(ts):
    if not isinstance(ts, str):
        return None
    s = ts.rstrip("Z")
    s = re.sub(r"\.\d+$", "", s)
    s = re.sub(r"\+00" + r":00$", "", s)
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, fmt).replace(tzinfo=datetime.timezone.utc).timestamp()
        except ValueError:
            continue
    return None


def month_of(ts):
    iso = to_iso(ts)
    return iso[:7] if iso else None


class MinMax:
    def __init__(self):
        self.first = None
        self.last = None

    def add(self, ts):
        iso = to_iso(ts)
        if not iso:
            return
        if self.first is None or iso < self.first:
            self.first = iso
        if self.last is None or iso > self.last:
            self.last = iso

    def as_dict(self):
        return {"first": self.first, "last": self.last}


def percentiles(values, points=(0, 50, 90, 100)):
    if not values:
        return {"count": 0}
    vals = sorted(values)
    out = {"count": len(vals), "sum": sum(vals)}
    for p in points:
        idx = min(len(vals) - 1, int(round((p / 100.0) * (len(vals) - 1))))
        out["p%d" % p] = vals[idx]
    out["mean"] = out["sum"] / len(vals)
    return out


def slugify_path(path):
    """Claude Code project-dir naming: every non-alphanumeric character becomes '-'."""
    return re.sub(r"[^A-Za-z0-9]", "-", path or "")


def strip_home(path):
    """Replace the user's home directory prefix with '~' for display."""
    home = os.path.expanduser("~")
    if isinstance(path, str) and home and path.startswith(home):
        return "~" + path[len(home):]
    return path


def counter_top(counter, n):
    return [[k, v] for k, v in counter.most_common(n)]
