import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/agentc/scripts"))
import isolation
import subscription


class Fixture:
    def __init__(self):
        self.account = {
            "auth": "subscription",
            "confirmed": True,
            "available": True,
            "approved": True,
            "bounded": True,
        }
        self.output = {"files": {"x": "after\n"}, "evidence": ["example"]}
        self.calls = []
        self.raw = []

    def reserve(self, host, prompt, tokens):
        return self.account

    def run(self, argv, prompt, tokens):
        self.raw.append(prompt)
        self.calls.append((argv, json.loads(prompt), tokens))
        # Simulate the CLI streams inside the credential-free worker jail.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "response").write_text(json.dumps(self.output))
            code = """
import json, sys
message = open('response').read()
usage = dict(input_tokens=6, output_tokens=4)
with open('stream', 'w') as out:
    def emit(**event):
        print(json.dumps(event), file=out)
    if sys.argv[1] == 'codex':
        assert '--json' in sys.argv and 'read-only' in sys.argv
        emit(type='item.completed', item=dict(type='agent_message', text=message))
        emit(type='turn.completed', usage=usage)
    else:
        assert sys.argv[1] == 'claude' and sys.argv[sys.argv.index('--tools')+1] == ''
        emit(type='result', subtype='success', is_error=False, result=message, usage=usage)
"""
            cmd = ["/usr/bin/python3", "-I", "-S", "-c", code, *argv]
            if isolation.run(root, cmd)["status"] != "passed":
                raise RuntimeError("fixture failed")
            return (root / "stream").read_text()


class AdapterTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.runner = Fixture()
        self.task = {
            "id": "F1-build",
            "tool": "codex",
            "objective": "edit",
            "feature": "F1",
            "acceptance": "AC1",
            "constraints": "local",
            "artifacts": ["diff"],
            "allowed_paths": ["x"],
            "skills": ["format"],
            "token_ceiling": 50,
            "tokens_used": 10,
            "attempts": [{"code": "private"}],
        }

    def execute(self):
        return subscription.execute(
            self.task,
            {"x": "before\n", "private": "private"},
            {"format": "style", "unused": "private"},
            project_remaining=30,
            runner=self.runner,
        )

    def test_both_hosts_return_reviewable_proposals_with_measured_usage(self):
        for host in ("codex", "claude"):
            self.task["tool"] = host
            report = self.execute()
            self.assertEqual(report["status"], "review")
            self.assertEqual(report["tokens"], 10)
            self.assertEqual(report["files"], ["x"])
            self.assertIn("-before\n+after\n", report["patch"])
            argv, prompt, cap = self.runner.calls[-1]
            self.assertEqual((argv[0], cap), (host, 30))
            self.assertNotIn("private", json.dumps(prompt))
            self.assertEqual(prompt["skills"], {"format": "style"})

    def test_arabic_context_is_sent_without_escapes_or_padding(self):
        context = {"x": "مرحبا بالعيادة\n", "private": "private"}
        subscription.execute(self.task, context, {"format": "style"},
                             project_remaining=30, runner=self.runner)
        raw = self.runner.raw[-1]
        self.assertIn("مرحبا بالعيادة", raw)
        self.assertNotIn("\\u06", raw)
        self.assertNotIn('", "', raw)
        self.assertEqual(json.loads(raw)["context"], {"x": "مرحبا بالعيادة\n"})

    def test_exact_edits_build_the_same_patch_as_full_files(self):
        files = {"x": "a\nb\nc\n", "new": None}
        whole = subscription.proposal(json.dumps(
            {"files": {"x": "a\nB\nc\n"}, "evidence": []}), 5, files)
        edit = subscription.proposal(json.dumps(
            {"edits": {"x": [{"find": "b\n", "replace": "B\n"}]}, "evidence": []}), 5, files)
        self.assertEqual(edit["status"], "review")
        self.assertEqual(edit["patch"], whole["patch"])
        mixed = subscription.proposal(json.dumps({
            "edits": {"x": [{"find": "a", "replace": "A"}, {"find": "c", "replace": "C"}]},
            "files": {"new": "created\n"}, "evidence": ["both"]}), 5, files)
        self.assertEqual(mixed["files"], ["new", "x"])
        self.assertIn("+A\n", mixed["patch"])
        self.assertIn("+C\n", mixed["patch"])

    def test_lf_edits_match_a_crlf_file_once_and_keep_its_endings(self):
        files = {"x": "a\r\nb\r\nc\r\n", "y": "k\r\nv\r\nk\r\nv\r\n"}
        report = subscription.proposal(json.dumps({"edits": {"x": [
            {"find": "a\nb\n", "replace": "a\nB\nnew\n"}]}, "evidence": []}), 5, files)
        self.assertEqual(report["status"], "review")
        self.assertIn("+B\r\n", report["patch"])
        self.assertIn("+new\r\n", report["patch"])
        self.assertNotIn("+B\n", report["patch"].replace("\r\n", ""))
        repeated = subscription.proposal(json.dumps({"edits": {"y": [
            {"find": "k\nv", "replace": "z"}]}, "evidence": []}), 5, files)
        self.assertEqual(repeated["reason"], "edit_not_unique")
        lf = subscription.proposal(json.dumps({"edits": {"x": [
            {"find": "b", "replace": "B"}]}, "evidence": []}), 5, {"x": "a\nb\n"})
        self.assertEqual(lf["status"], "review")

    def test_ambiguous_or_missing_edits_are_blocked(self):
        files = {"x": "same\nsame\n", "new": None}
        for edits in (
            {"x": [{"find": "same", "replace": "other"}]},
            {"x": [{"find": "absent", "replace": "other"}]},
            {"x": [{"find": "", "replace": "other"}]},
            {"x": []},
            {"new": [{"find": "a", "replace": "b"}]},
            {"y": [{"find": "same", "replace": "b"}]},
            {"x": [{"find": "same\nsame", "replace": "same\nsame"}]},
        ):
            report = subscription.proposal(
                json.dumps({"edits": edits, "evidence": []}), 5, files)
            self.assertEqual(report["status"], "blocked", edits)
            self.assertIn(report["reason"], subscription.REJECTIONS)
        both = {"edits": {"x": [{"find": "same\nsame", "replace": "one"}]},
                "files": {"x": "two\n"}, "evidence": []}
        self.assertEqual(subscription.proposal(json.dumps(both), 5, files)["status"], "blocked")
        self.assertEqual(subscription.proposal(json.dumps({"evidence": []}), 5, files)["status"],
                         "blocked")

    def test_one_fenced_json_reply_is_read_but_nothing_looser(self):
        files = {"x": "a\nb\n"}
        body = json.dumps({"edits": {"x": [{"find": "b\n", "replace": "B\n"}]},
                           "evidence": ["fenced"]})
        plain = subscription.proposal(body, 5, files)
        for message in ("```json\n%s\n```" % body, "\n```\n%s\n```\n" % body):
            self.assertEqual(subscription.proposal(message, 5, files), plain)
        readme = json.dumps({"files": {"x": "a\n```python\nprint(1)\n```\n"},
                             "evidence": []})
        self.assertEqual(subscription.proposal("```json\n%s\n```" % readme, 5, files),
                         subscription.proposal(readme, 5, files))
        for message in (
            "Here you go:\n```json\n%s\n```" % body,
            "```json\n%s\n```\nDone." % body,
            "```json\n%s\n```\n```json\n%s\n```" % (body, body),
            "```python\n%s\n```" % body,
            "```json %s```" % body,
        ):
            report = subscription.proposal(message, 5, files)
            self.assertEqual(report["reason"], "not_json", message)

    def test_rejections_name_a_fixed_reason_without_host_text(self):
        files = {"x": "one\ntwo\none\n", "new": None}
        cases = {
            "not json, secret": "not_json",
            json.dumps({"files": {"x": "a"}}): "wrong_shape",
            json.dumps({"files": {"y": "a"}, "evidence": []}): "unknown_path",
            json.dumps({"files": {"x": files["x"]}, "evidence": []}): "no_change",
            json.dumps({"edits": {"x": [{"find": "three", "replace": "3"}]}, "evidence": []}): "edit_not_found",
            json.dumps({"edits": {"x": [{"find": "one", "replace": "1"}]}, "evidence": []}): "edit_not_unique",
            json.dumps({"edits": {"new": [{"find": "a", "replace": "b"}]}, "evidence": []}): "edit_on_new_file",
        }
        for message, reason in cases.items():
            report = subscription.proposal(message, 7, files)
            self.assertEqual(report, {"status": "blocked", "tokens": 7, "reason": reason})

    def test_only_trusted_reservation_can_authorize_execution(self):
        self.task["approved"] = True
        for mismatch in (
            {"auth": "api"},
            {"confirmed": 1},
            {"available": False},
            {"approved": False},
            {"bounded": False},
            {"api_key": "unused"},
        ):
            with patch.dict(self.runner.account, mismatch), self.assertRaises(
                PermissionError
            ):
                self.execute()
        for key in (
            "OPENAI_API_KEY",
            "ANTHROPIC_AUTH_TOKEN",
            "CODEX_API_KEY",
            "ANTHROPIC_API_KEY",
        ):
            with patch.dict(os.environ, {key: "unused"}), self.assertRaises(
                PermissionError
            ):
                self.execute()
        for invalid in (
            {"tool": "bash"},
            {"tokens_used": 50},
            {"tokens_used": -1},
            {"token_ceiling": True},
            {"allowed_paths": ["../x"]},
            {"allowed_paths": ["/x"]},
            {"allowed_paths": [".git/config"]},
            {"skills": ["missing"]},
            {"objective": {"extra": "private"}},
            {"artifacts": ["test-results"]},
        ):
            with patch.dict(self.task, invalid), self.assertRaises(PermissionError):
                self.execute()
        self.assertEqual(self.runner.calls, [])

    def test_explicit_new_file_context_never_authorizes_host_aliases(self):
        for alias in (".agents/skills/agentc", ".claude/skills/agentc"):
            for path in (alias, alias + "/SKILL.md"):
                with self.assertRaises(PermissionError):
                    subscription.execute(
                        dict(self.task, allowed_paths=[path]), {path: None}, {"format": "style"},
                        project_remaining=30, runner=self.runner,
                    )
        self.assertFalse(self.runner.calls)

    def test_refused_output_still_costs_tokens(self):
        for invalid in (
            {"files": {"../x": "escape"}},
            {"files": {"y": "outside"}},
            {"command": "sh"},
            {"evidence": 1},
        ):
            with patch.dict(self.runner.output, invalid):
                report = self.execute()
                self.assertIn(report.pop("reason"), ("unknown_path", "wrong_shape"))
                self.assertEqual(report, {"status": "blocked", "tokens": 10})

    def test_unknown_usage_retains_reservation_without_retry(self):
        for stream in (
            "",
            "bad",
            '{"type":"turn.failed"}',
            '{"type":"turn.completed"}',
        ):
            with patch.object(self.runner, "run", return_value=stream) as run:
                self.assertEqual(self.execute(), {"status": "unknown", "tokens": 30})
                run.assert_called_once()
        with patch.object(self.runner, "run", side_effect=TimeoutError):
            self.assertEqual(self.execute(), {"status": "unknown", "tokens": 30})
        self.task["tokens_used"] = 45
        self.assertEqual(self.execute(), {"status": "unknown", "tokens": 10})
