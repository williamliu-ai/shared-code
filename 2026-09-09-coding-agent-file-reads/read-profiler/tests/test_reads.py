"""Tests for the `reads` profile: how much of a session's input is large file reads.

Every string here is invented; nothing is copied from a real log.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
sys.path.insert(0, TOOL)
from logmine_lib import reads as R  # noqa: E402
from tests import fixtures as F  # noqa: E402

SID = "synthetic-session"
BIG = "/synthetic/project/src/big.py"
TS = "synthetic-time-%02d"


def read_use(tid, path, offset=None, limit=None):
    inp = {"file_path": path}
    if offset is not None:
        inp["offset"] = offset
    if limit is not None:
        inp["limit"] = limit
    return {"type": "tool_use", "id": tid, "name": "Read", "input": inp}


def edit_use(tid, path):
    return {"type": "tool_use", "id": tid, "name": "Edit", "input": {"file_path": path, "old_string": "a", "new_string": "b"}}


def read_result(sid, ts, uuid, tid, path, num_lines, total_lines, nbytes, start=1):
    content = ("x" * (nbytes // num_lines - 1) + "\n") * num_lines if num_lines else ""
    content = content[:nbytes].ljust(nbytes, "y")
    d = F.claude_tool_result(sid, ts, uuid, tid)
    d["message"]["content"][0]["content"] = content
    d["toolUseResult"] = {"type": "text", "file": {"filePath": path, "content": content, "numLines": num_lines, "startLine": start, "totalLines": total_lines}}
    return d


def bash_result(sid, ts, uuid, tid, stdout):
    d = F.claude_tool_result(sid, ts, uuid, tid)
    d["message"]["content"][0]["content"] = stdout
    d["toolUseResult"] = {"stdout": stdout, "stderr": "", "interrupted": False, "isImage": False}
    return d


def build_claude(root):
    proj = os.path.join(root, "claude-projects", "-srv-demo-alpha")
    stdout_big = ("line\n" * 100).ljust(3000, "z")  # 101 lines (the padding is an unterminated last line), 3000 bytes
    F._w(os.path.join(proj, SID + ".jsonl"), [
        F.claude_user(SID, "explain the big module", TS % 0, "u1"),
        F.claude_assistant(SID, TS % 1, "a1", [read_use("t1", BIG)]),                               # whole-file read, 400 lines
        read_result(SID, TS % 2, "u2", "t1", BIG, 400, 400, 8000),
        F.claude_assistant(SID, TS % 3, "a2", [read_use("t2", BIG, offset=10, limit=50)]),          # targeted read
        read_result(SID, TS % 4, "u3", "t2", BIG, 50, 400, 1000, start=10),
        F.claude_assistant(SID, TS % 5, "a3", [F.bash_use("t3", "cat /synthetic/project/notes.txt")]),  # bash whole read, 100 lines
        bash_result(SID, TS % 6, "u4", "t3", stdout_big),
        F.claude_assistant(SID, TS % 7, "a4", [F.bash_use("t4", "cat /synthetic/project/notes.txt | wc -l")]),  # piped into a program: not a read
        bash_result(SID, TS % 8, "u5", "t4", "line\n"),
        F.claude_assistant(SID, TS % 9, "a5", [edit_use("t5", BIG)]),                               # edit after the read of BIG
        F.claude_tool_result(SID, TS % 10, "u6", "t5"),
        {"type": "system", "subtype": "compact_boundary", "sessionId": SID, "uuid": "s1", "timestamp": TS % 11},
        F.claude_assistant(SID, TS % 12, "a6", [read_use("t6", BIG)]),                              # re-read after compaction
        read_result(SID, TS % 13, "u7", "t6", BIG, 400, 400, 8000),
        F.claude_assistant(SID, TS % 14, "a7", [{"type": "text", "text": "done"}]),
    ])
    F._w(os.path.join(proj, SID, "subagents", "agent-synthetic.jsonl"), [
        F.claude_user(SID, "You are a helper. Read the huge file.", TS % 15, "su1"),
        F.claude_assistant(SID, TS % 16, "sa1", [read_use("st1", "/synthetic/project/src/huge.py")]),
        read_result(SID, TS % 17, "su2", "st1", "/synthetic/project/src/huge.py", 1000, 1000, 20000),
        F.claude_assistant(SID, TS % 18, "sa2", [{"type": "text", "text": "summary"}]),
    ])
    return {"claude_root": os.path.join(root, "claude-projects")}


def codex_call(cid, cmd, ts):
    return {"timestamp": ts, "type": "response_item", "payload": {"type": "function_call", "name": "exec_command", "call_id": cid, "arguments": json.dumps({"cmd": cmd, "workdir": "/synthetic/project"})}}


def codex_out(cid, text, ts):
    return {"timestamp": ts, "type": "response_item", "payload": {"type": "function_call_output", "call_id": cid, "output": text}}


def codex_tokens(ts, inp, cached, out):
    return {"timestamp": ts, "type": "event_msg", "payload": {"type": "token_count", "info": {"last_token_usage": {"input_tokens": inp, "cached_input_tokens": cached, "output_tokens": out}, "total_token_usage": {"input_tokens": inp, "cached_input_tokens": cached, "output_tokens": out}}}}


def build_codex(root):
    d = os.path.join(root, "codex-sessions", "2026", "02", "01")
    big = ("line\n" * 400).ljust(2000, "z")  # 400 lines, 2000 bytes
    F._w(os.path.join(d, "synthetic-rollout.jsonl"), [
        {"timestamp": TS % 0, "type": "session_meta", "payload": {"id": "synthetic-rollout", "cwd": "/synthetic/project", "source": "cli", "originator": "codex_cli_rs", "cli_version": "9.9.9"}},
        {"timestamp": TS % 0, "type": "turn_context", "payload": {"model": "demo-model-2"}},
        {"timestamp": TS % 1, "type": "event_msg", "payload": {"type": "user_message", "message": "look at big.py"}},
        codex_call("c1", "cat src/big.py", TS % 2),
        codex_out("c1", big, TS % 3),
        codex_tokens(TS % 3, 1000, 0, 50),
        codex_call("c2", "sed -n '1,40p' src/big.py", TS % 4),
        codex_out("c2", ("line\n" * 40), TS % 5),
        codex_tokens(TS % 5, 1500, 1000, 50),
        {"timestamp": TS % 6, "type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "c3", "input": "cat src/a.txt | wc -l"}},
        {"timestamp": TS % 7, "type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "c3", "output": [{"type": "input_text", "text": "5\n"}]}},
        codex_tokens(TS % 7, 1600, 1500, 50),
        codex_call("c6", "nl -ba src/big.py | sed -n '1,120p'", TS % 7),        # Codex's numbered slice: a targeted read
        codex_out("c6", ("     1\tline\n" * 120), TS % 8),
        codex_tokens(TS % 8, 1650, 1600, 50),
        {"timestamp": TS % 8, "type": "response_item", "payload": {"type": "custom_tool_call", "name": "apply_patch", "call_id": "c4", "input": "*** Begin Patch\n*** Update File: src/big.py\n@@\n-a\n+b\n*** End Patch"}},
        {"timestamp": TS % 9, "type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "c4", "output": [{"type": "input_text", "text": "Done"}]}},
        codex_tokens(TS % 9, 1700, 1600, 50),
        {"timestamp": TS % 10, "type": "compacted", "payload": {}},
        codex_call("c5", "cat src/big.py", TS % 11),
        codex_out("c5", big, TS % 12),
        codex_tokens(TS % 12, 900, 0, 50),
    ])
    return {"codex_root": os.path.join(root, "codex-sessions")}


class TestReadClassifier(unittest.TestCase):
    def test_bash_read_commands(self):
        self.assertEqual(R.classify_command("cat a.py"), ("bash_read", False))
        self.assertEqual(R.classify_command("  bat --plain a.py"), ("bash_read", False))
        self.assertEqual(R.classify_command("head -n 40 a.py"), ("bash_read", True))
        self.assertEqual(R.classify_command("tail -20 a.py"), ("bash_read", True))
        self.assertEqual(R.classify_command("sed -n '10,40p' a.py"), ("bash_read", True))
        self.assertEqual(R.classify_command("sed -n 10,40p a.py"), ("bash_read", True))
        self.assertEqual(R.classify_command("cat a.py | grep x"), ("search", False))
        self.assertEqual(R.classify_command("cat a.py | wc -l"), ("bash_read_piped", False))
        self.assertEqual(R.classify_command("cat a.py > b.py"), ("other", False))
        self.assertEqual(R.classify_command("rg foo src/"), ("search", False))
        self.assertEqual(R.classify_command("grep -rn foo ."), ("search", False))
        self.assertEqual(R.classify_command("sed -n '/foo/p' a.py"), ("search", False))
        self.assertEqual(R.classify_command("ls -la"), ("other", False))
        self.assertEqual(R.classify_command("pytest -q"), ("other", False))
        self.assertEqual(R.classify_command("cd x && cat a.py"), ("bash_read", False))
        # Codex idioms: numbered whole read, numbered read sliced by a later stage, and a shell wrapper
        self.assertEqual(R.classify_command("nl -ba a.py"), ("bash_read", False))
        self.assertEqual(R.classify_command("nl -ba a.py | sed -n '1,200p'"), ("bash_read", True))
        self.assertEqual(R.classify_command("cat a.py | head -50"), ("bash_read", True))
        self.assertEqual(R.classify_command("bash -lc \"cat a.py\""), ("bash_read", False))
        self.assertEqual(R.classify_command("bash -lc \"nl -ba a.py | sed -n '1,120p'\""), ("bash_read", True))
        self.assertEqual(R.classify_command("cmd 2>&1 | tail -20"), ("other", False))
        # Coverage: quoting, redirects, heredocs, mixed chains, slicing options
        self.assertEqual(R.classify_command("cat 'a|b.py'"), ("bash_read", False))
        self.assertEqual(R.classify_command("sed -n '1,200p;' f"), ("bash_read", True))
        self.assertEqual(R.classify_command("cat f 1>out"), ("other", False))
        self.assertEqual(R.classify_command("cat f >> out"), ("other", False))
        self.assertEqual(R.classify_command("cat f 2>&1"), ("bash_read", False))
        self.assertEqual(R.classify_command("cat f 2>err"), ("bash_read", False))
        self.assertEqual(R.classify_command("cat <<'EOF'\nhello\nEOF"), ("other", False))
        self.assertEqual(R.classify_command("head -20 f; cat g"), ("bash_read", False))   # a whole read is present
        self.assertEqual(R.classify_command("cat g; head -20 f"), ("bash_read", False))
        self.assertEqual(R.classify_command("head -20 f; head -5 g"), ("bash_read", True))
        self.assertEqual(R.classify_command("cat f | cat"), ("bash_read", False))         # no slicing stage
        self.assertEqual(R.classify_command("tail -f log.txt"), ("other", False))
        self.assertEqual(R.classify_command("bat --line-range 20:+5 f"), ("bash_read", True))
        self.assertEqual(R.classify_command("bat f"), ("bash_read", False))
        self.assertEqual(R.classify_command("echo 'a && b' | cat"), ("other", False))
        # Coverage: wrappers keep outer operators, heredocs end at their delimiter line, option clusters
        self.assertEqual(R.classify_command("bash -lc 'cat f' | wc -l"), ("bash_read_piped", False))
        self.assertEqual(R.classify_command("bash -lc 'head -5 f'; cat g"), ("bash_read", False))
        self.assertEqual(R.classify_command("cat <<'EOF'\nhello\nEOF\ncat f"), ("bash_read", False))
        self.assertEqual(R.classify_command("python3 - <<'PY'\nprint(1)\nPY\nnl -ba f | sed -n '1,9p'"), ("bash_read", True))
        self.assertEqual(R.classify_command("tail -fn 20 log.txt"), ("other", False))
        self.assertEqual(R.classify_command("tail -n20 f"), ("bash_read", True))
        self.assertEqual(R.classify_command("sed -n --expression='1,20p' f"), ("bash_read", True))
        self.assertEqual(R.classify_command("sed -ne '1,20p' f"), ("bash_read", True))
        self.assertEqual(R.classify_command("sed -n -e '/x/p' f"), ("search", False))
        # Coverage: wrapper output scope, multi-expression sed, stdin sources, later-stage file operands
        self.assertEqual(R.classify_command("bash -lc 'cat f' >out"), ("other", False))
        self.assertEqual(R.classify_command("bash -lc 'cat f; cat g' | wc -l"), ("bash_read_piped", False))
        self.assertEqual(R.classify_command("sed -n -e '1,2p' -e '/x/p' f"), ("search", False))
        self.assertEqual(R.classify_command("sed -n -e '1,2p' -e '5,6p' f"), ("bash_read", True))
        self.assertEqual(R.classify_command("cat < f"), ("bash_read", False))
        self.assertEqual(R.classify_command("head -1 f | cat g"), ("bash_read", False))     # `cat g` ignores stdin: g whole
        self.assertEqual(R.classify_command("cat f | head -5 g"), ("bash_read", True))
        # Coverage: upstream redirects, comments, sed -i, heredoc declaration lines, stdin operands
        self.assertEqual(R.classify_command("cat f >out | head -20"), ("other", False))
        self.assertEqual(R.classify_command("bash -lc 'cat f' >out | head -20"), ("other", False))
        self.assertEqual(R.classify_command("# inspect later; cat /w/f"), ("other", False))
        self.assertEqual(R.classify_command("cat /w/f # /w/g"), ("bash_read", False))
        self.assertEqual(R.classify_command("echo '#not a comment' | cat"), ("other", False))
        self.assertEqual(R.classify_command("sed -ni '1,20p' f"), ("other", False))
        self.assertEqual(R.classify_command("sed -n -i '1,20p' f"), ("other", False))
        self.assertEqual(R.classify_command("sed --in-place -n '1,20p' f"), ("other", False))
        self.assertEqual(R.classify_command("python3 - <<'PY' && cat f\nprint('ok')\nPY"), ("bash_read", False))
        self.assertEqual(R.classify_command("cat f | cat -"), ("bash_read", False))
        # Coverage: compound sed ranges, attached scripts, env / separate shell flags, continuations
        self.assertEqual(R.classify_command("sed -n '1,20p;40,60p' f"), ("bash_read", True))
        self.assertEqual(R.classify_command("sed -ne'1,20p' f"), ("bash_read", True))
        self.assertEqual(R.classify_command("env cat f"), ("bash_read", False))
        self.assertEqual(R.classify_command("bash -l -c 'cat f'"), ("bash_read", False))
        self.assertEqual(R.classify_command("cat f \\\ng"), ("bash_read", False))
        # Coverage: grouped / conditional reads, wrapper flag clusters, joined continuations
        self.assertEqual(R.classify_command("if grep -q x f; then cat f; fi"), ("bash_read", False))
        self.assertEqual(R.classify_command("( cat f )"), ("bash_read", False))
        self.assertEqual(R.classify_command("{ cat f; }"), ("bash_read", False))
        self.assertEqual(R.classify_command("bash -eo pipefail -c 'cat f'"), ("bash_read", False))
        self.assertEqual(R.classify_command("bash -o pipefail -lc 'head -5 f'"), ("bash_read", True))

    def test_bash_read_paths(self):
        self.assertEqual(R.command_paths("cat a.py b.py", "/w"), ["/w/a.py", "/w/b.py"])
        self.assertEqual(R.command_paths("sed -n '1,4p' /abs/x.py", "/w"), ["/abs/x.py"])
        self.assertEqual(R.command_paths("head -n 5 x.py", "/w"), ["/w/x.py"])
        self.assertEqual(R.command_paths("nl -ba src/a.py | sed -n '1,200p'", "/w"), ["/w/src/a.py"])
        self.assertEqual(R.command_paths("bash -lc \"cat src/a.py\"", "/w"), ["/w/src/a.py"])
        # Coverage: option values, fds, quoted operands, cd tracking, argv lists
        self.assertEqual(R.command_paths("cat f 2>&1", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("cat 'a|b.py'", "/w"), ["/w/a|b.py"])
        self.assertEqual(R.command_paths("head f -n 3", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("head -c 5 f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("nl -b a f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths('nl -w 4 -s " " f', "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("bat --line-range 20:+5 f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("cd src && cat big.py", "/w"), ["/w/src/big.py"])
        self.assertEqual(R.command_paths("head -20 f; cat g", "/w"), ["/w/f", "/w/g"])
        self.assertEqual(R.command_paths("cat <<'EOF'\nhello\nEOF", "/w"), [])
        self.assertEqual(R.command_paths("cat <<'EOF'\nhello\nEOF\ncat f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("bash -lc 'head -5 f'; cat g", "/w"), ["/w/f", "/w/g"])
        self.assertEqual(R.command_paths("cat a >out; cat b", "/w"), ["/w/b"])          # only the visible read
        self.assertEqual(R.command_paths("sed -n --expression='1,20p' f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("tail -fn 20 log.txt", "/w"), [])
        self.assertEqual(R.command_paths("bash -lc 'cd src && cat f'; cat g", "/w"), ["/w/src/f", "/w/g"])   # a wrapper's cd is scoped
        self.assertEqual(R.command_paths("cat < f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("cat -- -f", "/w"), ["/w/-f"])
        self.assertEqual(R.command_paths("head -1 f | cat g", "/w"), ["/w/g"])
        self.assertEqual(R.command_reads("cat /w/f; head -1 /w/g", "/w"), [(["/w/f"], False), (["/w/g"], True)])
        # Additional coverage
        self.assertEqual(R.command_paths("cat /w/f # /w/g", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("cat f >out | head -20", "/w"), [])
        self.assertEqual(R.command_paths("bash -lc 'bash -lc \"cat f\"; cd src; cat g'; cat h", "/w"), ["/w/f", "/w/src/g", "/w/h"])
        self.assertEqual(R.command_paths("cat /w/./f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths(r"cat <some\ file", "/w"), ["/w/some file"])
        self.assertEqual(R.command_paths("python3 - <<'PY' && cat f\nprint('ok')\nPY", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("cat f | cat -", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("cat f | cat g -", "/w"), ["/w/f", "/w/g"])
        self.assertEqual(R.command_paths("cat f | head -5 -", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("sed -n '1,20p;40,60p' f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("sed -ne'1,20p' f", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("cat f | cat -- -", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("cat f \\\ng", "/w"), ["/w/f", "/w/g"])
        self.assertEqual(R.command_paths("cat fi\\\nle", "/w"), ["/w/file"])
        self.assertEqual(R.command_paths("if grep -q x f; then cat f; fi", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("( cat f )", "/w"), ["/w/f"])
        self.assertEqual(R.command_paths("bash -eo pipefail -c 'cat f'", "/w"), ["/w/f"])
        # Coverage: closers are stripped only when their opener was skipped; options end at `--`
        self.assertEqual(R.command_paths("cat done", "/w"), ["/w/done"])
        self.assertEqual(R.command_paths('cat "fi"', "/w"), ["/w/fi"])
        self.assertEqual(R.classify_command("tail -- -f"), ("bash_read", True))
        self.assertEqual(R.command_paths("tail -- -f", "/w"), ["/w/-f"])
        self.assertEqual(R.classify_command("bat -- --line-range=20:+5"), ("bash_read", False))
        # Coverage: env options, whitespace in sed ranges
        self.assertEqual(R.classify_command("env -u FOO cat f"), ("bash_read", False))
        self.assertEqual(R.command_paths("env -u FOO cat f", "/w"), ["/w/f"])
        self.assertEqual(R.classify_command('sed -n "1, 20p" f'), ("bash_read", True))
        # Coverage: clustered -ne, env -S / -C, tildes
        self.assertEqual(R.classify_command("sed -ne '/TODO/p' -e '1,20p' f"), ("search", False))
        self.assertEqual(R.classify_command("sed -ne '1,20p' f"), ("bash_read", True))
        self.assertEqual(R.command_paths("sed -ne '1,20p' f", "/w"), ["/w/f"])
        self.assertEqual(R.classify_command("env -S 'cat f'"), ("bash_read", False))
        self.assertEqual(R.command_paths("env -C src cat f", "/w"), ["/w/src/f"])
        with __import__("unittest.mock", fromlist=["patch"]).patch.dict(os.environ, {"HOME": "/synthetic/user-dir"}):
            self.assertEqual(R.command_paths("cat ~/config.txt", "/synthetic/user-dir/project"), ["/synthetic/user-dir/config.txt"])
        argv, workdir = R._codex_args({"type": "function_call", "arguments": json.dumps({"command": ["bash", "-lc", "nl -ba f | sed -n '1,200p'"], "workdir": "/w"})})
        self.assertEqual(R.classify_command(argv), ("bash_read", True))
        self.assertEqual(R.command_paths(argv, workdir), ["/w/f"])

    def test_codex_js_exec_batches(self):
        js = ('const r = await Promise.all([\n  tools.exec_command({cmd:"sed -n \'1,240p\' /w/a.md",workdir:"/w"}),\n'
              '  tools.exec_command({cmd: \'nl -ba b.ts | sed -n "1,120p"\', workdir: "/w"}),\n  tools.exec_command({cmd:`rg foo src`})\n]);')
        chain = R.js_exec_commands(js)
        self.assertEqual(chain, "cd /w && sed -n '1,240p' /w/a.md\ncd /w && nl -ba b.ts | sed -n \"1,120p\"\nrg foo src")
        self.assertEqual(R.classify_command(chain), ("bash_read", True))
        self.assertEqual(R.command_paths(chain, "/w"), ["/w/a.md", "/w/b.ts"])
        self.assertIsNone(R.js_exec_commands("cat f"))                      # the older plain-shell form of `exec`
        self.assertEqual(R.js_exec_commands('tools.exec_command({cmd:"cat \\"a b.py\\""})'), 'cat "a b.py"')
        # template-literal escapes decode; two commands, the second whole
        calls, _ = R.js_exec("text(await tools.exec_command({cmd: `head -1 f\\ncat g`}));", "/w")
        self.assertEqual(calls, [("/w", "head -1 f\ncat g")])
        self.assertEqual(R.classify_command(calls[0][1]), ("bash_read", False))
        # a batch with a whole read is a whole read of the batch
        self.assertEqual(R.classify_command(R.js_exec_commands('tools.exec_command({cmd:"cat f"}); tools.exec_command({cmd:"head -5 g"})')), ("bash_read", False))
        # an array of commands mapped over exec_command: every string literal is a candidate
        arr = 'const cmds = [\n  "nl -ba x.py | sed -n \'1,260p\'",\n  "nl -ba x.py | sed -n \'261,520p\'"\n];\nconst out = await Promise.all(cmds.map(c => tools.exec_command({cmd: c, workdir: "/w"})));\ntext(out.map(o => o.output).join("\\n"));'
        self.assertEqual(R.classify_command(R.js_exec_commands(arr)), ("bash_read", True))
        self.assertEqual(R.command_paths(R.js_exec_commands(arr), "/w"), ["/w/x.py", "/w/x.py"])
        # a nested workdir moves the path; the stream cwd is the default
        js2 = 'text(await tools.exec_command({cmd:"cat f",workdir:"/w/src"}));\ntext(await tools.exec_command({cmd:"cat g"}));'
        self.assertEqual(R.command_paths(R.js_exec_commands(js2, "/w"), "/w"), ["/w/src/f", "/w/g"])
        # a single-quoted patch literal decodes its escapes
        _, patches = R.js_exec("const patch = '*** Begin Patch\\n*** Update File: /w/f\\n@@\\n-a\\n+b\\n*** End Patch';\ntext(await tools.apply_patch({patch}));")
        self.assertEqual(R.patch_paths(patches[0], "/w"), ["/w/f"])
        # a shell command that merely mentions JavaScript keywords is not a snippet
        self.assertIsNone(R.js_exec("rg -n 'await|async' f; cat f"))
        # explicit and mapped commands in one snippet are both taken
        both = 'const cmds = ["cat README.md"];\ntext(await Promise.all(cmds.map(cmd => tools.exec_command({cmd}))));\ntext(await tools.exec_command({cmd:"git status --short"}));'
        self.assertEqual(R.js_exec_commands(both, "/w"), "cd /w && cat README.md\ncd /w && git status --short")   # source order = call order
        # a workdir literal is never taken as a command; a multiline command stays one call
        calls, _ = R.js_exec('const cmds = ["cat missing"];\ntext(await Promise.all(cmds.map(cmd => tools.exec_command({cmd, workdir:"/w"}))));', "/w")
        self.assertEqual(calls, [("/w", "cat missing")])
        calls, _ = R.js_exec('text(await tools.exec_command({cmd:"cd src\\ncat f"}));', "/w")
        self.assertEqual(calls, [("/w", "cd src\ncat f")])
        # quoted property names and a mapped array with one workdir literal
        self.assertEqual(R.command_paths(R.js_exec_commands('tools.exec_command({"cmd":"cat f","workdir":"/w/src"})', "/w"), "/w"), ["/w/src/f"])
        mapped = 'const cmds = ["cat f"];\nconst out = await Promise.all(cmds.map(c => tools.exec_command({cmd: c, workdir: "/w/src"})));'
        self.assertEqual(R.command_paths(R.js_exec_commands(mapped, "/w"), "/w"), ["/w/src/f"])
        # a heredoc inside a cmd literal keeps its newlines and is not a read
        py = 'const r = await tools.exec_command({"cmd":"python3 - <<\'PY\'\\nimport json\\nprint(1)\\nPY","workdir":"/w"});'
        self.assertEqual(R.classify_command(R.js_exec_commands(py)), ("other", False))
        # pure JS over earlier results has no commands; a patch literal is an edit
        self.assertIsNone(R.js_exec("const m = ALL.filter(x => /foo/.test(x.name));\ntext(m);"))   # no tools call: scanned as shell → other
        self.assertEqual(R.classify_command("const m = ALL.filter(x => /foo/.test(x.name));\ntext(m);"), ("other", False))
        cmd, patches = R.js_exec('const patch = "*** Begin Patch\\n*** Update File: src/a.py\\n@@\\n-a\\n+b\\n*** End Patch";\ntext(await tools.apply_patch({patch}));')
        self.assertEqual((cmd, R.patch_paths(patches[0], "/w")), ([], ["/w/src/a.py"]))

    def test_shell_patch_body(self):
        cmd = "apply_patch <<'PATCH'\n*** Begin Patch\n*** Update File: src/a.py\n@@\n-a\n+b\n*** End Patch\nPATCH"
        self.assertEqual(R.patch_paths(R._shell_patch_body(cmd), "/w"), ["/w/src/a.py"])
        self.assertIsNone(R._shell_patch_body("cat f"))
        bodies = R._shell_patch_bodies("cd /w/src && apply_patch <<'PATCH'\n*** Begin Patch\n*** Update File: f\n@@\n-a\n+b\n*** End Patch\nPATCH", "/w")
        self.assertEqual([(R.patch_paths(b, c)) for b, c in bodies], [["/w/src/f"]])

    def test_apply_patch_paths(self):
        p = "*** Begin Patch\n*** Update File: src/a.py\n@@\n*** Add File: src/b.py\n+x\n*** Delete File: c.py\n*** End Patch"
        self.assertEqual(R.patch_paths(p, "/w"), ["/w/src/a.py", "/w/src/b.py"])


class _Isolated(unittest.TestCase):
    """Keep the HMAC key used for project pseudonyms out of the real state directory."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls._env = {k: os.environ.get(k) for k in ("LOGMINE_REDACT_KEY", "LOGMINE_STATE_DIR")}
        os.environ["LOGMINE_REDACT_KEY"] = "k"
        os.environ["LOGMINE_STATE_DIR"] = cls.tmp.name

    @classmethod
    def tearDownClass(cls):
        for k, v in cls._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cls.tmp.cleanup()


class TestClaudeProfile(_Isolated):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.roots = build_claude(cls.tmp.name)
        cls.res = R.profile(cls.roots, "claude", thresholds=(200, 350))

    def test_counts(self):
        t = self.res["totals"]
        self.assertEqual(self.res["sessions"], 1)
        self.assertEqual(t["reads"], 5)                 # t1 t2 t3 t6 + subagent st1
        self.assertEqual(t["targeted_reads"], 1)        # t2
        self.assertEqual(t["piped_bash_reads"], 1)      # t4
        self.assertEqual(t["reread_reads"], 1)          # t6 (whole-file read of an already-read path)
        self.assertEqual(t["reread_bytes"], 8000)
        self.assertEqual(t["read_bytes"], 40000)
        self.assertEqual(t["read_tokens_est"], 10000)
        self.assertEqual(t["subagent_read_bytes"], 20000)
        k = self.res["by_stream_kind"]
        self.assertEqual((k["interactive"]["reads"], k["interactive"]["read_bytes"]), (4, 20000))
        self.assertEqual((k["background"]["reads"], k["background"]["read_bytes"]), (1, 20000))
        self.assertEqual(k["background"]["over_threshold"]["350"]["edit_after_read"], 0)
        self.assertEqual(t["tool_result_bytes_by_class"]["read_file"], 37000)
        self.assertEqual(t["tool_result_bytes_by_class"]["bash_read"], 3000)
        self.assertEqual(t["tool_result_bytes_by_class"]["bash_read_piped"], 5)

    def test_thresholds(self):
        o = self.res["totals"]["over_threshold"]
        self.assertEqual(set(o), {"200", "350"})
        self.assertEqual(o["350"]["reads"], 3)          # t1, t6, st1 (t3 has 100 lines, t2 is targeted)
        self.assertEqual(o["350"]["bytes"], 36000)
        self.assertAlmostEqual(o["350"]["share_of_read_bytes"], 0.9)
        self.assertEqual(o["350"]["edit_after_read"], 1)  # t1 → Edit on the same path; t6 and st1 are not followed by an edit
        self.assertAlmostEqual(o["350"]["edit_after_read_rate"], 1 / 3)
        self.assertEqual(o["200"]["reads"], 3)

    def test_tokens_and_resend(self):
        t = self.res["totals"]
        # 9 assistant records (7 top-level + 2 subagent) with the fixture default usage: input 10 + cache_creation 5 each, cache_read 100 each
        self.assertEqual(t["uncached_input_tokens"], 9 * 15)
        self.assertEqual(t["cached_input_tokens"], 9 * 100)
        self.assertAlmostEqual(t["read_to_uncached_ratio"], 10000 / 135)
        # a read enters context at the next request and is re-sent by every later request until compaction:
        # t1: a2 + {a3,a4,a5} = 3 re-sends; t2: {a4,a5} = 2; t3: {a5} = 1; t6 and st1: 0
        self.assertEqual(t["read_resend_tokens_est"], (8000 * 3 + 1000 * 2 + 3000 * 1) // 4)
        self.assertAlmostEqual(t["read_resend_to_cached_ratio"], 7250 / 900)

    def test_distributions_and_projects(self):
        d = self.res["distributions"]["read_lines"]
        self.assertEqual(d["count"], 5)
        self.assertEqual(d["p100"], 1000)
        self.assertEqual(len(self.res["by_project"]), 1)
        pid = next(iter(self.res["by_project"]))
        self.assertTrue(pid.startswith("proj-"))
        self.assertEqual(self.res["by_project"][pid]["reads"], 5)
        self.assertNotIn("srv-demo", json.dumps(self.res))  # project slugs never appear in the report

    def test_no_text_leaks(self):
        blob = json.dumps(self.res)
        self.assertNotIn("big.py", blob)
        self.assertNotIn("explain the big module", blob)


def _claude_stream(rows, cwd="/w"):
    """Feed synthetic records straight into the Claude stream builder (one transcript, no files)."""
    from unittest.mock import patch
    for r in rows:
        r.setdefault("cwd", cwd)
    with patch.object(R.CL, "iter_transcripts", return_value=[("mock", "-w", SID, False)]), \
            patch.object(R.C, "iter_jsonl", return_value=iter(rows)):
        return next(R._claude_streams("", ()))


def _codex_stream(rows):
    from unittest.mock import patch
    meta = {"type": "session_meta", "payload": {"id": "synthetic-rollout-two", "cwd": "/w", "source": "cli"}}
    with patch.object(R.CX, "iter_rollouts", return_value=iter(["mock"])), \
            patch.object(R.C, "iter_jsonl", return_value=iter([meta] + rows)):
        return next(R._codex_streams("", ()))


def _asst(n, blocks=(), usage=True, rid=None):
    d = F.claude_assistant(SID, TS % n, "a%d" % n, list(blocks))
    if rid:
        d["requestId"] = rid
    if not usage:
        d["message"].pop("usage")
    return d


class TestRegressions(unittest.TestCase):
    """Synthetic regression cases for request boundaries."""

    def test_compaction_before_any_request_closes_the_epoch(self):
        st = R._Stream("-w", SID, False)
        st.on_read("read_file", 8, 2, False, "/w/f", 0)
        st.on_compaction()
        for _ in range(3):
            st.on_request(10, 10)
        st.finish()
        self.assertEqual(st.reads[0]["resend"], 0)

    def test_codex_compaction_before_first_token_event(self):
        st = _codex_stream([codex_call("r", "cat f", TS % 1), codex_out("r", "abcd", TS % 1), {"type": "compacted", "payload": {}}]
                           + [codex_tokens(TS % 2, 10, 5, 1) for _ in range(4)])
        self.assertEqual((st.request, st.epoch, st.reads[0]["resend"]), (4, 1, 0))

    def test_codex_token_event_without_info_still_counts_a_request(self):
        st = _codex_stream([codex_call("r", "cat f", TS % 1), codex_out("r", "abcd", TS % 1), codex_tokens(TS % 2, 10, 5, 1),
                            {"type": "event_msg", "payload": {"type": "token_count", "info": None}}, codex_tokens(TS % 3, 10, 5, 1)])
        self.assertEqual((st.request, st.reads[0]["resend"]), (3, 1))

    def test_one_api_response_split_over_several_assistant_records_is_one_request(self):
        st = _claude_stream([
            _asst(1, [{"type": "text", "text": "x"}], rid="req_A"),
            _asst(2, [read_use("t", BIG)], rid="req_A"),          # same response, second content block
            read_result(SID, TS % 3, "u", "t", BIG, 2, 2, 8),
            _asst(4, [{"type": "text", "text": "y"}], rid="req_B"),
            _asst(5, [{"type": "text", "text": "z"}], usage=False, rid="req_C"),   # a request with no usage still counts
        ])
        self.assertEqual(st.request, 3)
        self.assertEqual((st.uncached, st.cached), (2 * 15, 2 * 100))
        self.assertEqual((st.reads[0]["issued"], st.reads[0]["resend"]), (1, 1))

    def test_list_content_and_batched_results(self):
        rr = F.claude_tool_result(SID, TS % 2, "u", "t")
        rr["message"]["content"][0]["content"] = [{"type": "text", "text": "x\n" * 400}]
        st = _claude_stream([_asst(1, [read_use("t", BIG)]), rr, _asst(3)])
        self.assertEqual((st.reads[0]["lines"], st.reads[0]["bytes"]), (400, 800))
        batch = read_result(SID, TS % 2, "u", "t", BIG, 400, 400, 800)
        batch["message"]["content"].append({"type": "tool_result", "tool_use_id": "s", "content": "x\n"})
        st = _claude_stream([_asst(1, [read_use("t", BIG), read_use("s", "/w/short")]), batch])
        self.assertEqual([r["lines"] for r in st.reads], [400, 1])     # per-record metadata is not applied to a batch

    def test_bytes_are_utf8(self):
        rr = F.claude_tool_result(SID, TS % 2, "u", "t")
        rr["message"]["content"][0]["content"] = "é中\n"
        st = _claude_stream([_asst(1, [read_use("t", BIG)]), rr])
        self.assertEqual(st.reads[0]["bytes"], 6)

    def test_notebook_edit_matches_its_read(self):
        nb = "/w/a.ipynb"
        st = _claude_stream([_asst(1, [read_use("t", nb)]), F.claude_tool_result(SID, TS % 2, "u", "t"),
                             _asst(3, [{"type": "tool_use", "id": "e", "name": "NotebookEdit", "input": {"notebook_path": nb, "new_source": "x"}}]),
                             F.claude_tool_result(SID, TS % 4, "v", "e")])
        self.assertTrue(st.reads[0]["edited_after"])

    def test_failed_read_is_an_error_not_a_read(self):
        st = _claude_stream([_asst(1, [read_use("t", BIG)]), F.claude_tool_result(SID, TS % 2, "u", "t", is_error=True),
                             _asst(3, [read_use("s", BIG)]), read_result(SID, TS % 4, "v", "s", BIG, 2, 2, 8)])
        self.assertEqual([(r["bytes"], r["reread"]) for r in st.reads], [(8, False)])
        self.assertEqual(st.bytes_by_class["error"], 6)

    def test_bash_read_keeps_the_calls_cwd(self):
        st = _claude_stream([_asst(1, [F.bash_use("r", "cat f")]), bash_result(SID, TS % 2, "u", "r", "line\n"), _asst(3, [edit_use("e", "/w/f")]),
                             F.claude_tool_result(SID, TS % 4, "v", "e")])
        self.assertEqual((st.reads[0]["paths"], st.reads[0]["edited_after"]), (["/w/f"], True))

    def test_codex_js_exec_patch_literal_is_an_edit(self):
        js = 'const patch = "*** Begin Patch\\n*** Update File: src/a.py\\n@@\\n-a\\n+b\\n*** End Patch";\ntext(await tools.apply_patch({patch}));'
        read = {"timestamp": TS % 1, "type": "response_item", "payload": {"type": "function_call", "name": "exec_command", "call_id": "r", "arguments": json.dumps({"cmd": "cat src/a.py", "workdir": "/w"})}}
        st = _codex_stream([read, codex_out("r", "x\n" * 400, TS % 1), codex_tokens(TS % 1, 10, 0, 1),
                            {"timestamp": TS % 2, "type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "p", "input": js}},
                            {"timestamp": TS % 2, "type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "p", "output": [{"type": "input_text", "text": "Done"}]}},
                            codex_tokens(TS % 2, 10, 0, 1)])
        self.assertTrue(st.reads[0]["edited_after"])
        self.assertEqual(st.bytes_by_class["edit"], 4)

    def test_codex_shell_apply_patch_heredoc_is_an_edit(self):
        st = _codex_stream([codex_call("r", "cat src/a.py", TS % 1), codex_out("r", "x\n" * 400, TS % 1), codex_tokens(TS % 1, 10, 0, 1),
                            codex_call("p", "apply_patch <<'PATCH'\n*** Begin Patch\n*** Update File: src/a.py\n@@\n-a\n+b\n*** End Patch\nPATCH", TS % 2),
                            codex_out("p", "Done", TS % 2), codex_tokens(TS % 2, 10, 0, 1)])
        self.assertTrue(st.reads[0]["edited_after"])
        self.assertEqual(st.bytes_by_class["edit"], 4)

    def test_usage_on_a_later_block_of_the_same_response_is_counted_once(self):
        st = _claude_stream([_asst(1, usage=False, rid="req_A"), _asst(2, rid="req_A"), _asst(3, rid="req_A")])
        self.assertEqual((st.request, st.uncached, st.cached), (1, 15, 100))

    def test_multifile_read_keeps_every_path(self):
        st = _claude_stream([_asst(1, [F.bash_use("r", "cat /w/f /w/g")]), bash_result(SID, TS % 2, "u", "r", "x\n" * 400),
                             _asst(3, [edit_use("e", "/w/f")]), F.claude_tool_result(SID, TS % 4, "v", "e"),
                             _asst(5, [read_use("s", "/w/f")]), read_result(SID, TS % 6, "w", "s", "/w/f", 2, 2, 8)])
        self.assertEqual(st.reads[0]["paths"], ["/w/f", "/w/g"])
        self.assertTrue(st.reads[0]["edited_after"])
        self.assertTrue(st.reads[1]["reread"])

    def test_js_batch_workdir_and_redirected_segments_resolve_paths(self):
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec", 'text(await tools.exec_command({cmd:"cat f",workdir:"/w/src"}));', "/w", "x\n" * 400), 1)
        R._codex_flush(st, ("exec_command", "cat a >out; cat b", "/w", "x\n" * 400), 1)
        R._codex_flush(st, ("exec_command", "rg -n 'await|async' f; cat f", "/w", "hello\n"), 1)
        st.on_edit("/w/src/f", 2)
        st.on_edit("/w/b", 2)
        st.finish()
        self.assertEqual([r["paths"] for r in st.reads], [["/w/src/f"], ["/w/b"], ["/w/f"]])
        self.assertEqual([r["edited_after"] for r in st.reads], [True, True, False])

    def test_session_and_project_labels_are_pseudonymised(self):
        from unittest.mock import patch
        project_label = "synthetic-project"
        opaque_session = "agent-" + "cafe" + "feed"
        st = R._Stream(project_label, "synthetic-session", False)
        sub = R._Stream(project_label, opaque_session, True)
        with patch.object(R, "_claude_streams", return_value=iter([st, sub])), patch.object(R, "load_key", return_value=b"k"):
            rows = R.profile({"claude_root": ""}, rows=True)["sessions_rows"]
        self.assertTrue(all(row["session"].startswith("sess-") for row in rows))
        self.assertNotIn(opaque_session, json.dumps(rows))
        self.assertNotIn(project_label, json.dumps(rows))

    def test_failed_edit_does_not_count(self):
        st = _claude_stream([_asst(1, [read_use("r", "/w/f")]), read_result(SID, TS % 2, "u", "r", "/w/f", 400, 400, 800),
                             _asst(3, [edit_use("e", "/w/f")]), F.claude_tool_result(SID, TS % 4, "v", "e", is_error=True)])
        self.assertFalse(st.reads[0]["edited_after"])
        self.assertEqual(st.bytes_by_class["error"], 6)

    def test_failed_codex_read_is_an_error_not_a_reread(self):
        st = _codex_stream([codex_call("r", "cat f", TS % 1),
                            codex_out("r", "Chunk ID: 0a1\nWall time: 0.01 seconds\nProcess exited with code 1\nOutput:\ncat: f: No such file\n", TS % 2),
                            codex_tokens(TS % 3, 10, 0, 1),
                            codex_call("s", "cat f", TS % 4), codex_out("s", "Exit code: 0\nWall time: 0 seconds\nOutput:\n" + "x\n" * 400, TS % 5),
                            codex_tokens(TS % 6, 10, 0, 1)])
        self.assertEqual([(r["reread"], r["lines"]) for r in st.reads], [(False, 400)])   # the body's lines, not the header's
        self.assertIn("error", st.bytes_by_class)

    def test_codex_turn_cwd_is_used(self):
        call = {"timestamp": TS % 1, "type": "response_item", "payload": {"type": "function_call", "name": "exec_command", "call_id": "r", "arguments": json.dumps({"cmd": "cat f"})}}
        st = _codex_stream([{"type": "turn_context", "payload": {"cwd": "/w/sub", "model": "m"}}, call, codex_out("r", "x\n", TS % 2), codex_tokens(TS % 3, 10, 0, 1)])
        self.assertEqual(st.reads[0]["paths"], ["/w/sub/f"])

    def test_mixed_batch_keeps_whole_and_partial_provenance(self):
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec_command", "cat /w/f; head -1 /w/g", "/w", "x\n" * 400), 1)
        R._codex_flush(st, ("exec_command", "cat /w/g", "/w", "x\n" * 400), 2)
        R._codex_flush(st, ("exec_command", "cat /w/f", "/w", "x\n" * 400), 3)
        st.finish()
        self.assertEqual([r["reread"] for r in st.reads], [False, False, True])
        self.assertEqual(st.reads[0]["paths"], ["/w/f", "/w/g"])

    def test_shell_patch_after_cd_resolves_against_the_new_cwd(self):
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec_command", "cat /w/src/f", "/w", "x\n" * 400), 1)
        R._codex_flush(st, ("exec_command", "cd /w/src && apply_patch <<'PATCH'\n*** Begin Patch\n*** Update File: f\n@@\n-a\n+b\n*** End Patch\nPATCH", "/w", "Done"), 2)
        st.finish()
        self.assertTrue(st.reads[0]["edited_after"])

    def test_js_nested_failure_and_native_patch_failure_are_errors(self):
        st = R._Stream("-w", SID, False)
        out = json.dumps({"exit_code": 1, "output": "cat: missing.py: No such file or directory\n"})
        R._codex_flush(st, ("exec", 'text(await tools.exec_command({cmd:"cat missing.py",workdir:"/w"}));', "/w", out), 1)
        R._codex_flush(st, ("exec_command", "cat missing.py", "/w", "x\n"), 2)
        self.assertEqual((len(st.reads), st.reads[0]["reread"], st.bytes_by_class["error"]), (1, False, len(out.encode())))
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec_command", "cat f", "/w", "x\n" * 400), 1)
        err = "apply_patch verification failed: Failed to find expected lines in /w/f:\nnonexistent"
        R._codex_flush(st, ("apply_patch", "*** Begin Patch\n*** Update File: f\n@@\n-nonexistent\n+x\n*** End Patch", "/w", err), 2)
        st.finish()
        self.assertFalse(st.reads[0]["edited_after"])
        self.assertEqual(st.bytes_by_class["error"], len(err.encode()))

    def test_js_batch_children_are_classified_one_by_one(self):
        # the real output form: a header, then one {exit_code, output} object per call, concatenated
        js = 'const r = await Promise.all([tools.exec_command({cmd:"cat missing.py"}), tools.exec_command({cmd:"rg foo g"}), tools.exec_command({cmd:"cat f"})]);'
        objs = [{"chunk_id": "a", "exit_code": 1, "output": "cat: missing.py: No such file\n"},
                {"chunk_id": "b", "exit_code": 0, "output": "1:foo\n"},
                {"chunk_id": "c", "exit_code": 0, "output": "x\n" * 400}]
        out = "Script completed\nWall time 0.1 seconds\nOutput:\n" + "".join(json.dumps(o) for o in objs)
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec", js, "/w", out), 1)
        self.assertEqual([(r["paths"], r["lines"]) for r in st.reads], [(["/w/f"], 400)])
        self.assertEqual(st.bytes_by_class["error"], len(json.dumps(objs[0]).encode()))
        self.assertEqual(st.bytes_by_class["search"], len(json.dumps(objs[1]).encode()))
        self.assertEqual(sum(st.bytes_by_class.values()), len(out.encode()))
        self.assertNotIn("/w/missing.py", st.whole_read_paths)
        # a shell command that quotes the JavaScript marker is still shell for the native tool
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec_command", "rg -n -F 'tools.exec_command(' driver.py; cat README.md", "/w", "x\n" * 400), 1)
        self.assertEqual(len(st.reads), 1)
        # a file whose content looks like a result object does not change a native tool's status
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec_command", "cat result.json", "/w", "Exit code: 0\nWall time: 0 seconds\nOutput:\n" + json.dumps({"exit_code": 1, "output": "x"})), 1)
        self.assertEqual(len(st.reads), 1)
        # `Script failed` is a failed batch
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec", js, "/w", "Script failed\nWall time 0.1 seconds\nOutput:\nTypeError: boom"), 1)
        self.assertEqual((len(st.reads), st.bytes_by_class["error"] > 0), (0, True))

    def test_js_batch_edge_cases(self):
        def flush(script, objs, st=None):
            st = st or R._Stream("-w", SID, False)
            body = objs if isinstance(objs, str) else "".join(json.dumps(o) for o in objs)
            R._codex_flush(st, ("exec", script, "/w", "Script completed\nWall time 0.1 seconds\nOutput:\n" + body), 1)
            return st
        # mapped then explicit: outputs pair with the calls in source order
        st = flush('const cmds=["cat f"];text(await Promise.all(cmds.map(cmd=>tools.exec_command({cmd}))));text(await tools.exec_command({cmd:"git status --short"}));',
                   [{"exit_code": 0, "output": "x\n" * 400}, {"exit_code": 0, "output": " M f\n"}])
        self.assertEqual([(r["paths"], r["lines"]) for r in st.reads], [(["/w/f"], 400)])
        # a mapped batch whose only child failed: error, no read, no provenance
        st = flush('const cmds = ["cat missing"];\ntext(await Promise.all(cmds.map(cmd => tools.exec_command({cmd, workdir:"/w"}))));',
                   [{"exit_code": 1, "output": "cat: missing: No such file\n"}])
        self.assertEqual((len(st.reads), st.bytes_by_class["error"] > 0, st.whole_read_paths), (0, True, set()))
        # a failed child that cannot be paired (child count differs): the batch is a read without provenance
        st = flush('text(await tools.exec_command({cmd:"cat a"}));text(await tools.exec_command({cmd:"cat b"}));text(await tools.exec_command({cmd:"cat c"}));',
                   [{"exit_code": 1, "output": "cat: a: No such file\n"}, {"exit_code": 0, "output": "x\n" * 400}])
        self.assertEqual([(r["paths"], r["lines"]) for r in st.reads], [([], 400)])
        # a failed patch inside the JavaScript tool is an error, not an edit
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec_command", "cat f", "/w", "x\n" * 400), 1)
        js = 'const patch = "*** Begin Patch\\n*** Update File: f\\n@@\\n-a\\n+b\\n*** End Patch";\ntext(await tools.apply_patch({patch}));'
        flush(js, "apply_patch verification failed: Failed to find expected lines in /w/f:\na", st)
        st.finish()
        self.assertEqual((st.reads[0]["edited_after"], st.bytes_by_class["edit"], st.bytes_by_class["error"] > 0), (False, 0, True))

    def test_js_batch_output_order_and_allsettled(self):
        def flush(script, body):
            st = R._Stream("-w", SID, False)
            R._codex_flush(st, ("exec", script, "/w", "Script completed\nWall time 0.1 seconds\nOutput:\n" + body), 1)
            return st
        # per-callback printing completes in any order: no positional pairing, one read with all paths and lines
        script = 'await Promise.all(["sleep 0.1; cat big.py", "head -1 small.py"].map(async cmd => text(await tools.exec_command({cmd, workdir:"/w"}))));'
        st = flush(script, "".join(json.dumps({"exit_code": 0, "output": o}) for o in ("small\n", "big\n" * 400)))
        self.assertEqual([(r["paths"], r["lines"], r["targeted"]) for r in st.reads], [(["/w/big.py", "/w/small.py"], 401, False)])
        self.assertEqual(st.whole_read_paths, {"/w/big.py"})
        # Promise.allSettled envelopes are unwrapped; a rejected entry is a failure
        script = 'text(await Promise.allSettled(["cat big.py", "cat missing.py", "cat c.py"].map(cmd => tools.exec_command({cmd, workdir:"/w"}))));'
        body = json.dumps([{"status": "fulfilled", "value": {"exit_code": 0, "output": "big\n" * 400}},
                           {"status": "fulfilled", "value": {"exit_code": 1, "output": "cat: missing.py: No such file\n"}},
                           {"status": "rejected", "reason": "boom"}])
        st = flush(script, body)
        self.assertEqual([(r["paths"], r["lines"]) for r in st.reads], [(["/w/big.py"], 400)])
        self.assertNotIn("/w/missing.py", st.whole_read_paths)
        self.assertTrue(st.bytes_by_class["error"] > 0)

    def test_async_map_that_returns_results_keeps_positional_pairing(self):
        js = 'text(await Promise.all(["cat a", "cat b"].map(async cmd => tools.exec_command({cmd}))));'
        body = json.dumps([{"exit_code": 0, "output": "x\n" * 200}, {"exit_code": 0, "output": "y\n" * 200}])
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec", js, "/w", "Script completed\nWall time 0.1 seconds\nOutput:\n" + body), 1)
        self.assertEqual([(r["paths"], r["lines"]) for r in st.reads], [(["/w/a"], 200), (["/w/b"], 200)])

    def test_yielded_scripts_resume_through_wait_and_write_stdin(self):
        js = 'text(await tools.exec_command({cmd:"cat f"}));'
        running = "Script running with cell ID 7\nWall time 5.0 seconds\nOutput:\n"
        done = "Script completed\nWall time 9.0 seconds\nOutput:\n" + json.dumps({"exit_code": 0, "output": "x\n" * 400})
        st = _codex_stream([
            {"timestamp": TS % 1, "type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": "e", "input": js}},
            {"timestamp": TS % 2, "type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": "e", "output": running}},
            codex_tokens(TS % 2, 10, 0, 1),
            {"timestamp": TS % 3, "type": "response_item", "payload": {"type": "function_call", "name": "wait", "call_id": "w", "arguments": json.dumps({"cell_id": 7, "yield_time_ms": 5000})}},
            {"timestamp": TS % 4, "type": "response_item", "payload": {"type": "function_call_output", "call_id": "w", "output": done}},
            codex_tokens(TS % 4, 10, 0, 1),
            # a streaming process: exec_command yields, write_stdin returns the chunk
            {"timestamp": TS % 5, "type": "response_item", "payload": {"type": "function_call", "name": "exec_command", "call_id": "p", "arguments": json.dumps({"cmd": "cat g", "workdir": "/w", "yield_time_ms": 100})}},
            {"timestamp": TS % 6, "type": "response_item", "payload": {"type": "function_call_output", "call_id": "p", "output": "Chunk ID: synthetic\nWall time: 5.0 seconds\nProcess running with session ID 4562\nOriginal token count: 0\nOutput:\n"}},
            codex_tokens(TS % 6, 10, 0, 1),
            {"timestamp": TS % 7, "type": "response_item", "payload": {"type": "function_call", "name": "write_stdin", "call_id": "s", "arguments": json.dumps({"session_id": 4562, "chars": "", "yield_time_ms": 100})}},
            {"timestamp": TS % 8, "type": "response_item", "payload": {"type": "function_call_output", "call_id": "s", "output": "Chunk ID: synthetic\nWall time: 0.0 seconds\nProcess exited with code 0\nOriginal token count: 49\nOutput:\n" + "y\n" * 500}},
            codex_tokens(TS % 8, 10, 0, 1),
        ])
        self.assertEqual([(r["paths"], r["lines"]) for r in st.reads], [(["/w/f"], 400), (["/w/g"], 500)])
        placeholder = "Chunk ID: synthetic\nWall time: 5.0 seconds\nProcess running with session ID 4562\nOriginal token count: 0\nOutput:\n"
        header = "Script completed\nWall time 9.0 seconds\nOutput:\n"
        # the two running placeholders and the completed batch's header are `other`; the child object is the read
        self.assertEqual(st.bytes_by_class["other"], len(running.encode()) + len(placeholder.encode()) + len(header.encode()))
        chunk = "Chunk ID: synthetic\nWall time: 0.0 seconds\nProcess exited with code 0\nOriginal token count: 49\nOutput:\n" + "y\n" * 500
        self.assertEqual(sum(st.bytes_by_class.values()), sum(len(x.encode()) for x in (running, done, placeholder, chunk)))

    def test_child_process_resumed_by_write_stdin_inside_a_snippet(self):
        def ex(cid, script, obj, n):
            return [{"timestamp": TS % n, "type": "response_item", "payload": {"type": "custom_tool_call", "name": "exec", "call_id": cid, "input": script}},
                    {"timestamp": TS % n, "type": "response_item", "payload": {"type": "custom_tool_call_output", "call_id": cid, "output": "Script completed\nWall time 1 seconds\nOutput:\n" + json.dumps(obj)}},
                    codex_tokens(TS % n, 100, 0, 1)]
        rows = ex("a", 'text(await tools.exec_command({cmd:"python gen.py; cat report.txt",workdir:"/w",yield_time_ms:1}));', {"session_id": 42, "exit_code": None, "output": ""}, 1)
        rows += ex("b", 'text(await tools.write_stdin({session_id:42,chars:""}));', {"exit_code": 0, "output": "x\n" * 400}, 2)
        st = _codex_stream(rows)
        self.assertEqual([(r["paths"], r["lines"]) for r in st.reads], [(["/w/report.txt"], 400)])

    def test_low_volume_items(self):
        # a running child may omit exit_code entirely
        st = R._Stream("-w", SID, False)
        R._codex_flush(st, ("exec", 'text(await tools.exec_command({cmd:"python gen.py; cat report.txt"}));', "/w", json.dumps({"session_id": 42, "output": ""})), 1)
        R._codex_flush(st, ("exec", 'text(await tools.write_stdin({session_id:42,chars:""}));', "/w", json.dumps({"exit_code": 0, "output": "x\n" * 400})), 2)
        self.assertEqual([(r["paths"], r["lines"]) for r in st.reads], [(["/w/report.txt"], 400)])
        self.assertEqual(R.command_paths("cd -- /w/sub && cat f", "/w"), ["/w/sub/f"])
        self.assertEqual(R.command_paths("bash -lc 'cat' <f", "/w"), ["/w/f"])

    def test_read_after_shell_patch_still_counts(self):
        st = R._Stream("-w", SID, False)
        cmd = "apply_patch <<'PATCH'\n*** Begin Patch\n*** Update File: f\n@@\n-a\n+b\n*** End Patch\nPATCH\ncat f"
        R._codex_flush(st, ("exec_command", cmd, "/w", "Done!\n" + "x\n" * 400), 1)
        st.finish()
        self.assertEqual((len(st.reads), st.reads[0]["paths"], st.reads[0]["lines"]), (1, ["/w/f"], 401))
        self.assertEqual(st.edits, [(1, "/w/f")])

    def test_js_batch_with_one_failed_child_keeps_the_successful_read(self):
        st = R._Stream("-w", SID, False)
        out = json.dumps([{"exit_code": 1, "output": ""}, {"exit_code": 0, "output": "x\n" * 400}])
        R._codex_flush(st, ("exec", 'const r = await Promise.all([tools.exec_command({cmd:"rg missing f"}), tools.exec_command({cmd:"cat f"})]);', "/w", out), 1)
        self.assertEqual((len(st.reads), st.reads[0]["paths"]), (1, ["/w/f"]))

    def test_equivalent_paths_join(self):
        st = _claude_stream([_asst(1, [read_use("r", "/w/./f")]), read_result(SID, TS % 2, "u", "r", "/w/./f", 2, 2, 8),
                             _asst(3, [edit_use("e", "/w/f")]), F.claude_tool_result(SID, TS % 4, "v", "e"),
                             _asst(5, [read_use("s", "/w/sub/../f")]), read_result(SID, TS % 6, "w", "s", "/w/sub/../f", 2, 2, 8)])
        self.assertEqual((st.reads[0]["edited_after"], st.reads[1]["reread"]), (True, True))

    def test_rows_never_carry_a_path_bearing_entrypoint_or_session(self):
        from unittest.mock import patch
        st = R._Stream("synthetic-project", "/synthetic/notes", False)
        st.entrypoint = "/synthetic/launcher"
        with patch.object(R, "_claude_streams", return_value=iter([st])), patch.object(R, "load_key", return_value=b"k"):
            rows = R.profile({"claude_root": ""}, rows=True)["sessions_rows"]
        self.assertEqual(rows[0]["entrypoint"], "other")
        self.assertTrue(rows[0]["session"].startswith("sess-"))
        self.assertNotIn("private", json.dumps(rows))


class TestCodexProfile(_Isolated):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.roots = build_codex(cls.tmp.name)
        cls.res = R.profile(cls.roots, "codex", thresholds=(350,))

    def test_counts(self):
        t = self.res["totals"]
        self.assertEqual(self.res["sessions"], 1)
        self.assertEqual(t["reads"], 4)                 # c1, c2 (targeted), c6 (targeted slice), c5 (re-read)
        self.assertEqual(t["targeted_reads"], 2)
        self.assertEqual(t["piped_bash_reads"], 1)
        self.assertEqual(t["reread_reads"], 1)
        self.assertEqual(t["read_bytes"], 2000 + 200 + 120 * 12 + 2000)
        o = t["over_threshold"]["350"]
        self.assertEqual(o["reads"], 2)
        self.assertEqual(o["edit_after_read"], 1)       # c1 → apply_patch on src/big.py; c5 is after the patch

    def test_tokens_and_resend(self):
        t = self.res["totals"]
        # last_token_usage per token_count event: uncached = input - cached
        self.assertEqual(t["uncached_input_tokens"], 1000 + 500 + 100 + 50 + 100 + 900)
        self.assertEqual(t["cached_input_tokens"], 0 + 1000 + 1500 + 1600 + 1600 + 0)
        # requests = token_count events; a call is issued by the event that follows its output and enters
        # the context one request later. Epoch 1 ends at request 5 (the patch), then compaction.
        # c1: issued 1, enters 2, re-sent 3,4,5 = 3; c2: issued 2, enters 3 = 2; c6: issued 4, enters 5 = 0;
        # c5: issued 6 (after the compaction), enters 7, nothing follows = 0
        self.assertEqual(t["read_resend_tokens_est"], (2000 * 3 + 200 * 2) // 4)


if __name__ == "__main__":
    unittest.main()
