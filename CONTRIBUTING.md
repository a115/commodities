# Contributing

The most useful thing you can send is a rule we have wrong, with a link to where it is written. An [issue](https://github.com/a115/commodities/issues) is enough.

## What a change needs

Nothing reaches `main` or PyPI until every check passes on Linux and Windows, on the oldest and newest Python we support. To run them yourself:

```
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pytest src tests --doctest-modules --cov
```

They check that:

- every ruff rule passes, apart from a short list in `pyproject.toml` that gives its reasons, and every type is stated;
- the tests run every line and every branch, and treat a warning as an error;
- the examples in the README and in the code's documentation give the answers written beside them;
- the tests also pass on the built package, installed as a user would.

## What a new rule needs

1. **A source.** Link to the paragraph where the rule is written, and say which version you read.
2. **Cases worked out by hand** in `cases/`, each with its reason. Never copy an answer from the library. Include values that must be refused.
3. **Planted mistakes**, as in `tests/test_mistakes.py`. The `planted` fixture does the work. Put in each mistake that someone could easily make, and the cases must catch it.
4. **A comparison with official figures**, where any are published, as a script in `tools/` that anyone can run. A few of those figures can go in `observations/`, as published, so that a test can use them without a network. Record in `checks/` which days you compared and how each came out, and say how you chose them.

5. **No break that goes unnoticed without a reason.** Run `uv run python tools/break_it.py`. It breaks the library in over 500 small ways, one at a time, and lists any that no test notices. Write a test for it. If the break changes no answer and no refusal, add it to `checks/unnoticed_breaks.json` with the reason. We run this before every release.

If nobody publishes figures to compare with, work the answer out a second way in a test, with simpler code that shares as little as it can with the library. `test_every_set_of_times` is an example.

Name a rule after whoever wrote it, such as an exchange. Two contracts in one country can have different hours.

Settlement money is always `Decimal`. Average prices can be floats too, and are worked out exactly either way. A time always has a timezone. If a value could mean two things, refuse it.

Work settlement out exactly, with no tolerance. If published data has been rounded, deal with that where the script reads it, and say how in `CHECKS.md`.

A test needs no network. The library itself depends on nothing but Python, plus timezone data on Windows.
