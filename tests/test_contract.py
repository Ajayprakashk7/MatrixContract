import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40
REPO = "example/workshop"
RUN = 123
ATTEMPT = 1
TIME = "2026-01-01T00:00:00Z"
END = "2026-01-01T00:01:00Z"
A = "Test linux"
B = "Test macos"
STEP = "Run tests"

def step(name=STEP, number=2, status="completed", conclusion="success"):
    return dict(name=name, number=number, status=status, conclusion=conclusion,
                started_at=TIME, completed_at=END)

def job(i, name, conclusion="success", status="completed", steps=None, **kwargs):
    out = dict(id=i, run_id=RUN, run_attempt=ATTEMPT, head_sha=SHA,
               run_url=f"https://api.github.com/repos/{REPO}/actions/runs/{RUN}",
               name=name, conclusion=conclusion, status=status,
               runner_id=99, started_at=TIME, completed_at=END,
               steps=[step()] if steps is None else steps)
    out.update(kwargs)
    return out

def page(jobs, count=None):
    return dict(total_count=len(jobs) if count is None else count, jobs=jobs)

class Cases(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = dict(schema_version=1, jobs=[
            dict(name=A, required_steps=[STEP]), dict(name=B, required_steps=[STEP])])
        self.pages = [page([job(1, A), job(2, B)])]

    def runcheck(self, *, code, finding=None, pages=None, policy=None):
        self.contract_path = self.root / "contract.json"
        self.pages_path = self.root / "pages.json"
        self.contract_path.write_text(json.dumps(self.policy if policy is None else policy))
        self.pages_path.write_text(json.dumps(self.pages if pages is None else pages))
        p = self.cli()
        self.assertEqual(p.returncode, code, (p.stdout, p.stderr))
        if finding:
            self.assertIn(finding, p.stdout)
        result = json.loads(p.stdout)
        self.assertEqual(result["verdict"], {0: "pass", 1: "fail", 2: "invalid"}[code])
        return result

    def cli(self):
        return subprocess.run([sys.executable, "-m", "matrixcontract", "check", "--contract",
                            str(self.root/"contract.json"), "--pages", str(self.root/"pages.json"),
                            "--repo", REPO, "--run-id", str(RUN), "--attempt", str(ATTEMPT),
                            "--head-sha", SHA, "--json"], cwd=ROOT, capture_output=True, text=True, timeout=10)

    def test_good_matrix(self):
        self.runcheck(code=0)

    def test_required_runner_labels_catch_wrong_matrix_platform(self):
        self.policy["jobs"][0]["required_runner_labels"] = ["ubuntu-latest"]
        self.policy["jobs"][1]["required_runner_labels"] = ["macos-latest"]
        # Both named legs and their required steps succeeded, but both requested Linux.
        for j in self.pages[0]["jobs"]:
            j["labels"] = ["ubuntu-latest"]
        result = self.runcheck(code=1, finding="runner-label-mismatch")
        self.assertEqual(result["findings"], [{"code": "runner-label-mismatch", "job": B}])

    def test_runner_labels_do_not_resolve_duplicate_job_names(self):
        self.policy["jobs"][1]["required_runner_labels"] = ["macos-latest"]
        self.pages = [page([job(1, A), job(2, B, labels=["macos-latest"]),
                            job(3, B, labels=["ubuntu-latest"])])]
        self.runcheck(code=1, finding="ambiguous-job")

    def test_runner_label_mismatch_does_not_expose_observed_label(self):
        self.policy["jobs"][1]["required_runner_labels"] = ["macos-latest"]
        self.pages[0]["jobs"][1]["labels"] = ["SYNTHETIC_PRIVATE_RUNNER_POOL"]
        result = self.runcheck(code=1, finding="runner-label-mismatch")
        self.assertNotIn("SYNTHETIC_PRIVATE_RUNNER_POOL", json.dumps(result))

    def test_required_runner_labels_match_case_insensitively_with_extra_labels(self):
        self.policy["jobs"][1]["required_runner_labels"] = ["Self-Hosted", "macOS", "ARM64"]
        self.pages[0]["jobs"][1]["labels"] = ["SELF-HOSTED", "macos", "arm64", "PRIVATE_SYNTHETIC_POOL"]
        result = self.runcheck(code=0)
        self.assertNotIn("PRIVATE_SYNTHETIC_POOL", json.dumps(result))

    def test_required_runner_labels_missing_or_empty(self):
        self.policy["jobs"][1]["required_runner_labels"] = ["macos-latest"]
        self.runcheck(code=1, finding="runner-labels-not-recorded")
        self.pages[0]["jobs"][1]["labels"] = []
        self.runcheck(code=1, finding="runner-labels-not-recorded")

    def test_invalid_required_runner_label_lists(self):
        for labels in [[], "macos-latest", ["linux", "LINUX"], ["x"*129], ["macos\n"], ["x"]*33, [True], ["K"]]:
            with self.subTest(labels=labels):
                self.policy["jobs"][1]["required_runner_labels"] = labels
                self.runcheck(code=2, finding="invalid-contract-runner-labels")

    def test_malformed_observed_runner_labels_for_required_job(self):
        self.policy["jobs"][1]["required_runner_labels"] = ["macos-latest"]
        for labels in ["macos-latest", [None], ["macos-latest", "MACOS-LATEST"], ["x"*129], ["x"]*129, ["SYNTHETIC_PRIVATE\n"]]:
            with self.subTest(labels=labels):
                self.pages[0]["jobs"][1]["labels"] = labels
                result = self.runcheck(code=2, finding="invalid-runner-labels")
                self.assertNotIn("SYNTHETIC_PRIVATE", json.dumps(result))

    def test_legacy_contract_without_runner_labels_unchanged(self):
        self.pages[0]["jobs"][1]["labels"] = ["ubuntu-latest"]
        self.runcheck(code=0)

    def test_aggregate_false_success(self):
        self.pages[0]["jobs"][1].update(conclusion="cancelled", steps=[], runner_id=0)
        self.pages[0]["jobs"].append(job(3, "CI OK"))
        self.pages[0]["total_count"] = 3
        self.runcheck(code=1, finding="job-not-successful")

    def test_job_skipped(self):
        self.pages[0]["jobs"][1]["conclusion"] = "skipped"
        self.runcheck(code=1, finding="job-not-successful")

    def test_job_missing(self):
        self.pages = [page([job(1, A), job(3, "CI OK")])]
        self.runcheck(code=1, finding="missing-job")

    def test_job_case_mismatch(self):
        self.pages[0]["jobs"][1]["name"] = B.upper()
        self.runcheck(code=1, finding="missing-job")

    def test_required_job_duplicate_name(self):
        self.pages = [page([job(1, A), job(2, B), job(3, B)])]
        self.runcheck(code=1, finding="ambiguous-job")

    def test_job_started_not_completed(self):
        self.pages[0]["jobs"][1]["status"] = "in_progress"
        self.runcheck(code=1, finding="job-not-completed")

    def test_job_success_with_zero_steps(self):
        self.pages[0]["jobs"][1]["steps"] = []
        self.runcheck(code=1, finding="missing-step")

    def test_job_success_without_runner(self):
        self.pages[0]["jobs"][1]["runner_id"] = 0
        self.runcheck(code=1, finding="runner-not-recorded")

    def test_job_success_but_test_step_skipped(self):
        self.pages[0]["jobs"][1]["steps"][0]["conclusion"] = "skipped"
        self.runcheck(code=1, finding="step-not-successful")

    def test_test_step_missing(self):
        self.pages[0]["jobs"][1]["steps"] = [step(name="Setup")]
        self.runcheck(code=1, finding="missing-step")

    def test_duplicate_critical_step(self):
        self.pages[0]["jobs"][1]["steps"].append(step(number=3))
        self.runcheck(code=1, finding="ambiguous-step")

    def test_step_in_progress(self):
        self.pages[0]["jobs"][1]["steps"][0]["status"] = "in_progress"
        self.runcheck(code=1, finding="step-not-completed")

    def test_step_no_execution_timestamps(self):
        self.pages[0]["jobs"][1]["steps"][0]["started_at"] = None
        self.runcheck(code=1, finding="step-time-not-recorded")

    def test_required_job_time_reversed(self):
        self.pages[0]["jobs"][1]["started_at"] = END
        self.pages[0]["jobs"][1]["completed_at"] = TIME
        self.runcheck(code=1, finding="job-time-not-recorded")

    def test_required_step_before_job_interval(self):
        self.pages[0]["jobs"][1]["steps"][0]["started_at"] = "2025-12-31T23:59:59Z"
        self.runcheck(code=1, finding="step-outside-job-time")

    def test_required_step_after_job_interval(self):
        self.pages[0]["jobs"][1]["steps"][0]["completed_at"] = "2026-01-01T00:01:01Z"
        self.runcheck(code=1, finding="step-outside-job-time")

    def test_invalid_cli_argument_does_not_echo_value(self):
        p = subprocess.run([sys.executable, "-m", "matrixcontract", "check", "--run-id",
                            "SECRET_SYNTHETIC_VALUE"], cwd=ROOT, capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 2)
        self.assertNotIn("SECRET_SYNTHETIC_VALUE", p.stderr)

    def test_other_gate_in_progress_is_not_required(self):
        self.pages = [page([job(1, A), job(2, B), job(3, "CI OK", status="in_progress",
                                                     conclusion=None, steps=[])])]
        self.runcheck(code=0)

    def test_two_pagination_pages(self):
        self.pages = [page([job(1, A)], 2), page([job(2, B)], 2)]
        self.runcheck(code=0)

    def test_truncated_pages_invalid(self):
        self.pages = [page([job(1, A)], 2)]
        self.runcheck(code=2, finding="incomplete-pagination")

    def test_changed_total_count_invalid(self):
        self.pages = [page([job(1, A)], 2), page([job(2, B)], 3)]
        self.runcheck(code=2, finding="inconsistent-total-count")

    def test_duplicate_job_id_invalid(self):
        self.pages = [page([job(1, A)], 2), page([job(1, B)], 2)]
        self.runcheck(code=2, finding="duplicate-job-id")

    def test_mixed_attempt_invalid(self):
        self.pages[0]["jobs"][1]["run_attempt"] = 2
        self.runcheck(code=2, finding="attempt-mismatch")

    def test_wrong_sha_invalid(self):
        self.pages[0]["jobs"][1]["head_sha"] = "b"*40
        self.runcheck(code=2, finding="head-sha-mismatch")

    def test_wrong_run_id_invalid(self):
        self.pages[0]["jobs"][1]["run_id"] = RUN+1
        self.runcheck(code=2, finding="run-id-mismatch")

    def test_wrong_repo_invalid(self):
        self.pages[0]["jobs"][1]["run_url"] = f"https://api.github.com/repos/other/repository/actions/runs/{RUN}"
        self.runcheck(code=2, finding="run-url-mismatch")

    def test_missing_attempt_metadata_invalid(self):
        del self.pages[0]["jobs"][1]["run_attempt"]
        self.runcheck(code=2, finding="attempt-mismatch")

    def test_no_pages_invalid(self):
        self.runcheck(code=2, finding="invalid-pages", pages=[])

    def test_empty_contract_invalid(self):
        self.runcheck(code=2, finding="invalid-contract", policy=dict(schema_version=1, jobs=[]))

    def test_duplicate_contract_job_invalid(self):
        self.policy["jobs"].append(copy.deepcopy(self.policy["jobs"][0]))
        self.runcheck(code=2, finding="duplicate-contract-job")

    def test_contract_step_list_required(self):
        self.policy["jobs"][0]["required_steps"] = []
        self.runcheck(code=2, finding="invalid-contract")

    def test_contract_unknown_key_invalid(self):
        self.policy["ignore_failures"] = True
        self.runcheck(code=2, finding="invalid-contract")

    def test_boolean_run_id_invalid(self):
        self.pages[0]["jobs"][1]["run_id"] = True
        self.runcheck(code=2, finding="run-id-mismatch")

    def test_duplicate_step_number_invalid(self):
        self.pages[0]["jobs"][1]["steps"].append(step(name="Setup"))
        self.runcheck(code=2, finding="duplicate-step-number")

    def test_report_does_not_print_unrelated_api_metadata(self):
        hidden = "SENSITIVE_RUNNER_METADATA"
        self.pages[0]["jobs"][1]["runner_name"] = hidden
        report = self.runcheck(code=0)
        self.assertNotIn(hidden, json.dumps(report))

    def test_non_ascii_repo_url_invalid(self):
        # Unicode Kelvin-sign lowercases to ASCII k: never accept as same source URL.
        self.pages[0]["jobs"][1]["run_url"] = f"https://api.github.com/repos/{REPO}/actions/runs/{RUN}"
        self.pages[0]["jobs"][1]["run_url"] = self.pages[0]["jobs"][1]["run_url"].replace("workshop", "worKshop")
        self.runcheck(code=2, finding="run-url-mismatch")

    def test_duplicate_contract_step_invalid(self):
        self.policy["jobs"][0]["required_steps"].append(STEP)
        self.runcheck(code=2, finding="duplicate-contract-step")

    def test_oversized_input_invalid(self):
        (self.root / "contract.json").write_text(json.dumps(self.policy))
        with (self.root / "pages.json").open("wb") as f:
            f.truncate(32*1024*1024 + 1)
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn("input-too-large", p.stdout)

    def test_symlink_input_rejected(self):
        (self.root / "contract.json").write_text(json.dumps(self.policy))
        target = self.root / "target.json"
        target.write_text(json.dumps(self.pages))
        try:
            (self.root / "pages.json").symlink_to(target)
        except (NotImplementedError, OSError):
            self.skipTest("symlink unavailable")
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn("not-regular-file", p.stdout)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO unavailable")
    def test_fifo_input_rejected_without_block(self):
        (self.root / "contract.json").write_text(json.dumps(self.policy))
        os.mkfifo(self.root / "pages.json")
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn("not-regular-file", p.stdout)

    def test_nonstandard_json_invalid(self):
        (self.root / "contract.json").write_text(json.dumps(self.policy))
        (self.root / "pages.json").write_text('[NaN]')
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn("invalid-json-number", p.stdout)

    def test_invalid_utf8_is_sanitized(self):
        (self.root / "contract.json").write_text(json.dumps(self.policy))
        (self.root / "pages.json").write_bytes(bytes([255, 254]))
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn("invalid-json", p.stdout)
        self.assertNotIn(str(self.root), p.stdout+p.stderr)

    def test_zero_pages_total_is_explicit_missing(self):
        self.runcheck(code=1, finding="missing-job", pages=[page([])])

    def test_partial_rerun_cannot_borrow_prior_success(self):
        # A current attempt includes only one of two required jobs.
        a = job(1, A)
        a["run_attempt"] = 2
        self.pages = [page([a])]
        (self.root / "contract.json").write_text(json.dumps(self.policy))
        (self.root / "pages.json").write_text(json.dumps(self.pages))
        p = subprocess.run([sys.executable, "-m", "matrixcontract", "check",
                            "--contract", str(self.root/"contract.json"),
                            "--pages", str(self.root/"pages.json"), "--repo", REPO,
                            "--run-id", str(RUN), "--attempt", "2", "--head-sha", SHA,
                            "--json"], cwd=ROOT, capture_output=True, text=True, timeout=10)
        self.assertEqual(p.returncode, 1, p.stdout+p.stderr)
        self.assertIn("missing-job", p.stdout)

    def test_malformed_json_duplicate_keys(self):
        (self.root / "contract.json").write_text('{"schema_version":1,"schema_version":1,"jobs":[]}')
        (self.root / "pages.json").write_text(json.dumps(self.pages))
        p = self.cli()
        self.assertEqual(p.returncode, 2)
        self.assertIn("duplicate-json-key", p.stdout)
        self.assertNotIn(str(self.root), p.stdout + p.stderr)

if __name__ == "__main__":
    unittest.main()
