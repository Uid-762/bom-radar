# Contributing

Thanks for helping make hardware supply-chain reviews less painful.

## Good first contributions

- Add a BOM export format or header alias (include a tiny redacted fixture).
- Improve a risk rule with a concrete failure story.
- Add a test for an encoding or delimiter edge case.
- Improve the HTML report's accessibility or print layout.

## Before opening a PR

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
bom-radar demo --out demo
```

Keep changes focused. Do not add a runtime dependency without a strong reason.
Never include a customer BOM, unreleased design, or private part pricing in a
fixture. Synthetic data is preferred.

## Rule changes

If you change scoring, update the table in both READMEs and add a test that
explains the new behavior. A rule should answer: what failure does this catch,
and why is the weight proportional to the cost of missing it?

