# Changelog

## 0.1.0

- Offline check of a strict, versioned expected job-and-step contract against
  complete GitHub.com Actions REST workflow-job pages.
- Validate exact run ID, attempt number, reported head SHA, repository run URL,
  pagination total and unique job IDs.
- Fail on missing, duplicate, incomplete, skipped, failed or cancelled
  required jobs/steps; require positive runner ID and recorded execution times.
- Dependency-free runtime and installable CLI, JSON and human output,
  bounded inputs, synthetic fixtures, example CI integration.
- Explicit limits around trust, partial reruns and recorded versus actual
  execution.
