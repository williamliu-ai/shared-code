"""Read profile: how much of a harness session's input is file content pulled in by tool calls.

Answers, per session and per pseudonymous project, the questions a read-delegation policy (a hook
that blocks whole-file reads over N lines and hands them to a cheap model) would have to be judged
by before it is adopted:

- how many bytes of tool results are whole-file reads, targeted reads (offset / limit, head / tail /
  sed ranges), piped bash reads, searches, edits, errors, or other tool output;
- how much of that read volume sits above each line threshold, and how often a large read is followed
  by an edit of the same file in the same session (a delegated summary would still need the real
  lines — the double-read case);
- how often the same file is read whole more than once in a session;
- an order-of-magnitude token view: read bytes / 4 against the session's uncached input tokens (the
  first read is paid uncached), and read bytes × the number of later requests before compaction
  against the cached input tokens (every later request re-sends the read as a cached prefix).

Everything is metadata: no file content, path, command, prompt text, or project slug reaches the
report. Byte counts are UTF-8 bytes of the result text as the model saw it. Token figures are
estimates (`chars_per_token` = 4) reported as ratios beside the harness's own token counters, never
as a saving. Read-only over the native logs; stdlib only.

Shell classification is a heuristic over command text, not a shell. It understands quoting,
backslashes, `&&` / `||` / `;` / newline chains, pipelines, redirections (including fd forms and
`<` input files), here-documents, `bash -lc '<script>'` wrappers (as scoped groups), `cd` inside a
chain, comments, option clusters and option values of the read verbs, `-` as stdin, `sed -i`,
multi-expression `sed`, and Codex's JavaScript `exec` batches. Documented limitations, each judged too rare on real logs to move any
reported class by a measurable amount: shell functions and aliases, `eval`, command substitution
`$(...)`, process substitution `<(...)`, `xargs` / `find -exec` fan-out (classified by their first
verb), a shell wrapper in a later pipeline stage (`cat f | bash -lc "head -5"`), brace expansion,
globs (an operand is recorded as written), `cd` effects that depend on a variable, a quoted tilde
(expanded like an unquoted one; 15 of 222,433 shell outputs on the reference machine), `env -C`
after a valued option or around a wrapper, and — for Codex JavaScript batches — a script whose
running placeholder already carries some child objects before `wait` returns the rest (59 outputs,
0.004 % of bytes), an async callback with a block body that prints inside it (484, 0.43 %), and an
`apply_patch` heredoc run through `tools.exec_command` with its own `workdir` (328, 0.02 %). Each
was measured on the reference machine's logs before being left as a limitation. A read whose operands cannot be resolved still counts as a read; only its reread and
edit-after-read joins are missed.
"""
import collections
import hashlib
import hmac
import json
import os
import re
import shlex

from . import claude as CL
from . import codex as CX
from . import common as C

CHARS_PER_TOKEN = 4
DEFAULT_THRESHOLDS = (200, 350, 500, 1000)


def load_key():
    """Use a caller-provided key, or create a local pseudonymisation key."""
    value = os.environ.get("LOGMINE_REDACT_KEY")
    if value:
        return value.encode("utf-8")
    state = os.environ.get("LOGMINE_STATE_DIR", os.path.join(os.path.expanduser("~"), ".logmine"))
    os.makedirs(state, mode=0o700, exist_ok=True)
    path = os.path.join(state, "reads.hmac")
    if os.path.exists(path):
        with open(path, "rb") as handle:
            return handle.read().strip()
    key = os.urandom(32).hex().encode("ascii")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(key + b"\n")
    return key

READ_TOOLS = {"Read"}
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SEARCH_TOOLS = {"Grep", "Glob", "LS"}
CODEX_SHELL_TOOLS = {"shell", "exec_command", "exec", "container.exec", "local_shell", "shell_command", "bash"}
CODEX_PATCH_TOOLS = {"apply_patch"}
ENTRYPOINTS = {"cli", "sdk", "sdk-ts", "sdk-py", "sdk-cli", "subagent"}

WHOLE_READ_VERBS = {"cat", "bat", "less", "more", "nl"}
TARGETED_READ_VERBS = {"head", "tail"}
SEARCH_VERBS = {"rg", "grep", "egrep", "fgrep", "ag", "ack", "find", "fd", "awk"}
SHELL_WRAPPERS = {"bash", "sh", "zsh", "dash"}
WRAPPER_FLAGS = {"-c", "-lc", "-ec", "-euc", "-exc", "-eo", "-euo"}
# options that consume the next token, per read verb (so option values are never taken for file operands)
VALUE_OPTS = {
    "head": {"-n", "-c", "--lines", "--bytes"},
    "tail": {"-n", "-c", "--lines", "--bytes", "--pid", "-s", "--sleep-interval"},
    "nl": {"-b", "-d", "-f", "-h", "-i", "-l", "-n", "-s", "-v", "-w"},
    "bat": {"--line-range", "-r", "-l", "--language", "--style", "--theme", "--pager", "-m", "--map-syntax", "--tabs", "--wrap", "--terminal-width"},
    "sed": {"-e", "-f", "--expression", "--file", "-l", "--line-length"},
    "cat": set(), "less": set(), "more": set(),
}
SED_RANGE = re.compile(r"^\s*\d+\s*(?:,\s*(?:\d+|\$))?\s*p(?:\s*;\s*\d+\s*(?:,\s*(?:\d+|\$))?\s*p)*\s*;?\s*$")
# Codex's `exec` custom tool runs a JavaScript snippet against a `tools` object: `tools.exec_command({cmd: "..."})`,
# arrays of command strings mapped over `tools.exec_command`, `tools.apply_patch({patch})`, and plain JS over results
JS_TOOLS = re.compile(r"\btools\s*\.\s*[A-Za-z_]+\s*\(")
JS_STR = re.compile(r"\"((?:\\.|[^\"\\\n])*)\"|'((?:\\.|[^'\\\n])*)'|`([^`]*)`")
JS_CMD = re.compile(r"(?<![\w$])[\"']?cmd[\"']?\s*:\s*(?=[\"'`])")
JS_WORKDIR = re.compile(r"(?<![\w$])[\"']?workdir[\"']?\s*:\s*(?=[\"'`])")
JS_EXEC_CALL = re.compile(r"\bexec(?:_command)?\s*\(")
JS_RESUME = re.compile(r"\bwrite_stdin\s*\(\s*\{[^}]*?\bsession_id\s*:\s*[\"']?(\d+)")
PATCH_FILE = re.compile(r"^\*\*\* (?:Update|Add) File: (.+?)\s*$", re.M)
OPAQUE_ID = re.compile(r"^(?:[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|agent-[0-9a-fA-F]{6,})$")
CODEX_FAILED = re.compile(r"^(?:Process exited with code|Exit code:)\s*(-?\d+)\s*$", re.M)
CODEX_RUNNING = re.compile(r"^(?:Script running with cell ID|Process running with session ID)\s*(\S+)\s*$", re.M)
CODEX_RESUME_TOOLS = {"wait", "write_stdin"}   # return the rest of a yielded script (`cell_id`) / process (`session_id`)


# ----------------------------------------------------------------------------- shell scanning

class _Stage:
    __slots__ = ("text", "stdout_redirected", "heredoc", "stdin_file")

    def __init__(self):
        self.text, self.stdout_redirected, self.heredoc, self.stdin_file = "", False, None, None


class _Segment(list):
    """A pipeline (list of stages); `enter` / `leave` count the wrapper sub-shells that open / close here."""
    __slots__ = ("enter", "leave")

    def __init__(self, stages=(), enter=0, leave=0):
        super().__init__(stages)
        self.enter, self.leave = enter, leave


def _scan(cmd):
    """Split a command line into segments (`&&`, `||`, `;`, newline) of pipeline stages (`|`), honouring
    quotes and backslashes. Redirections are removed from the stage text: an stdout redirection to a
    file marks the stage, an input redirection records the file; a here-document body is captured on
    the stage and never parsed as text."""
    segments, stages, st = [], [], _Stage()
    i, n = 0, len(cmd or "")
    in_sq = in_dq = False
    heredoc = None   # (owner stage, delimiter) declared on the current line; its body starts at the next newline

    def end_stage():
        nonlocal st
        if st.text.strip() or st.heredoc is not None or st.stdin_file:
            stages.append(st)
        st = _Stage()

    def end_segment():
        nonlocal stages
        end_stage()
        if stages:
            segments.append(_Segment(stages))
        stages = []

    while i < n:
        ch = cmd[i]
        if in_sq:
            st.text += ch
            if ch == "'":
                in_sq = False
            i += 1
            continue
        if in_dq:
            st.text += ch
            if ch == "\\" and i + 1 < n:
                st.text += cmd[i + 1]
                i += 2
                continue
            if ch == '"':
                in_dq = False
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            if cmd[i + 1] == "\n":
                pass                  # a line continuation: the two lines join
            else:
                st.text += ch + cmd[i + 1]
            i += 2
            continue
        if ch == "'":
            in_sq = True
            st.text += ch
            i += 1
            continue
        if ch == '"':
            in_dq = True
            st.text += ch
            i += 1
            continue
        if ch == "#" and (not st.text or st.text[-1] in " \t"):
            while i < n and cmd[i] != "\n":
                i += 1             # a comment runs to the end of the line
            continue
        if cmd.startswith("&&", i) or cmd.startswith("||", i):
            end_segment()
            i += 2
            continue
        if ch == "\n" and heredoc is not None:
            owner, delim = heredoc
            m = re.compile(r"\n(.*?)(?:\n[ \t]*" + re.escape(delim) + r"[ \t]*(?=\n|\Z)|\Z)", re.S).match(cmd, i)
            owner.heredoc = m.group(1) if m else ""
            i = m.end() if m else n
            heredoc = None
            end_segment()
            continue
        if ch in ";\n":
            end_segment()
            i += 1
            continue
        if cmd.startswith("<<", i) and not cmd.startswith("<<<", i):
            m = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1").match(cmd, i)
            st.heredoc = ""
            if m:
                heredoc = (st, m.group(2))
                i = m.end()
            else:
                i += 2
            continue
        if cmd.startswith("|&", i):
            end_stage()
            i += 2
            continue
        if ch == "|":
            end_stage()
            i += 1
            continue
        if ch in "<>&" and (ch != "&" or cmd.startswith("&>", i)):
            # a redirection: optional fd digits glued before it, an operator, and a target word
            fd = ""
            while st.text and st.text[-1].isdigit() and (len(st.text) == 1 or not st.text[-2].isalnum()):
                fd = st.text[-1] + fd
                st.text = st.text[:-1]
            if fd and st.text and st.text[-1] not in " \t":
                st.text += fd        # digits were part of a word, not an fd
                fd = ""
            op = next(o for o in ("&>>", "&>", ">>", ">&", ">|", ">", "<<<", "<&", "<>", "<") if cmd.startswith(o, i))
            i += len(op)
            while i < n and cmd[i] in " \t":
                i += 1
            target, j = "", i
            q = None
            while j < n:
                c = cmd[j]
                if q:
                    if c == q:
                        q = None
                    target += c
                elif c == "\\" and j + 1 < n:
                    target += c + cmd[j + 1]
                    j += 2
                    continue
                elif c in "'\"":
                    q = c
                    target += c
                elif c in " \t;|&<>\n":
                    break
                else:
                    target += c
                j += 1
            i = j
            to_fd = target.lstrip("&").isdigit() if op in (">&", "<&") or target.startswith("&") else False
            if op.startswith("&") or (op in (">", ">>", ">|") and fd in ("", "1")) or (op == ">&" and not to_fd and fd in ("", "1")):
                if not to_fd:
                    st.stdout_redirected = True
            elif op == "<" and fd in ("", "0") and target:
                st.stdin_file = _tokens(target)[0] if _tokens(target) else target
            continue
        st.text += ch
        i += 1
    if heredoc is not None:
        heredoc[0].heredoc = ""
    end_segment()
    return segments


def _tokens(text):
    try:
        return shlex.split(text, posix=True)
    except ValueError:
        return text.split()


def _verb_and_args(tokens):
    """Skip env assignments and wrappers (`sudo`, `command`); return (verb, remaining args)."""
    i, closers = 0, []
    openers = {"if": "fi", "then": "fi", "else": "fi", "elif": "fi", "do": "done", "while": "done", "until": "done", "(": ")", "{": "}"}
    while i < len(tokens) and (re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[i]) or tokens[i] in ("sudo", "command", "nice", "time", "env")
                               or tokens[i] in ("if", "then", "else", "elif", "fi", "do", "done", "while", "until", "!", "(", ")", "{", "}")):
        if tokens[i] in openers:
            closers.append(openers[tokens[i]])
        if tokens[i] == "env":
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                if tokens[i] in ("-S", "--split-string") and i + 1 < len(tokens):
                    tokens = tokens[:i] + _tokens(tokens[i + 1]) + tokens[i + 2:]   # `env -S 'cat f'`
                    break
                i += 2 if tokens[i] in ("-u", "--unset", "-C", "--chdir") else 1
            continue
        i += 1
    if i >= len(tokens):
        return None, []
    args = tokens[i + 1:]
    while args and closers and args[-1] in closers:
        args = args[:-1]         # a closer that matches a skipped opener (`if …; then cat f; fi`, `( cat f )`)
    return os.path.basename(tokens[i]), args


def _wrapped_script(stage):
    """`bash -lc "<script>"` (Codex's shell tool, some Claude calls) → the script; else None."""
    if stage.heredoc is not None:
        return None
    verb, args = _verb_and_args(_tokens(stage.text))
    if verb in SHELL_WRAPPERS:
        i = 0
        while i < len(args):
            a = args[i]
            if a in ("-o", "+o"):
                i += 2                # `-o pipefail`
                continue
            if re.match(r"^-[a-zA-Z]*c$", a) or a == "--command":
                return args[i + 1] if i + 1 < len(args) else None
            if a.startswith("-") and len(a) > 1:
                if a.endswith("o"):
                    i += 1            # `-eo pipefail`: a cluster ending in o consumes the next token
                i += 1
                continue
            break
    return None


def _segments(cmd, depth=0):
    """`_scan` plus in-place expansion of shell wrappers as scoped groups: the wrapper's script replaces
    its stage; the wrapper's stdout redirection and any outer pipeline stages apply to every inner
    segment (`bash -lc 'cat f; cat g' | wc -l` pipes both), and `enter` / `leave` bracket the group so
    a `cd` inside it does not leak out."""
    out = []
    for stages in _scan(cmd):
        script = _wrapped_script(stages[0]) if stages else None
        if script is None or depth > 3:
            out.append(stages)
            continue
        inner = _segments(script, depth + 1)
        if not inner:
            continue
        outer_rest, redirected, stdin_file = list(stages[1:]), stages[0].stdout_redirected, stages[0].stdin_file
        for k, seg in enumerate(inner):
            if redirected and seg:
                seg[-1].stdout_redirected = True     # the wrapper's own output goes to a file
            if stdin_file and seg and seg[0].stdin_file is None:
                seg[0].stdin_file = stdin_file       # `bash -lc 'cat' <f`: the inner command inherits the input file
            seg = _Segment(list(seg) + outer_rest, enter=seg.enter + (1 if k == 0 else 0), leave=seg.leave + (1 if k == len(inner) - 1 else 0))
            out.append(seg)
    return out


def _sed_scripts(args):
    """Every sed script: `-e X`, `-eX`, `--expression=X`, else the first non-option token."""
    scripts, skip = [], False
    for i, a in enumerate(args):
        if skip:
            skip = False
            continue
        if a in ("-e", "--expression") or (re.match(r"^-[a-zA-Z]*e$", a) and not a.startswith("--")):
            if i + 1 < len(args):
                scripts.append(args[i + 1])
            skip = True
        elif a.startswith("--expression="):
            scripts.append(a[len("--expression="):])
        elif re.match(r"^-[a-zA-Z]*e.", a) and not a.startswith("--"):
            scripts.append(a[a.index("e", 1) + 1:])   # `-e'1,20p'` or a cluster `-ne'1,20p'`
        elif a in ("-f", "--file"):
            skip = True
    if not scripts:
        first = next((a for a in args if not a.startswith("-")), None)
        if first is not None:
            scripts.append(first)
    return scripts


def _operands(verb, args):
    """File operands of a read stage: option values (`-n 5`, `-fn 20`, `-b a`, `--line-range 1:20`) and
    sed's scripts are consumed, options are skipped, `--` ends option parsing; a lone `-` (stdin) is
    dropped here and reported by `_uses_stdin`."""
    out, skip, only_operands = [], False, False
    has_e = any(a in ("-e", "--expression") or a.startswith("--expression=") or (re.match(r"^-[a-zA-Z]*e", a) and not a.startswith("--")) for a in args)
    script_seen = verb != "sed" or has_e
    values = VALUE_OPTS.get(verb, set())
    for a in args:
        if skip:
            skip = False
            continue
        if not only_operands and a == "--":
            only_operands = True
            continue
        if not only_operands and a.startswith("-") and len(a) > 1:
            if a in values or (verb in TARGETED_READ_VERBS and re.match(r"^-[a-zA-Z]*[nc]$", a)) or (verb == "sed" and re.match(r"^-[a-zA-Z]*e$", a) and not a.startswith("--")):
                skip = True          # `-n 5`, `-fn 20`, `-b a`, `-ne '<script>'`: the next token is the option's value
            continue
        if not script_seen:
            script_seen = True
            continue
        if a == "-":
            continue                 # stdin (POSIX: also after `--`; a file literally named `-` is written `./-`)
        out.append(a)
    return out


def _uses_stdin(args):
    return any(a == "-" for a in args)


def _stage_info(stage):
    """(kind, operands, uses_stdin) of one pipeline stage: kind ∈ 'whole' | 'targeted' | 'search' | None."""
    if stage.heredoc is not None:
        return None, [], False
    verb, args = _verb_and_args(_tokens(stage.text))
    if verb is None:
        return None, [], False
    opts = args[:args.index("--")] if "--" in args else args     # options end at `--`
    if verb == "bat":
        sliced = any(a in ("-r", "--line-range") or a.startswith("--line-range=") or (a.startswith("-r") and not a.startswith("--")) for a in opts)
        return ("targeted" if sliced else "whole"), _operands(verb, args), _uses_stdin(args)
    if verb in WHOLE_READ_VERBS:
        return "whole", _operands(verb, args), _uses_stdin(args)
    if verb in TARGETED_READ_VERBS:
        follows = any(a in ("--follow",) or a.startswith("--follow=") or re.match(r"^-[a-zA-Z]*[fF]", a) for a in opts)
        if verb == "tail" and follows:
            return None, [], False
        return "targeted", _operands(verb, args), _uses_stdin(args)
    if verb == "sed":
        in_place = any(a in ("-i", "--in-place") or a.startswith("--in-place=") or re.match(r"^-[a-zA-Z]*i", a) for a in opts)
        quiet = any(a in ("-n", "--quiet", "--silent") or re.match(r"^-[a-zA-Z]*n", a) for a in opts)
        if in_place or not quiet:
            return None, [], False    # writes the file, or prints every line plus edits: not a read of the file
        scripts = _sed_scripts(args)
        kind = "targeted" if scripts and all(SED_RANGE.match(x) for x in scripts) else "search"
        return kind, _operands(verb, args), _uses_stdin(args)
    if verb in SEARCH_VERBS:
        return "search", [], False
    return None, [], False


def _classify_stages(stages):
    """(class, targeted, paths) of one segment (a pipeline). The content that reaches the output comes
    from the LAST read stage with explicit file operands or an input redirection (`head -1 f | cat g`
    shows `g` whole); stages after it slice or filter it."""
    if not stages:
        return "other", False, []
    if stages[-1].stdout_redirected:
        return "other", False, []       # output goes to a file, nothing enters the context
    infos = [_stage_info(s) for s in stages]
    flow, kinds, started = [], [], False   # provenance of the content flowing down the pipe, and the kinds since its source
    for k, (kind, ops, uses_stdin) in enumerate(infos):
        own = list(ops) or ([stages[k].stdin_file] if stages[k].stdin_file else [])
        if kind in ("whole", "targeted") and own:
            flow = (flow + own) if (uses_stdin and started) else own    # `cat g -` merges upstream; `cat g` replaces it
            kinds, started = [kind], True
        elif started:
            kinds.append(kind)
        elif k == 0 and kind in ("whole", "targeted"):
            kinds, started = [kind], True                              # a bare reader of stdin
        if stages[k].stdout_redirected and k < len(stages) - 1:
            flow, kinds, started = [], [], False                       # diverted to a file: nothing flows on
    if not started:
        return ("search" if infos[0][0] == "search" else "other"), False, []
    if all(x in ("whole", "targeted") for x in kinds):
        return "bash_read", any(x == "targeted" for x in kinds), flow
    if any(x == "search" for x in kinds[1:]):
        return "search", False, []       # `cat f | grep x`: a filter
    return "bash_read_piped", False, [] # `cat f | wc -l`, `cat f | python3 -`: consumed by a program


_PRIORITY = {"bash_read": 0, "bash_read_piped": 1, "search": 2, "other": 3}


def classify_command(cmd):
    """Classify a shell command: ('bash_read' | 'bash_read_piped' | 'search' | 'other', targeted).

    `bash_read`: file content enters the context (`cat f`, `nl -ba f | sed -n '1,200p'`, `head -50 f`);
    targeted only when every read in the command is sliced. `search`: a filter (`rg`, `grep`,
    `cat f | grep x`, `sed -n '/re/p'`). `bash_read_piped`: a read consumed by another program
    (`cat f | wc -l`). A chain (`cd x && cat a.py`) takes the strongest class of its segments; a
    here-document or a stdout redirection to a file is never a read."""
    best, targeted_all = "other", True
    for stages in _segments(cmd):
        cls, targeted, _ = _classify_stages(stages)
        if _PRIORITY[cls] < _PRIORITY[best]:
            best = cls
        if cls == "bash_read":
            targeted_all = targeted_all and targeted
    return best, (targeted_all if best == "bash_read" else False)


def _abs(p, cwd):
    if p == "~" or p.startswith("~/"):
        p = os.path.expanduser(p)          # an unquoted `~/…` (a quoted tilde is rare and stays literal here)
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(cwd or "", p))


def _env_chdir(text):
    """`env -C dir …` → dir, else None."""
    toks = _tokens(text)
    if toks and toks[0] == "env":
        for i, t in enumerate(toks[1:-1], 1):
            if t in ("-C", "--chdir"):
                return toks[i + 1]
            if not t.startswith("-"):
                break
    return None


def command_reads(cmd, cwd):
    """[(paths, targeted)] for every `bash_read` segment of a command, paths made absolute against cwd
    (`cd` moves it; a wrapper's `cd` is scoped to the wrapper; `env -C dir` applies to its segment)."""
    out, stack = [], []
    for stages in _segments(cmd):
        for _ in range(stages.enter):
            stack.append(cwd)
        if stages:
            verb, args = _verb_and_args(_tokens(stages[0].text))
            args = args[1:] if args[:1] == ["--"] else args
            if verb in ("cd", "pushd") and len(args) == 1 and args[0] != "-":
                cwd = _abs(args[0], cwd)
            else:
                cls, targeted, paths = _classify_stages(stages)
                if cls == "bash_read":
                    env_dir = _env_chdir(stages[0].text)
                    seg_cwd = _abs(env_dir, cwd) if env_dir else cwd
                    out.append(([_abs(p, seg_cwd) for p in paths], targeted))
        for _ in range(stages.leave):
            if stack:
                cwd = stack.pop()
    return out


def command_paths(cmd, cwd):
    """File operands of the visible read segment(s) of a command, made absolute against cwd."""
    return [p for paths, _ in command_reads(cmd, cwd) for p in paths]


def patch_paths(patch, cwd):
    """Files an apply_patch body updates or adds, made absolute against cwd."""
    return [_abs(p, cwd) for p in PATCH_FILE.findall(patch or "")]


def _shell_patch_bodies(cmd, cwd):
    """`apply_patch <<'PATCH' … PATCH` run through the shell tool → [(patch body, effective cwd)]."""
    out, stack = [], []
    for stages in _segments(cmd):
        for _ in range(stages.enter):
            stack.append(cwd)
        if stages:
            verb, args = _verb_and_args(_tokens(stages[0].text))
            args = args[1:] if args[:1] == ["--"] else args
            if verb in ("cd", "pushd") and len(args) == 1 and args[0] != "-":
                cwd = _abs(args[0], cwd)
            elif verb == "apply_patch" and stages[0].heredoc is not None:
                out.append((stages[0].heredoc, cwd))
        for _ in range(stages.leave):
            if stack:
                cwd = stack.pop()
    return out


def _shell_patch_body(cmd):
    bodies = _shell_patch_bodies(cmd, "")
    return bodies[0][0] if bodies else None


# ----------------------------------------------------------------------------- Codex JavaScript batches

def _js_unescape(m):
    dq, sq, bt = m.groups()
    if dq is not None:
        try:
            return json.loads('"' + dq + '"')
        except ValueError:
            return dq
    if sq is not None:
        return re.sub(r"\\(.)", lambda e: {"n": "\n", "t": "\t", "r": "\r"}.get(e.group(1), e.group(1)), sq)
    return re.sub(r"\\(.)", lambda e: {"n": "\n", "t": "\t", "r": "\r"}.get(e.group(1), e.group(1)), bt or "")


def _js_workdir(script, start, end):
    """The `workdir:` literal inside the same `{...}` object as a `cmd:` literal, if any."""
    lo = script.rfind("{", 0, start)
    hi = script.find("}", end)
    region = script[lo if lo >= 0 else start:hi if hi >= 0 else end]
    m = JS_WORKDIR.search(region)
    if m:
        lit = JS_STR.match(region, m.end())
        if lit:
            return _js_unescape(lit)
    return None


def js_exec(script, cwd=None):
    """A Codex `exec` JavaScript snippet → (shell commands as one newline-chain or "", patch bodies), or None
    when the input is not such a snippet (no `tools.<method>(` call). Commands are the `cmd:` string
    literals, each prefixed with `cd <its workdir or cwd> &&` so paths resolve per call; when the snippet
    maps an array of strings over `exec_command` instead, every string literal is taken with the
    snippet's single `workdir:` literal if it has one (a non-command string only classifies as `other`
    and cannot turn the batch into a read)."""
    if not JS_TOOLS.search(script or ""):
        return None
    calls = {}   # literal start position -> (workdir, command): source order is the best proxy for call order
    key_values = set()
    for m in JS_WORKDIR.finditer(script):
        lit = JS_STR.match(script, m.end())
        if lit:
            key_values.add(lit.start())
    for m in JS_CMD.finditer(script):
        lit = JS_STR.match(script, m.end())
        if lit:
            wd = _js_workdir(script, m.start(), lit.end()) or cwd
            calls[lit.start()] = (wd, _js_unescape(lit))
    literals = [(m.start(), _js_unescape(m)) for m in JS_STR.finditer(script)]
    mapped = re.search(r"\{\s*cmd\s*[,}]|(?<![\w$])cmd\s*:\s*[A-Za-z_$]", script)   # `{cmd}` / `cmd: c`: commands come from an array
    if JS_EXEC_CALL.search(script) and (not calls or mapped):
        wd = cwd
        m = JS_WORKDIR.search(script)
        if m:
            lit = JS_STR.match(script, m.end())
            if lit:
                wd = _js_unescape(lit)
        for pos, x in literals:
            if pos not in calls and pos not in key_values and x.strip() and "*** Begin Patch" not in x and len(calls) < 200:
                calls[pos] = (wd, x)
    patches = [x for _, x in literals if "*** Begin Patch" in x]
    return [calls[k] for k in sorted(calls)], patches


def js_exec_commands(script, cwd=None):
    """The shell commands of a Codex `exec` JavaScript snippet as one newline-chain (`cd <workdir> && cmd`
    per call), or None (see `js_exec`)."""
    r = js_exec(script, cwd)
    if r is None:
        return None
    return "\n".join(("cd %s && %s" % (shlex.quote(wd), c)) if wd else c for wd, c in r[0])


def _js_call_chain(calls):
    return "\n".join(("cd %s && %s" % (shlex.quote(wd), c)) if wd else c for wd, c in calls)


# ----------------------------------------------------------------------------- content helpers

def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict) and isinstance(b.get("text"), str))
    return ""


def _nbytes(text):
    return len(text.encode("utf-8", "replace"))


def _line_count(text):
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def _codex_result(text):
    """(failed, body) of a Codex shell-tool output: the header lines (`Chunk ID`, `Wall time`, `Exit code:` /
    `Process exited with code`, `Output:`) precede the body; a non-zero code is a failure."""
    head, sep, body = text.partition("\nOutput:\n")
    if not sep:
        head, body = text[:400], text
    m = CODEX_FAILED.search(head)
    return (bool(m) and m.group(1) != "0") or head.startswith("Script failed"), body


def _codex_js_children(body):
    """The per-call results a JavaScript `exec` batch prints: a stream of `{exit_code, output, …}` objects
    (concatenated, or in a list) → [(failed, output text, bytes of the object's text)]; [] when the body
    is not such a stream."""
    out, dec, i, n = [], json.JSONDecoder(), 0, len(body)
    while i < n:
        while i < n and body[i] in " \t\r\n,[]":
            i += 1
        if i >= n:
            break
        try:
            obj, j = dec.raw_decode(body, i)
        except ValueError:
            return []
        if isinstance(obj, dict) and obj.get("status") in ("fulfilled", "rejected"):   # Promise.allSettled envelope
            obj = obj.get("value") if obj.get("status") == "fulfilled" else {"exit_code": 1, "output": ""}
        if not isinstance(obj, dict) or ("exit_code" not in obj and "session_id" not in obj):
            return []
        text = obj.get("output") if isinstance(obj.get("output"), str) else ""
        sid = obj.get("session_id")
        out.append((isinstance(obj.get("exit_code"), int) and obj["exit_code"] != 0, text, _nbytes(body[i:j]), str(sid) if sid is not None and obj.get("exit_code") is None else None))
        i = j
    return out


def _edit_path(inp):
    p = inp.get("file_path") or inp.get("notebook_path")
    return os.path.normpath(p) if isinstance(p, str) else None


class _Stream:
    """Request / compaction bookkeeping for one transcript file (one model-context stream)."""

    def __init__(self, project_key, session, subagent):
        self.project_key = project_key
        self.session = session
        self.subagent = subagent
        self.entrypoint = None
        self.request = 0              # requests seen so far in this file
        self.epoch = 0
        self.epoch_last = {}          # epoch -> last request number in it
        self.reads = []               # dicts: cls, bytes, lines, targeted, paths, issued, enters, epoch, reread
        self.bytes_by_class = collections.Counter()
        self.piped_reads = 0          # read verbs whose output was piped or redirected (filters, not reads)
        self.whole_read_paths = set()
        self.edits = []               # (request, path)
        self.cells = {}               # Codex: cell / session id of a yielded script or process -> (name, cmd, workdir)
        self.uncached = 0
        self.cached = 0

    def on_request(self, uncached, cached):
        self.request += 1
        self.uncached += uncached
        self.cached += cached
        self.epoch_last[self.epoch] = self.request

    def on_compaction(self):
        self.epoch += 1               # an empty epoch is harmless: nothing in it is re-sent

    def on_read(self, cls, nbytes, lines, targeted, paths, issued, whole_paths=None):
        """`paths`: every file the read showed; `whole_paths`: those shown whole (defaults to all of `paths`
        when the read is not targeted, none when it is)."""
        paths = [p for p in (paths or []) if isinstance(p, str)]
        if whole_paths is None:
            whole_paths = [] if targeted else list(paths)
        whole_paths = [p for p in whole_paths if isinstance(p, str)]
        reread = any(p in self.whole_read_paths for p in whole_paths)
        self.whole_read_paths.update(whole_paths)
        self.reads.append({"cls": cls, "bytes": nbytes, "lines": lines, "targeted": targeted, "paths": paths,
                           "issued": issued, "enters": issued + 1, "epoch": self.epoch, "reread": reread})
        self.bytes_by_class[cls] += nbytes

    def on_shell_read(self, nbytes, lines, reads, issued):
        """A shell command's read segments as one read: targeted only when every segment is."""
        paths = [p for ps, _ in reads for p in ps]
        whole = [p for ps, t in reads for p in ps if not t]
        self.on_read("bash_read", nbytes, lines, all(t for _, t in reads), paths, issued, whole)

    def on_shell(self, cls, nbytes):
        self.bytes_by_class[cls] += nbytes
        if cls == "bash_read_piped":
            self.piped_reads += 1

    def on_edit(self, path, issued):
        if path:
            self.edits.append((issued, path))

    def finish(self):
        for r in self.reads:
            last = self.epoch_last.get(r["epoch"], 0)
            r["resend"] = max(0, last - r["enters"])
            r["edited_after"] = any(req > r["issued"] and p in r["paths"] for req, p in self.edits)


# ----------------------------------------------------------------------------- Claude Code

def _claude_streams(root, exclude_projects):
    for path, project, sid, is_sub in CL.iter_transcripts(root):
        if any(project.startswith(p) for p in exclude_projects):
            continue
        st = _Stream(project, sid, is_sub)
        pending = {}   # tool_use_id -> (name, input, issued_request, cwd)
        last_request_id, usage_seen = object(), False
        for d in C.iter_jsonl(path):
            t = d.get("type")
            if t == "assistant":
                msg = d.get("message") or {}
                # one API response is written as several assistant records sharing `requestId`
                # (one per content block), each repeating the same usage: count it once
                rid = d.get("requestId") or msg.get("id") or d.get("uuid") or object()
                usage = msg.get("usage") if isinstance(msg.get("usage"), dict) else None
                if rid != last_request_id:
                    st.on_request(0, 0)
                    last_request_id, usage_seen = rid, False
                if usage and not usage_seen:
                    st.uncached += (usage.get("input_tokens") or 0) + (usage.get("cache_creation_input_tokens") or 0)
                    st.cached += usage.get("cache_read_input_tokens") or 0
                    usage_seen = True
                blocks = msg.get("content") if isinstance(msg.get("content"), list) else []
                for b in blocks:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                        pending[b.get("id")] = (b.get("name"), inp, st.request, d.get("cwd"))
            elif t == "user":
                if st.entrypoint is None and isinstance(d.get("entrypoint"), str):
                    st.entrypoint = d["entrypoint"]
                kind, _ = CL.classify_user_record(d, is_sub)
                if kind == "compact_summary":
                    st.on_compaction()
                    continue
                if kind != "tool_result":
                    continue
                results = [b for b in d["message"]["content"] if isinstance(b, dict) and b.get("type") == "tool_result"]
                tur = d.get("toolUseResult") if len(results) == 1 else None
                for b in results:
                    name, inp, issued, call_cwd = pending.pop(b.get("tool_use_id"), (None, {}, st.request, None))
                    text = _text_of(b.get("content"))
                    nbytes = _nbytes(text)
                    if b.get("is_error"):
                        st.bytes_by_class["error"] += nbytes
                    elif name in READ_TOOLS:
                        targeted = inp.get("offset") is not None or inp.get("limit") is not None
                        lines = None
                        if isinstance(tur, dict) and isinstance(tur.get("file"), dict) and isinstance(tur["file"].get("numLines"), int):
                            lines = tur["file"]["numLines"]
                        if lines is None:
                            lines = _line_count(text)
                        fp = inp.get("file_path")
                        st.on_read("read_file", nbytes, lines, targeted, [os.path.normpath(fp)] if isinstance(fp, str) else [], issued)
                    elif name == "Bash":
                        cmd = inp.get("command") or ""
                        cls, _ = classify_command(cmd)
                        if cls == "bash_read":
                            stdout = tur.get("stdout") if isinstance(tur, dict) and isinstance(tur.get("stdout"), str) else text
                            st.on_shell_read(nbytes, _line_count(stdout), command_reads(cmd, d.get("cwd") or call_cwd), issued)
                        else:
                            st.on_shell(cls, nbytes)
                    elif name in EDIT_TOOLS:
                        st.on_edit(_edit_path(inp), issued)   # a successful edit, at the request that issued it
                        st.bytes_by_class["edit"] += nbytes
                    elif name in SEARCH_TOOLS:
                        st.bytes_by_class["search"] += nbytes
                    else:
                        st.bytes_by_class["other"] += nbytes
            elif t == "system" and d.get("subtype") == "compact_boundary":
                st.on_compaction()
        st.finish()
        yield st


# ----------------------------------------------------------------------------- Codex CLI

def _codex_resume_id(p):
    """The `cell_id` / `session_id` a `wait` / `write_stdin` call resumes, as a string, else None."""
    raw = p.get("arguments") if p.get("type") == "function_call" else p.get("input")
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        return None
    if isinstance(parsed, dict):
        v = parsed.get("cell_id", parsed.get("session_id"))
        return str(v) if v is not None else None
    return None


def _codex_args(p):
    """(command string, workdir) of a Codex shell / patch call. argv lists are re-quoted with shlex.join."""
    raw = p.get("arguments") if p.get("type") == "function_call" else p.get("input")
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except ValueError:
            return raw, None
        if isinstance(parsed, dict):
            cmd = parsed.get("cmd") or parsed.get("command") or parsed.get("args")
            if isinstance(cmd, list):
                cmd = shlex.join(str(x) for x in cmd)
            if not isinstance(cmd, str):
                cmd = parsed.get("input") or parsed.get("patch") or raw
            return (cmd if isinstance(cmd, str) else raw), parsed.get("workdir")
    return raw if isinstance(raw, str) else "", None


def _codex_streams(root, exclude_projects):
    for path in CX.iter_rollouts(root):
        cwd = None
        st = None
        pending = {}      # call_id -> (name, cmd, workdir)
        since_event = []  # outputs attributed to the next token_count
        for d in C.iter_jsonl(path):
            t = d.get("type")
            p = d.get("payload") if isinstance(d.get("payload"), dict) else {}
            if t == "session_meta":
                cwd = p.get("cwd")
                slug = C.slugify_path(cwd)
                if any(slug.startswith(x) for x in exclude_projects):
                    st = None
                    break
                st = _Stream(slug, p.get("id"), CX._source_label(p.get("source")) != "cli")
                st.entrypoint = "cli" if not st.subagent else "subagent"
                continue
            if st is None:
                continue
            if t == "turn_context" and isinstance(p.get("cwd"), str):
                cwd = p["cwd"]        # the turn's working directory (the project identity stays the session's)
            elif t == "compacted" or (t == "event_msg" and p.get("type") == "context_compacted"):
                for item in since_event:
                    _codex_flush(st, item, st.request + 1)
                since_event = []
                st.on_compaction()
            elif t == "event_msg" and p.get("type") == "token_count":
                info = p.get("info") if isinstance(p.get("info"), dict) else {}
                last = info.get("last_token_usage") if isinstance(info.get("last_token_usage"), dict) else {}
                inp = last.get("input_tokens") or 0
                cached = last.get("cached_input_tokens") or 0
                st.on_request(max(0, inp - cached), cached)
                for item in since_event:
                    _codex_flush(st, item, st.request)
                since_event = []
            elif t == "response_item":
                pt = p.get("type")
                if pt in ("function_call", "custom_tool_call"):
                    if p.get("name") in CODEX_RESUME_TOOLS:
                        rid = _codex_resume_id(p)
                        pending[p.get("call_id")] = st.cells.get(rid, (p.get("name"), "", cwd))   # the resumed call's own command
                    else:
                        cmd, workdir = _codex_args(p)
                        pending[p.get("call_id")] = (p.get("name"), cmd, workdir or cwd)
                elif pt in ("function_call_output", "custom_tool_call_output"):
                    name, cmd, workdir = pending.pop(p.get("call_id"), (None, "", cwd))
                    text = _text_of(p.get("output"))
                    m = CODEX_RUNNING.search(text[:400])
                    if m and name in CODEX_SHELL_TOOLS:
                        st.cells[m.group(1)] = (name, cmd, workdir)   # its output arrives through wait / write_stdin
                    since_event.append((name, cmd, workdir, text))
        if st is not None:
            for item in since_event:
                _codex_flush(st, item, st.request + 1)
            st.finish()
            yield st


def _codex_flush(st, item, issued):
    name, cmd, workdir, text = item
    nbytes = _nbytes(text)
    failed, body = _codex_result(text)
    if name in CODEX_SHELL_TOOLS and CODEX_RUNNING.search(text[:400]) and not body.strip():
        st.bytes_by_class["other"] += nbytes      # a still-running placeholder: the content comes later through wait / write_stdin
        return
    if name in CODEX_PATCH_TOOLS:
        failed = failed or text.startswith("apply_patch verification failed")
        if not failed:
            for pth in patch_paths(cmd, workdir):
                st.on_edit(pth, issued)
        st.bytes_by_class["error" if failed else "edit"] += nbytes
    elif name in CODEX_SHELL_TOOLS:
        if failed:
            st.bytes_by_class["error"] += nbytes
            return
        js = js_exec(cmd, workdir) if name == "exec" else None   # only the JavaScript tool carries snippets
        if js is not None:
            resume = JS_RESUME.search(cmd)
            if resume and resume.group(1) in st.cells and not js[0]:
                # `tools.write_stdin({session_id})`: the rest of a child process yielded by an earlier snippet
                rname, rcmd, rwd = st.cells[resume.group(1)]
                children = _codex_js_children(body)
                if children:
                    rest = nbytes - sum(b for _, _, b, _ in children)
                    if rest > 0:
                        st.bytes_by_class["other"] += rest
                    for child_failed, child_text, child_bytes, _ in children:
                        if child_failed:
                            st.bytes_by_class["error"] += child_bytes
                            continue
                        ccls, _ = classify_command(rcmd)
                        if ccls == "bash_read":
                            st.on_shell_read(child_bytes, _line_count(child_text), command_reads(rcmd, rwd), issued)
                        else:
                            st.on_shell(ccls, child_bytes)
                    return
            calls, patches = js
            patch_failed = "apply_patch verification failed" in body
            if patches and not patch_failed:
                for pbody in patches:
                    for pth in patch_paths(pbody, workdir):
                        st.on_edit(pth, issued)
            if not calls:
                st.bytes_by_class[("error" if patch_failed else "edit") if patches else "other"] += nbytes
                return
            children = _codex_js_children(body)
            ordered = not re.search(r"\.map\(\s*async\b[^\n]*?=>\s*(?:\{[^}]*?)?text\s*\(", cmd)   # `.map(async cmd => text(await …))` prints in completion order
            if children and ordered and len(children) == len(calls):
                # one result object per call, in call order: classify each child on its own
                rest = nbytes - sum(b for _, _, b, _ in children)
                if rest > 0:
                    st.bytes_by_class["other"] += rest
                for (child_failed, child_text, child_bytes, child_sid), (wd, child_cmd) in zip(children, calls):
                    if child_failed:
                        st.bytes_by_class["error"] += child_bytes
                        continue
                    if child_sid is not None and not child_text.strip():
                        st.cells[child_sid] = (name, child_cmd, wd)     # a yielded child process: its output comes via write_stdin
                        st.bytes_by_class["other"] += child_bytes
                        continue
                    ccls, _ = classify_command(child_cmd)
                    if ccls == "bash_read":
                        st.on_shell_read(child_bytes, _line_count(child_text), command_reads(child_cmd, wd), issued)
                    else:
                        st.on_shell(ccls, child_bytes)
                return
            cmd = _js_call_chain(calls)
            if children:
                ok = [t for f, t, _, _ in children if not f]
                if not ok:
                    st.bytes_by_class["error"] += nbytes    # every child failed: no read, no provenance
                    return
                body = "".join(ok)                          # counts differ: the batch as one read, lines from the successful outputs
                if len(ok) < len(children):
                    cls, _ = classify_command(cmd)          # some child failed and cannot be paired: no provenance
                    if cls == "bash_read":
                        st.on_read("bash_read", nbytes, _line_count(body), classify_command(cmd)[1], [], issued)
                    else:
                        st.on_shell(cls, nbytes)
                    return
        bodies = _shell_patch_bodies(cmd, workdir)
        for pbody, pcwd in bodies:
            for pth in patch_paths(pbody, pcwd):
                st.on_edit(pth, issued)
        cls, _ = classify_command(cmd)
        if cls == "bash_read":
            st.on_shell_read(nbytes, _line_count(body), command_reads(cmd, workdir), issued)
        elif bodies and cls == "other":
            st.bytes_by_class["edit"] += nbytes
        else:
            st.on_shell(cls, nbytes)
    else:
        st.bytes_by_class["other"] += nbytes


# ----------------------------------------------------------------------------- aggregation

def _pseudonym(key, kind, value):
    return kind + "-" + hmac.new(key, (kind + ":" + str(value)).encode("utf-8", "replace"), hashlib.sha256).hexdigest()[:8]


def _empty(thresholds):
    return {
        "sessions": 0, "streams": 0, "reads": 0, "targeted_reads": 0, "piped_bash_reads": 0,
        "reread_reads": 0, "reread_bytes": 0, "read_bytes": 0, "subagent_read_bytes": 0,
        "uncached_input_tokens": 0, "cached_input_tokens": 0, "read_resend_tokens_est": 0,
        "tool_result_bytes_by_class": collections.Counter(),
        "over_threshold": {str(t): {"reads": 0, "bytes": 0, "edit_after_read": 0} for t in thresholds},
    }


def _add(acc, st, thresholds):
    acc["streams"] += 1
    if not st.subagent:
        acc["sessions"] += 1
    acc["uncached_input_tokens"] += st.uncached
    acc["cached_input_tokens"] += st.cached
    acc["tool_result_bytes_by_class"].update(st.bytes_by_class)
    acc["piped_bash_reads"] += st.piped_reads
    for r in st.reads:
        acc["reads"] += 1
        acc["read_bytes"] += r["bytes"]
        if st.subagent:
            acc["subagent_read_bytes"] += r["bytes"]
        if r["targeted"]:
            acc["targeted_reads"] += 1
        if r["reread"]:
            acc["reread_reads"] += 1
            acc["reread_bytes"] += r["bytes"]
        acc["read_resend_tokens_est"] += (r["bytes"] * r["resend"]) // CHARS_PER_TOKEN
        for t in thresholds:
            if not r["targeted"] and (r["lines"] or 0) > t:
                o = acc["over_threshold"][str(t)]
                o["reads"] += 1
                o["bytes"] += r["bytes"]
                if r["edited_after"]:
                    o["edit_after_read"] += 1


def _finish(acc):
    acc["read_tokens_est"] = acc["read_bytes"] // CHARS_PER_TOKEN
    acc["read_to_uncached_ratio"] = (acc["read_tokens_est"] / acc["uncached_input_tokens"]) if acc["uncached_input_tokens"] else None
    acc["read_resend_to_cached_ratio"] = (acc["read_resend_tokens_est"] / acc["cached_input_tokens"]) if acc["cached_input_tokens"] else None
    acc["tool_result_bytes_by_class"] = dict(acc["tool_result_bytes_by_class"])
    for o in acc["over_threshold"].values():
        o["share_of_read_bytes"] = (o["bytes"] / acc["read_bytes"]) if acc["read_bytes"] else None
        o["edit_after_read_rate"] = (o["edit_after_read"] / o["reads"]) if o["reads"] else None
    return acc


def profile(roots, source="claude", thresholds=DEFAULT_THRESHOLDS, exclude_projects=(), rows=False):
    thresholds = tuple(sorted(set(int(t) for t in thresholds)))
    if source == "claude":
        streams = _claude_streams(roots["claude_root"], exclude_projects)
    elif source == "codex":
        streams = _codex_streams(roots["codex_root"], exclude_projects)
    else:
        raise SystemExit("reads: source must be claude or codex")
    key = load_key()
    total = _empty(thresholds)
    by_kind = {"interactive": _empty(thresholds), "background": _empty(thresholds)}
    by_project = {}
    read_lines, share_rows, session_rows = [], [], []
    for st in streams:
        pid = _pseudonym(key, "proj", st.project_key)
        _add(total, st, thresholds)
        _add(by_kind["background" if st.subagent else "interactive"], st, thresholds)
        _add(by_project.setdefault(pid, _empty(thresholds)), st, thresholds)
        for r in st.reads:
            read_lines.append(r["lines"] or 0)
        if not st.subagent and st.uncached:
            share_rows.append((sum(r["bytes"] for r in st.reads) // CHARS_PER_TOKEN) / st.uncached)
        if rows:
            sid = st.session if isinstance(st.session, str) and OPAQUE_ID.match(st.session) else _pseudonym(key, "sess", st.session)
            session_rows.append({
                "session": sid, "project_id": pid, "subagent": st.subagent,
                "entrypoint": st.entrypoint if st.entrypoint in ENTRYPOINTS else ("other" if st.entrypoint else None),
                "requests": st.request, "compactions": st.epoch,
                "reads": len(st.reads), "read_bytes": sum(r["bytes"] for r in st.reads),
                "targeted_reads": sum(1 for r in st.reads if r["targeted"]),
                "reread_reads": sum(1 for r in st.reads if r["reread"]),
                "uncached_input_tokens": st.uncached, "cached_input_tokens": st.cached,
                "over_threshold": {str(t): sum(1 for r in st.reads if not r["targeted"] and (r["lines"] or 0) > t) for t in thresholds},
            })
    return {
        "source": source,
        "thresholds": list(thresholds),
        "token_estimate": {"chars_per_token": CHARS_PER_TOKEN, "note": "read_tokens_est and read_resend_tokens_est are byte estimates; the ratios compare them with the harness's own counters and are not savings"},
        "sessions": total["sessions"],
        "totals": _finish(total),
        # interactive = top-level Claude Code sessions and Codex `cli` rollouts; background = Claude subagent
        # transcripts and Codex rollouts whose source is not `cli` (`codex exec` runs, spawned agents)
        "by_stream_kind": {k: _finish(v) for k, v in by_kind.items()},
        "distributions": {
            "read_lines": C.percentiles(read_lines),
            "session_read_to_uncached_ratio": C.percentiles(share_rows),
        },
        "by_project": {pid: _finish(acc) for pid, acc in sorted(by_project.items())},
        "sessions_rows": session_rows if rows else None,
    }
