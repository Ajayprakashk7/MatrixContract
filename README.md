# MatrixContract

A green CI summary does not prove every expected matrix leg and test step ran.
MatrixContract checks **actual GitHub Actions job evidence** against an explicit
list of required jobs and critical steps. It is a small, offline Python CLI
with no runtime dependencies, no API credentials, and no network requests.

## Why this exists

In [GitHub Community discussion #211624](https://github.com/orgs/community/discussions/211624),
a matrix leg was cancelled without a runner while the aggregate gate reported
success. The [public workflow run](https://github.com/stats-forge/github-stats-forge/actions/runs/40772040230)
and attempt-specific [Jobs REST endpoint](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt)
independently showed a cancelled macOS leg with no recorded steps, and a
successful aggregate gate. MatrixContract detected that cancelled leg using
a four-job contract. The example files in this repository are original
synthetic data, not copies of anyone's job records.

GitHub [documents](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-jobs-with-conditions)
that skipped jobs can satisfy required checks. Additional context:
[actions/runner #2566](https://github.com/actions/runner/issues/2566).

A particularly close solution is [check-needs](https://github.com/marcalexiei/github-actions/tree/main/check-needs)
from the reporter of #211624. It reads the workflow and the Actions job records,
checks dynamically named matrix legs against the gate's `needs`, and handles
carried-forward rerun jobs. Its [implementation](https://github.com/marcalexiei/github-actions/blob/main/check-needs/check.jq) and
[tests](https://github.com/marcalexiei/github-actions/blob/main/check-needs/check.test.ts) show this workflow-aware approach. MatrixContract is complementary: it uses
an independent exact expected job list and required named step records rather
than inferring the required set from workflow patterns, and can inspect a
saved response offline. Use check-needs when you want a workflow-driven
aggregator; use MatrixContract when an explicit execution-evidence contract
is the appropriate additional control.

Other related tools: [alls-green](https://github.com/re-actors/alls-green)
checks the workflow's aggregated dependency results;
[wait-for-status-checks](https://github.com/poseidon/wait-for-status-checks) waits
for triggered checks (and accepts skips); [merge-gatekeeper](https://github.com/upsidr/merge-gatekeeper)
aggregates check/commit statuses; [actionlint](https://github.com/rhysd/actionlint)
and [arbitre](https://arbitre.jdx.dev/checks) analyze workflow definitions.
MatrixContract instead requires individually named jobs, individually named
critical steps and the exact reported repository/run/attempt/head identity.
This is complementary to those tools, not a universal replacement.

## Install

Python 3.10 or newer. From a reviewed copy of this repository:

```sh
python -m venv .venv
# macOS or Linux:
.venv/bin/python -m pip install --no-deps .
.venv/bin/matrixcontract --version
# Windows PowerShell:
# .venv\Scripts\python.exe -m pip install --no-deps .
# .venv\Scripts\matrixcontract.exe --version
```

A source installation may fetch the setuptools **build** dependency.
A built wheel installs without build or runtime dependencies. No package
registry publication is assumed. From source without installing, run
`python -m matrixcontract` from the repository root.

## Try the synthetic demonstration

Run from this repository's root. One valid case and a deliberately false-green
case use the same exact context:

```sh
python -m matrixcontract check --contract examples/contract.json \
  --pages examples/pages-pass.json --repo example/workshop --run-id 123 \
  --attempt 1 --head-sha aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa

python -m matrixcontract check --contract examples/contract.json \
  --pages examples/pages-false-green.json --repo example/workshop --run-id 123 \
  --attempt 1 --head-sha aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
```

Expected outcomes: exit 0 for the first, exit 1 for the second despite the
additional successful "CI OK" job.

## 1. Write the trusted execution contract

```json
{
  "schema_version": 1,
  "jobs": [
    {"name": "Test linux", "required_steps": ["Run tests"]},
    {"name": "Test macos", "required_steps": ["Run tests", "Check coverage"]}
  ]
}
```

Use *actual displayed job names* (prefer explicit unique workflow job names)
and *actual recorded step names*. Names are case-sensitive. Every job needs
at least one critical step. Each required job and required step must appear
exactly once, have status completed, conclusion success, and recorded start
and end times. Required step times must fall within the recorded job interval.
Each required job needs a positive runner ID. Only explicitly
listed jobs and steps are required: a missing unlisted job or failed unlisted
step is not itself a MatrixContract violation. This allows optional jobs, but
list every job and critical step that matters to your release.

For matrix jobs whose runner selection matters, optionally add
`"required_runner_labels": ["macos-latest"]` to that job in schema version 1.
All expected labels must appear in that job's recorded REST `labels` list.
This catches an otherwise-successful job called “Test macos” that actually
requests an Ubuntu runner label. The old schema without this optional field
keeps its original behavior. Labels are matched case-insensitively using
bounded ASCII names; extra valid observed labels are permitted, but missing,
empty, malformed or duplicate labels cannot satisfy the requirement. See
[GitHub's runner selection docs](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job)
and the [Jobs REST response](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt).

Try the original synthetic runner-label example:

```sh
python -m matrixcontract check --contract examples/runner-label-contract.json \
  --pages examples/pages-runner-labels-pass.json --repo example/workshop --run-id 123 \
  --attempt 1 --head-sha aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
python -m matrixcontract check --contract examples/runner-label-contract.json \
  --pages examples/pages-wrong-runner.json --repo example/workshop --run-id 123 \
  --attempt 1 --head-sha aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
```

The first exits 0. The second exits 1 with `runner-label-mismatch`, even though
both recorded jobs and required steps succeeded. When expected labels are
configured, missing/null/empty labels produce `runner-labels-not-recorded`
(exit 1); malformed or duplicate evidence produces `invalid-runner-labels`
(exit 2). This checks **reported runner selection labels**, not the actual
machine OS, CPU, image, runtime version, or fresh execution. In particular
[GitHub does not validate the actual OS/architecture of manually assigned self-hosted labels](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/apply-labels).
Use separate trusted execution assertions when that distinction matters.

The contract must be independently set by a trusted maintainer, not inferred
from the observed jobs. Otherwise a missing job would never be detected.

## 2. Collect the exact run attempt

MatrixContract supports GitHub.com only and reads a local JSON array of all
REST response pages. Use a recent GitHub CLI with `api --paginate --slurp`.
For a public run an authenticated CLI is optional if another trusted HTTP
client collects every page; private collection needs Actions read permission.
The checker itself never sees a token or makes a request.

For an already-known run, supply the owner/repo, run ID, **specific** attempt
number, and expected full 40-character lowercase **reported** head SHA.
Example using environment variables filled from a trusted deployment or
workflow context:

```sh
# Run in Bash.
set -euo pipefail
umask 077
pages="$(mktemp)"
trap 'rm -f -- "$pages"' EXIT
gh api --hostname github.com --paginate --slurp \
  "repos/$REPO/actions/runs/$RUN_ID/attempts/$ATTEMPT/jobs?per_page=100" \
  | head -c 33554433 > "$pages"
matrixcontract check --contract /trusted/path/contract.json --pages "$pages" \
  --repo "$REPO" --run-id "$RUN_ID" --attempt "$ATTEMPT" --head-sha "$HEAD_SHA"
```

Use the documented [attempt-specific endpoint](https://docs.github.com/en/rest/actions/workflow-jobs#list-jobs-for-a-workflow-run-attempt),
not a mixed-history listing or search. Every job record (even unrequired
jobs) must carry the expected run ID, run attempt, head SHA, and canonical
GitHub.com run URL. All pages must agree on total count, and unique job IDs
must exactly match that total. Structural inconsistencies or truncation
detected by these checks fail closed. REST pagination is not an atomic
snapshot; same-count changes can evade these checks, and saved pages are
not signed. Capture after the required jobs have finished. If necessary,
collect again from scratch after they are done.

Deliberately **do not manually combine attempts**. A partial rerun with
missing required records fails. GitHub may carry earlier successful jobs
forward into a later attempt; if the API labels those records with the
requested attempt, MatrixContract treats them as evidence for that reported
attempt, not proof of fresh execution. Rerun all jobs when fresh execution
of every required job is needed.

For a push workflow, bind the expected SHA to the known triggering commit
(`GITHUB_SHA`). In a pull-request workflow the API reports the PR head SHA,
which differs from the synthetic merge SHA in `GITHUB_SHA`; use explicitly
trusted `github.event.pull_request.head.sha` if available, and fail closed if
absent. This binds the *reported workflow association*, not the checkout or
test bytes. [GitHub event SHA documentation](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request).

## 3. Enforce it in CI

[Example workflow](examples/github-actions.yml) and [matching trusted contract](examples/ci-contract.json)
show two matrix legs and a read-only verifying job. Vendor the reviewed
package directory into `.ci/tools/matrixcontract/` and the contract into
`.ci/matrix-contract.json`; adapt the producer test command to your project.
Run the gate after all named jobs with `if: always()`; do not skip it based on
the matrix aggregate. Protect the workflow, verifier and contract from
unauthorized changes, then configure the stable unique verifier check as
required where appropriate. Do not remove independent required checks.
A GitHub platform failure or a skipped gate can still bypass a poorly
configured branch rule; the CLI does not change branch protection.

The example is for trusted pushes to main, not a complete pull-request
security setup. For PR use, run the gate's code and contract from a reviewer-
controlled source (e.g. protected base commit or trusted required workflow)
rather than the PR's tree, use PR head SHA as above, and ensure workflow
changes require review. Never use this to run untrusted code in
`pull_request_target`, expose secrets, or grant write permissions.

## Exit codes and reports

- **0 (pass):** the listed jobs have successful recorded required steps in the
  supplied structurally complete pages. This is not proof of fresh execution,
  test correctness or an atomic snapshot.
- **1 (fail):** required evidence is missing, ambiguous, unsuccessful,
  incomplete, or lacks recorded execution time/runner.
- **2 (invalid):** malformed/unsupported inputs, identity mismatch, incomplete
  pagination, duplicate IDs, unreadable files, or defensive limit hit.
  Invalid must never be treated as success.

Use `--json` for schema version 1: verdict, expected identity (when valid),
required/observed counts and static finding codes plus affected **expected**
job/step names. CLI argument usage errors use a generic diagnostic on stderr
and exit 2, without echoing raw argument values. The JSON
report is deterministic for the same inputs.

## Constraints and limits

Inputs are UTF-8 JSON regular files. Contract limit 256 KiB, pages limit 32 MiB,
up to 200 pages (100 jobs each), 20,000 jobs, 256 required jobs and 32 required
steps per job, 1000 recorded steps per job, 512 characters per job/step name. Optional runner-label contracts permit 32
expected and 128 observed labels, at most 128 ASCII characters each, no
leading/trailing whitespace, controls or case-insensitive duplicates.
Malformed, duplicate-key, unsupported or oversized evidence fails closed.
The checker does not execute scripts, query endpoints, analyze workflow YAML,
parse dynamic matrices, inspect test assertions, verify a checkout or prove
artifact provenance. A successful step can conceal zero tests or
`continue-on-error`. Only trusted evidence and test definitions are useful;
see [SECURITY.md](SECURITY.md).

## Develop and verify

```sh
python -m unittest discover -s tests -v
```

The CI recipe is tested against synthetic responses, including failed collection and
oversize input. The checker also passed a public four-job successful TreeCustody
run and flagged the cancelled required leg in the public false-green example.
These checks do not certify every possible workflow or timestamp behavior.

The initial code is independently reviewable and intended for narrow use.
See [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), and [MIT license](LICENSE).
No claims of popularity, adoption or universal novelty.
