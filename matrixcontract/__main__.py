"""MatrixContract command line interface."""
import argparse
import json
import sys

from . import __version__
from .checker import (InvalidEvidence, MAX_CONTRACT_BYTES, MAX_PAGES_BYTES,
                      identity, inspect, read_json)


class PrivateArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default message can include an untrusted argument value.
        self.print_usage(sys.stderr)
        self.exit(2, "MatrixContract: invalid command arguments; use --help.\n")


def main(argv=None):
    parser = PrivateArgumentParser(prog="matrixcontract", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="Compare a trusted contract with complete job pages.")
    check.add_argument("--contract", required=True)
    check.add_argument("--pages", required=True, help="Array of REST response pages (gh api --paginate --slurp).")
    check.add_argument("--repo", required=True, help="Expected GitHub.com OWNER/REPO.")
    check.add_argument("--run-id", type=int, required=True)
    check.add_argument("--attempt", type=int, required=True)
    check.add_argument("--head-sha", required=True)
    check.add_argument("--json", action="store_true", help="Emit versioned JSON.")
    args = parser.parse_args(argv)
    try:
        expected = identity(args.repo, args.run_id, args.attempt, args.head_sha)
        report = inspect(read_json(args.contract, MAX_CONTRACT_BYTES),
                         read_json(args.pages, MAX_PAGES_BYTES), expected)
    except InvalidEvidence as exc:
        report = {"schema_version": 1, "verdict": "invalid", "findings": [{"code": str(exc)}]}
    except (RecursionError, UnicodeError):
        report = {"schema_version": 1, "verdict": "invalid", "findings": [{"code": "invalid-evidence"}]}
    if args.json:
        print(json.dumps(report, ensure_ascii=True, separators=(",", ":"), sort_keys=True))
    else:
        print("MatrixContract:", report["verdict"].upper())
        for finding in report["findings"]:
            detail = ""
            if "job" in finding:
                detail += " job=" + ascii(finding["job"])
            if "step" in finding:
                detail += " step=" + ascii(finding["step"])
            print(" - " + finding["code"] + detail)
        if report["verdict"] == "pass":
            print(f" {report['required_jobs']} required jobs have recorded successful required steps.")
            print(" This is not proof of test correctness or trusted code execution.")
    return {"pass": 0, "fail": 1, "invalid": 2}[report["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())
