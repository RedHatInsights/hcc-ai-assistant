import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import review


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.result = {"summary": "Looks sound.", "code_score": 8, "architecture_score": 9, "findings": []}
        self.finding = {
            "severity": "high",
            "path": "proxy.py",
            "line": 4,
            "issue": "Check <identity> before dispatching to @example.",
            "fix": "Use the authenticated identity.",
        }

    def test_gate_blocks_low_scores_and_high_findings(self):
        self.assertTrue(review.gate_passes(self.result))
        self.assertFalse(review.gate_passes({**self.result, "architecture_score": 7}))
        self.assertFalse(review.gate_passes({**self.result, "findings": [self.finding]}))

    def test_validation_rejects_hallucinated_path_and_boolean_score(self):
        review.validate_review({**self.result, "findings": [self.finding]}, {"proxy.py"})
        with self.assertRaisesRegex(ValueError, "invalid location"):
            review.validate_review({**self.result, "findings": [self.finding]}, {"other.py"})
        with self.assertRaisesRegex(ValueError, "scores"):
            review.validate_review({**self.result, "code_score": True}, {"proxy.py"})

    def test_report_quotes_untrusted_model_output(self):
        report = review.render_report({**self.result, "findings": [self.finding]}, "base", "head")
        self.assertTrue(report.startswith(review.MARKER))
        self.assertIn("Needs review", report)
        self.assertIn("&lt;identity&gt;", report)
        self.assertNotIn("@example", report)

    def test_cursor_receives_isolated_diff_and_no_github_token(self):
        result = {"type": "result", "subtype": "success", "is_error": False, "result": json.dumps(self.result)}

        def fake_cursor(command, *, cwd, env, stdout, **kwargs):
            self.assertEqual((cwd / "pull-request.diff").read_text(), "diff content")
            self.assertEqual(command[command.index("--mode") + 1], "ask")
            self.assertEqual(command[command.index("--sandbox") + 1], "enabled")
            self.assertIn("--trust", command[:-2])
            self.assertEqual(command[-2], "--")
            self.assertTrue(command[-1].startswith("---\n"))
            self.assertIn("pull-request.diff", command[-1])
            self.assertNotIn("test-key", command)
            self.assertEqual(env["CURSOR_API_KEY"], "test-key")
            self.assertNotIn("GH_TOKEN", env)
            self.assertNotIn("GITHUB_TOKEN", env)
            stdout.write(json.dumps(result).encode())
            return subprocess.CompletedProcess(command, 0)

        with (
            patch.dict("os.environ", {"GH_TOKEN": "publisher-token"}),
            patch(
                "review.subprocess.run",
                side_effect=fake_cursor,
            ),
        ):
            self.assertEqual(review.request_review("diff content", "cursor-test", "test-key"), self.result)
            result["is_error"] = True
            with self.assertRaisesRegex(ValueError, "complete structured review"):
                review.request_review("diff content", "cursor-test", "test-key")

    def test_scope_excludes_base_only_changes_and_keeps_base_checked_out(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args):
                return subprocess.check_output(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                    cwd=repo,
                    text=True,
                    stderr=subprocess.DEVNULL,
                ).strip()

            git("init", "--initial-branch=base")
            (repo / "shared.txt").write_text("shared\n")
            git("add", ".")
            git("commit", "-m", "shared")
            shared = git("rev-parse", "HEAD")
            git("switch", "-c", "candidate")
            (repo / "feature.txt").write_text("PR change\n")
            git("add", ".")
            git("commit", "-m", "candidate")
            head = git("rev-parse", "HEAD")
            git("switch", "base")
            (repo / "base.txt").write_text("base-only change\n")
            git("add", ".")
            git("commit", "-m", "base")
            base = git("rev-parse", "HEAD")
            with patch("review.ROOT", repo):
                merge_base, diff, changed = review.pull_request_diff(base, head)
                self.assertEqual(merge_base, shared)
                self.assertEqual(changed, {"feature.txt"})
                self.assertIn("PR change", diff)
                self.assertNotIn("base-only change", diff)
                self.assertFalse((repo / "feature.txt").exists())
                with patch("review.MAX_DIFF_BYTES", 1), self.assertRaisesRegex(ValueError, "review limit"):
                    review.pull_request_diff(base, head)


if __name__ == "__main__":
    unittest.main()
