# Contributing

Reproduce failures using synthetic contract and REST page fixtures. Do not
post private workflow data, tokens or private runner names. Include the
MatrixContract version, Python version, OS, expected exit code and observed
result. Before a PR:

    python -m unittest discover -s tests -v

Keep the runtime dependency-free, preserve fail-closed semantics, and cover
new behavior with regression tests. Describe any contract or JSON output
changes and compatibility concerns. New forge support or relaxed rerun policy
needs a design discussion before implementation. Contributions welcome; no
expectation that every feature will be accepted.
