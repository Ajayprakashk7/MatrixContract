"""Offline contract checking for documented GitHub Actions workflow job data."""
import datetime as dt
import json
import math
import os
import re
import stat
from collections import defaultdict

MAX_CONTRACT_BYTES = 256 * 1024
MAX_PAGES_BYTES = 32 * 1024 * 1024
MAX_PAGES = 200
MAX_JOBS = 20_000
MAX_CONTRACT_JOBS = 256
MAX_REQUIRED_STEPS = 32
MAX_REQUIRED_RUNNER_LABELS = 32
MAX_OBSERVED_RUNNER_LABELS = 128
MAX_RUNNER_LABEL_LENGTH = 128
MAX_JOB_STEPS = 1000
MAX_NAME = 512
MAX_ID = 2**63 - 1
REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,99}/[A-Za-z0-9_.-]{1,100}\Z")
SHA_RE = re.compile(r"[0-9a-f]{40}\Z")
TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})\Z")


class InvalidEvidence(Exception):
    """A static diagnostic code (never raw input or a private filename)."""


def require(condition, code):
    if not condition:
        raise InvalidEvidence(code)


def integer(value, low=1, high=MAX_ID):
    return type(value) is int and low <= value <= high


def name(value):
    return (isinstance(value, str) and 0 < len(value) <= MAX_NAME
            and bool(value.strip())
            and not any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF
                        for c in value))


def unique_json(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate-json-key")
        result[key] = value
    return result


def bounded_int(raw):
    require(len(raw) <= 20, "invalid-json-number")
    return int(raw)


def finite_float(raw):
    result = float(raw)
    require(math.isfinite(result), "invalid-json-number")
    return result


def invalid_constant(_raw):
    raise InvalidEvidence("invalid-json-number")


def read_json(path, max_bytes):
    """Read only a bounded regular file; refuse final symlinks and devices."""
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        # Avoid opening known FIFOs/devices (incl. on platforms lacking O_NONBLOCK).
        prior = os.lstat(path)
        require(stat.S_ISREG(prior.st_mode), "not-regular-file")
        require(prior.st_size <= max_bytes, "input-too-large")
        fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            require(stat.S_ISREG(before.st_mode), "not-regular-file")
            require((before.st_dev, before.st_ino) == (prior.st_dev, prior.st_ino), "input-changed")
            require(before.st_size <= max_bytes, "input-too-large")
            content = stream.read(max_bytes + 1)
            require(len(content) <= max_bytes, "input-too-large")
            after = os.fstat(stream.fileno())
            require((before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                    (after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                    and len(content) == after.st_size, "input-changed")
    except OSError as exc:
        raise InvalidEvidence("input-unreadable") from exc
    try:
        return json.loads(content.decode("utf-8"), object_pairs_hook=unique_json,
                          parse_int=bounded_int, parse_float=finite_float, parse_constant=invalid_constant)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise InvalidEvidence("invalid-json") from exc


def identity(repo, run_id, attempt, head_sha):
    require(isinstance(repo, str) and REPO_RE.fullmatch(repo)
            and repo.split("/")[1] not in (".", ".."), "invalid-repo")
    require(integer(run_id), "invalid-run-id")
    require(integer(attempt), "invalid-attempt")
    require(isinstance(head_sha, str) and SHA_RE.fullmatch(head_sha) and head_sha != "0"*40,
            "invalid-head-sha")
    return dict(repo=repo, run_id=run_id, attempt=attempt, head_sha=head_sha)


def runner_labels(value, limit, code):
    """Bounded, ASCII, case-insensitive labels; never expose observed values."""
    require(isinstance(value, list) and 0 < len(value) <= limit
            and all(isinstance(label, str) and label.isascii()
                    and 0 < len(label) <= MAX_RUNNER_LABEL_LENGTH
                    and label == label.strip() and name(label) for label in value), code)
    normalized = tuple(label.lower() for label in value)
    require(len(set(normalized)) == len(normalized), code)
    return frozenset(normalized)


def contract(data):
    require(isinstance(data, dict) and set(data) == {"schema_version", "jobs"}
            and type(data["schema_version"]) is int and data["schema_version"] == 1
            and isinstance(data["jobs"], list) and 0 < len(data["jobs"]) <= MAX_CONTRACT_JOBS,
            "invalid-contract")
    jobs = {}
    for entry in data["jobs"]:
        require(isinstance(entry, dict) and {"name", "required_steps"} <= set(entry)
                and set(entry) <= {"name", "required_steps", "required_runner_labels"}
                and name(entry["name"]) and isinstance(entry["required_steps"], list)
                and 0 < len(entry["required_steps"]) <= MAX_REQUIRED_STEPS
                and all(name(s) for s in entry["required_steps"]), "invalid-contract")
        require(entry["name"] not in jobs, "duplicate-contract-job")
        require(len(set(entry["required_steps"])) == len(entry["required_steps"]),
                "duplicate-contract-step")
        labels = (runner_labels(entry["required_runner_labels"], MAX_REQUIRED_RUNNER_LABELS,
                                "invalid-contract-runner-labels")
                  if "required_runner_labels" in entry else frozenset())
        jobs[entry["name"]] = (tuple(entry["required_steps"]), labels)
    return jobs


def collect_pages(data, expected):
    require(isinstance(data, list) and 0 < len(data) <= MAX_PAGES, "invalid-pages")
    total = None
    ids = set()
    jobs = defaultdict(list)
    expected_url = f"https://api.github.com/repos/{expected['repo']}/actions/runs/{expected['run_id']}"
    for page in data:
        require(isinstance(page, dict) and integer(page.get("total_count"), 0, MAX_JOBS)
                and isinstance(page.get("jobs"), list) and len(page["jobs"]) <= 100,
                "invalid-page")
        if total is None:
            total = page["total_count"]
        require(page["total_count"] == total, "inconsistent-total-count")
        require(page["jobs"] or (total == 0 and len(data) == 1), "empty-page")
        for job in page["jobs"]:
            require(isinstance(job, dict) and integer(job.get("id")) and name(job.get("name")),
                    "invalid-job")
            require(job["id"] not in ids, "duplicate-job-id")
            ids.add(job["id"])
            require(integer(job.get("run_id")) and job["run_id"] == expected["run_id"], "run-id-mismatch")
            require(integer(job.get("run_attempt")) and job["run_attempt"] == expected["attempt"],
                    "attempt-mismatch")
            require(job.get("head_sha") == expected["head_sha"], "head-sha-mismatch")
            url = job.get("run_url")
            require(isinstance(url, str) and url.isascii() and url.lower() == expected_url.lower(), "run-url-mismatch")
            require(name(job.get("status")) and "conclusion" in job
                    and (job["conclusion"] is None or name(job["conclusion"]))
                    and isinstance(job.get("steps"), list) and len(job["steps"]) <= MAX_JOB_STEPS,
                    "invalid-job")
            numbers = set()
            for step in job["steps"]:
                require(isinstance(step, dict) and name(step.get("name")) and integer(step.get("number"))
                        and name(step.get("status")) and "conclusion" in step
                        and (step["conclusion"] is None or name(step["conclusion"])), "invalid-step")
                require(step["number"] not in numbers, "duplicate-step-number")
                numbers.add(step["number"])
            jobs[job["name"]].append(job)
    require(len(ids) == total, "incomplete-pagination")
    return jobs, total


def timestamp(value):
    if not isinstance(value, str) or not TIME_RE.fullmatch(value):
        return None
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def has_execution_time(obj):
    start, end = timestamp(obj.get("started_at")), timestamp(obj.get("completed_at"))
    return start is not None and end is not None and start <= end


def step_within_job(step, job):
    """A successful recorded step must fall within its recorded job interval."""
    start, end = timestamp(step.get("started_at")), timestamp(step.get("completed_at"))
    job_start, job_end = timestamp(job.get("started_at")), timestamp(job.get("completed_at"))
    return (start is not None and end is not None and job_start is not None
            and job_end is not None and job_start <= start <= end <= job_end)


def inspect(contract_data, jobs_data, expected):
    required = contract(contract_data)
    jobs, total = collect_pages(jobs_data, expected)
    findings = []
    def add(code, job_name, step_name=None):
        finding = {"code": code, "job": job_name}
        if step_name is not None:
            finding["step"] = step_name
        findings.append(finding)

    for job_name, (step_names, expected_labels) in required.items():
        matches = jobs.get(job_name, [])
        if not matches:
            add("missing-job", job_name)
            continue
        if len(matches) != 1:
            add("ambiguous-job", job_name)
            continue
        job = matches[0]
        if job["status"] != "completed":
            add("job-not-completed", job_name)
            continue
        if job["conclusion"] != "success":
            add("job-not-successful", job_name)
            continue
        if not integer(job.get("runner_id")):
            add("runner-not-recorded", job_name)
            continue
        if not has_execution_time(job):
            add("job-time-not-recorded", job_name)
            continue
        if expected_labels:
            observed = job.get("labels")
            if "labels" not in job or observed is None or observed == []:
                add("runner-labels-not-recorded", job_name)
                continue
            actual_labels = runner_labels(observed, MAX_OBSERVED_RUNNER_LABELS,
                                          "invalid-runner-labels")
            if not expected_labels.issubset(actual_labels):
                add("runner-label-mismatch", job_name)
                continue
        steps = defaultdict(list)
        for step in job["steps"]:
            steps[step["name"]].append(step)
        for step_name in step_names:
            found = steps.get(step_name, [])
            if not found:
                add("missing-step", job_name, step_name)
            elif len(found) != 1:
                add("ambiguous-step", job_name, step_name)
            elif found[0]["status"] != "completed":
                add("step-not-completed", job_name, step_name)
            elif found[0]["conclusion"] != "success":
                add("step-not-successful", job_name, step_name)
            elif not has_execution_time(found[0]):
                add("step-time-not-recorded", job_name, step_name)
            elif not step_within_job(found[0], job):
                add("step-outside-job-time", job_name, step_name)
    return {"schema_version": 1, "verdict": "fail" if findings else "pass",
            "identity": expected, "required_jobs": len(required), "observed_jobs": total,
            "findings": findings}
