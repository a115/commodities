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

   The script works out for itself which days, months or prices it should compare, from the dates it was given, never from what it happened to download. Then it fails if one is missing, if one comes twice, if it compared nothing, or if one differs. The only ones it may leave out are listed in the script, each with its reason, and it reports them. Where a source changes a figure it has already published, the script says so apart from any difference in ours, so that a correction is never taken for a mistake in the library, nor the other way round. The script has tests too, in `tests/test_checkers.py`, with made-up downloads, that show it fails in each of those ways. `tools/complete.py` does the comparing. Where a source revises past figures, record our own answer for each in `checks/`, with a hash of the inputs we read, so that a later difference shows what changed: our answer, their figure or the inputs.

5. **No break that goes unnoticed without a reason.** Run `uv run python tools/break_it.py`. It breaks the library in over 800 small ways, one at a time, and lists any that no test notices. Write a test for it. While you work, give it the part you changed: `uv run python tools/break_it.py src/commodities/gas`. If the break changes no answer and no refusal, add it to `checks/unnoticed_breaks.json` with the reason. A reason from algebra must hold for the types too: dividing a whole number by 1 gives a float, which can lose digits. We run this before every release.

6. **Wrong input.** Add each new function and method to `CALLS` in `tests/test_misuse.py`, which gives it one wrong date, time or number at a time. If it takes something else, such as a `Delivery`, add things that could pass for it to `LOOKALIKES`. A test fails if a function is given nothing wrong.

7. **A second way to the answer.** Work it out again in a test, with slow, simple code that shares nothing with the library: not its periods, its clocks, its sums or its rounding, or the two could agree because they share a mistake. Then compare the two on random inputs, with clock changes both ways, prices and volumes of different lengths, gaps, repeats, prices below zero and very large and very small numbers. Don't make the second way faster. It is only worth having because it is easy to read. Put it in `tests/reference.py`, without importing anything from `commodities`, and the comparison in `tests/test_against_reference.py`. Check with `--hypothesis-show-statistics` that most examples get an answer rather than a refusal, and plant a mistake to see the test catch it. For a longer run: `REFERENCE_EXAMPLES=1000 uv run pytest tests/test_against_reference.py`.

## Before a release

Every release passes all four of these, and none stands in for another:

| | What it shows |
|---|---|
| Cases worked out by hand | The library agrees with answers worked out from the source, without it |
| Random inputs against a second way | It agrees with code written separately, on inputs nobody chose |
| `tools/break_it.py` | The tests notice when the code is wrong in a small, likely way |
| The scripts in `tools/` | It agrees with the figures that exchanges and regulators publish |

A break counts as caught only when a test finds a wrong answer. `break_it` runs the tests with the same random examples every time and no time limits, so a test can't fail because the computer was busy and be taken for a catch. A run that times out, or a pytest that stops for any other reason, is reported apart and fails `break_it`: it is a problem with the run, not a catch. For a wider random search than the usual run, use `HYPOTHESIS_PROFILE=explore uv run pytest`.

If a source such as energy-charts.info can't be reached at release time, try again, and look for the same figures where they were first published. If it still can't, release, and say in the changelog which comparisons were not repeated. Never count them as passed. Run them again when the source is back.

Name a rule after whoever wrote it, such as an exchange. Two contracts in one country can have different hours.

Settlement money is always `Decimal`. Average prices can be floats too, and are worked out exactly either way. A time always has a timezone. If a value could mean two things, refuse it.

Work settlement out exactly, with no tolerance. If published data has been rounded, deal with that where the script reads it, and say how in `CHECKS.md`.

A test needs no network. The library itself depends on nothing but Python, plus timezone data on Windows.
