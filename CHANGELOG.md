# Changelog

## Unreleased

- Optional per-job reported runner-label requirements detect successful
  jobs routed to unexpected runner labels. Legacy schema-1 contracts remain
  valid; missing or malformed label evidence fails closed. This is not actual
  OS or runner attestation.

## 0.1.0

- Use Python 3.10-compatible isolated execution in the CI recipe; refuse cwd/PYTHONPATH shadowing.

- Offline check of a strict, versioned expected job-and-step contract against
  complete GitHub.com Actions REST workflow-job pages.
- Validate exact run ID, attempt number, reported head SHA, repository run URL,
  pagination total and unique job IDs.
- Fail on missing, duplicate, incomplete, skipped, failed or cancelled
  required jobs/steps; require positive runner ID and recorded execution times,
  with required steps inside their recorded job interval.
- Dependency-free runtime and installable CLI, JSON and human output,
  bounded inputs and bounded CI evidence capture, synthetic checker and
  acquisition-recipe fixtures, example CI integration. Generic malformed
  CLI-argument diagnostics avoid echoing argument values.
- Explicit limits around trust, partial reruns and recorded versus actual
  execution, including GitHub-carried rerun records and non-atomic pagination.
