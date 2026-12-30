"""Exercise the copyable gate shell with only synthetic job evidence."""
import os
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = textwrap.dedent((ROOT / "examples/github-actions.yml").read_text().split("        run: |\n", 1)[1])


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "POSIX Bash fixture")
class RecipeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text('#!/bin/sh\ncat "$FIXTURE_PAGES"\nexit "$FIXTURE_GH_EXIT"\n')
        gh.chmod(0o755)
        python = bin_dir / "python"
        # A fake value confirms that the recipe strips both auth variables
        # before invoking the offline checker. No real token is used.
        python.write_text('#!/bin/sh\nif [ "${GH_TOKEN+x}" = x ] || [ "${GITHUB_TOKEN+x}" = x ]; then exit 99; fi\nexec "$FIXTURE_PYTHON" "$@"\n')
        python.chmod(0o755)
        tools = self.root / ".ci/tools"
        tools.mkdir(parents=True)
        shutil.copytree(ROOT / "matrixcontract", tools / "matrixcontract")
        shutil.copyfile(ROOT / "examples/contract.json", self.root / ".ci/matrix-contract.json")
        self.env = dict(os.environ, PATH=str(bin_dir)+os.pathsep+os.environ["PATH"],
                        GITHUB_WORKSPACE=str(self.root), GITHUB_REPOSITORY="example/workshop",
                        GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="1", GITHUB_SHA="a"*40,
                        GH_TOKEN="SYNTHETIC_NOT_A_TOKEN", GITHUB_TOKEN="SYNTHETIC_NOT_A_TOKEN",
                        FIXTURE_PYTHON=sys.executable, FIXTURE_GH_EXIT="0")

    def invoke(self, pages, gh_exit="0"):
        env = dict(self.env, FIXTURE_PAGES=str(pages), FIXTURE_GH_EXIT=gh_exit)
        return subprocess.run(["bash", "-c", SCRIPT], cwd=self.root, env=env, capture_output=True,
                              text=True, timeout=15)

    def test_gate_accepts_complete_success_without_token(self):
        result = self.invoke(ROOT / "examples/pages-pass.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)

    def test_gate_ignores_checkout_and_pythonpath_shadowing(self):
        # The trusted vendored package must win, not a workspace module.
        (self.root / "matrixcontract.py").write_text("raise SystemExit(77)\n")
        self.env["PYTHONPATH"] = str(self.root)
        result = self.invoke(ROOT / "examples/pages-pass.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)

    def test_gate_rejects_false_green(self):
        result = self.invoke(ROOT / "examples/pages-false-green.json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("FAIL", result.stdout)

    def test_gate_runner_label_contract_passes_correct_binding(self):
        shutil.copyfile(ROOT / "examples/runner-label-contract.json", self.root / ".ci/matrix-contract.json")
        result = self.invoke(ROOT / "examples/pages-runner-labels-pass.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)

    def test_gate_runner_label_contract_rejects_wrong_platform(self):
        shutil.copyfile(ROOT / "examples/runner-label-contract.json", self.root / ".ci/matrix-contract.json")
        result = self.invoke(ROOT / "examples/pages-wrong-runner.json")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("runner-label-mismatch", result.stdout)

    def test_shipped_ci_contract_matches_workflow_job_labels(self):
        # The public workflow uses explicit displayed names and runner labels.
        shutil.copyfile(ROOT / "examples/ci-contract.json", self.root / ".ci/matrix-contract.json")
        pages = json.loads((ROOT / "examples/pages-runner-labels-pass.json").read_text())
        for page in pages:
            for job in page["jobs"]:
                job["name"] = "Test " + job["labels"][0]
        evidence = self.root / "ci-pages.json"
        evidence.write_text(json.dumps(pages))
        result = self.invoke(evidence)
        self.assertEqual(result.returncode, 0, result.stderr)
        pages[1]["jobs"][0]["labels"] = ["ubuntu-latest"]
        evidence.write_text(json.dumps(pages))
        result = self.invoke(evidence)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("runner-label-mismatch", result.stdout)

    def test_gate_rejects_api_error_even_with_valid_body(self):
        result = self.invoke(ROOT / "examples/pages-pass.json", gh_exit="9")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("PASS", result.stdout)

    def test_gate_rejects_oversized_response(self):
        pages = self.root / "oversized.json"
        with pages.open("wb") as f:
            f.truncate(32*1024*1024 + 2)
        result = self.invoke(pages)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
