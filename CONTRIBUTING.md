# Contributing

1. Run `python -m unittest discover -s tests -v` before opening a PR.
2. Run `python preflight.py README.md preflight.py examples/good.json examples/good.py` — it must exit 0.
3. Keep `preflight.py` dependency-free (Python 3.9+ standard library only).
4. Every new check needs a positive and a negative test in `tests/test_preflight.py`.
5. Update `CHANGELOG.md` with a one-line entry.
