# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A data-analysis project (not an application) on LAMI insurance agents: identifying **"dropper" agents** — agents who browse products on the PWA but write few or no policies since PWA view-tracking began around **Sep 30, 2026**. Work lives in Jupyter notebooks (pandas, seaborn, scipy/statsmodels, scikit-learn); results are written up in `README.md`, a PDF report and a `.pptx` deck. There is no build, lint or test suite.

## Running

The notebooks use the `base` kernel; the local Python is the Anaconda env at `C:\Users\user\anaconda3\envs\learn-env`. All paths are relative, so run from the repo root. To execute a notebook headlessly:

```powershell
jupyter nbconvert --to notebook --execute --inplace modelling2.ipynb
```

When printing notebook contents from the shell, set `PYTHONIOENCODING=utf-8` (cells contain non-cp1252 characters like `≈`).

## Notebook pipeline and data flow

| Notebook | Input | Purpose / outputs |
|---|---|---|
| `code1.ipynb` | `droppers.csv` (Oct 8 "Low Frequency (Browse Over Buy)" tab, 420 agents) | Before vs since Sep 30 sales share, sales bands, agent funnel → `plots/share_before_since.png`, `plots/sales_since_sep30_bands.png`, `plots/agent_funnel.png` |
| `code2.ipynb` | `droppers2.xlsx` | Enriched data (paid/unpaid, platform source); droppers vs active comparison with Mann-Whitney / Spearman / proportion CIs → `last_sale_date_*.png` |
| `dropper.ipynb` | `oct_data.xlsx` | October EDA combining droppers + low-frequency buyers: platform (PWA vs old), activity, county, correlations |
| `low_freq.ipynb` | `oct_data.xlsx` | Small scratch analysis of the low-freq sheet |
| `modelling2.ipynb` | `oct_data.xlsx` | Continues `dropper.ipynb`: feature engineering, classifiers (logistic / RF / HistGB vs dummy), tuning, threshold & calibration → `plots/fe_*`, `plots/model_*`, `plots/tuning_*`, and `agent_dropper_risk_scores.csv` |

The Excel files share two sheet names used throughout: `'Droppers (no sales since Sep30)'` and `'Low-freq buyers (enriched)'`. Newer plots go in `plots/` (referenced by `README.md`); older copies of some PNGs also sit at the repo root.

## Domain rules that matter when editing analysis code

- **Sep 30, 2026 is the period split.** "Before" = historical; "since" = recent. View/browse columns (`products_viewed`, `view_events`) only exist since Sep 30.
- **Keep the signals separate**: views (interest) ≠ quotes (intent, undated) ≠ policies created ≠ paid business. Policy counts don't say paid or platform.
- **Label leakage (modelling2 §2)**: label `is_dropper` = no policy since Sep 30. Never use `sales_since_sep30`, `viewed_per_sale`, `last_sale_date`, `days_since_last_sale`, `sales_recency` as features. `all_sales_alltime` / `pwa_sales` must be rebuilt as pre-Sep 30 history (`hist_sales = all_sales_alltime − sales_since_sep30`, etc., in `engineer()`).
- **Sheet-filter artefact**: droppers with `products_viewed == 1` are excluded from modelling because the low-freq sheet has no agent below 2.
- **Test accounts** must be removed via `remove_test_rows()` (fixed email set + name/email regex) in `modelling2.ipynb`. `dropper.ipynb` removes them from copies but builds `combined` from the originals — a known bug.
- A "dropper" may still be selling on the **old platform**; platform attribution is a stated assumption (A1–A5 table in `modelling2.ipynb` Part 2), not a fact.
- Use `RANDOM_STATE` for any new model/CV code so results stay reproducible.
