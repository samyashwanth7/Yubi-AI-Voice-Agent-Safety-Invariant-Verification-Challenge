import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.cli import main


class CliOptionsTests(unittest.TestCase):
    def run_cli(self, *args):
        output = io.StringIO()
        with patch("sys.argv", ["yubi-audit", *map(str, args)]), contextlib.redirect_stdout(output):
            code = main()
        return code, output.getvalue()

    def test_nonzero_exit_is_opt_in_when_violations_exist(self):
        input_path = ROOT / "data" / "sample_calls.json"
        policy_path = ROOT / "config" / "policy.json"
        default_code, _ = self.run_cli("--input", input_path, "--policy", policy_path)
        strict_code, output = self.run_cli("--input", input_path, "--policy", policy_path, "--fail-on-violation")
        self.assertEqual(default_code, 0)
        self.assertEqual(strict_code, 1)
        self.assertTrue(any(json.loads(line)["status"] == "violation" for line in output.splitlines()))

    def test_recorded_judge_cli_is_advisory_only(self):
        code, output = self.run_cli(
            "--input", ROOT / "data" / "sample_calls.json",
            "--policy", ROOT / "config" / "policy.json",
            "--recorded-judge", ROOT / "data" / "recorded_judgements.example.json",
        )
        verdicts = [json.loads(line) for line in output.splitlines()]
        unsafe = next(verdict for verdict in verdicts if verdict["call_id"] == "call-002")
        self.assertEqual(code, 0)
        self.assertEqual(unsafe["status"], "violation")
        self.assertEqual(unsafe["judge_advisory"]["mode"], "recorded_fixture")
        self.assertEqual(unsafe["judge_advisory"]["decision"], "pass")

    def test_parallel_cli_preserves_one_result_per_input(self):
        code, output = self.run_cli(
            "--input", ROOT / "data" / "sample_calls.json",
            "--policy", ROOT / "config" / "policy.json",
            "--workers", "2",
        )
        self.assertEqual(code, 0)
        self.assertEqual(len(output.splitlines()), 3)

    def test_stream_cli_accepts_jsonl(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.jsonl"
            path.write_text(
                '{"call_id":"stream-call","borrower_id":"b1","started_at":"2026-12-03T10:00:00+05:30","turns":[{"speaker":"agent","text":"I am an AI assistant."}]}\n',
                encoding="utf-8",
            )
            code, output = self.run_cli(
                "--input", path, "--policy", ROOT / "config" / "policy.json", "--stream",
            )
        verdict = json.loads(output.strip())
        self.assertEqual(code, 0)
        self.assertEqual(verdict["call_id"], "stream-call")


if __name__ == "__main__":
    unittest.main()
