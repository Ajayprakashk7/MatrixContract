# Evidence trust and security

MatrixContract does **not** run tests, access GitHub, authenticate, prove that
the checkout matched a commit, verify artifact signatures, validate a workflow's
logic, or defend against a malicious workflow. It validates the records it is
given. A process able to rewrite the trusted contract, expected identity, API
response, verifier, or gate can fabricate a pass. Keep them under trusted
control; do not execute untrusted PR code in the verifier job.

For GitHub.com, collect the attempt-specific job pages using a trusted client
and an Actions-read-only token, separately from the offline checker. Never use
`pull_request_target` to execute code from an untrusted PR. A `pull_request`
workflow can itself be changed by that PR: protect workflow and contract paths
with review/rulesets or require a trusted workflow where available. This
example is not a security boundary or merge-policy enforcement service.

REST jobs describe job conclusions and recorded step conclusions, not actual
assertions or test counts. Continue-on-error and scripts that hide failures
can produce success. Do not configure required test steps or jobs to ignore
failures. Explicitly protect the gate's own execution and require its unique
check, alongside existing independent required checks; a skipped gate can
still be treated as success by GitHub.

Optional runner-label verification checks only the labels reported by GitHub
against the independently chosen contract. It does not prove a runner's OS,
CPU, image, trustworthy configuration or fresh execution. Self-hosted labels
can be manually assigned. The report never includes observed runner labels.

Same-attempt records can include jobs carried forward by GitHub; they do not
prove all jobs were newly executed. Pagination consistency checks are
structural and do not prove an atomic fetch.

API pages may contain private names, metadata and URLs. Keep pages private,
avoid uploading as public artifacts, scrub fields before bug reports, and
delete temporary files when finished. Reports show only the requested
repository/run/attempt/SHA, expected job and step names, counts, and static
failure codes, not arbitrary API fields or raw file paths. Names are escaped
in human output; JSON is ASCII-escaped. CLI usage diagnostics do not echo
invalid argument values. Input file leaves must be regular,
not symlinks or devices. Bounded reads and JSON structures mitigate accidental
resource exhaustion, not malicious OS-level activity or denial of service.

Report defects using a minimal synthetic example. Do not share tokens,
private contracts or real private job pages. No bounty or response SLA is
promised.
