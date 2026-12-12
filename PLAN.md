# Splink clerical review development plan

Phase 1 delivers a single-reviewer workstation. Use only invented data for development and testing. Keep it isolated from the existing notebooks and matching scripts.

## Proposed structure

```text
clerical_review/
  app.py                 Streamlit entry point, file import and export
  fields.toml            optional field order, labels and review hints
  review/
    demo.py              reproducible synthetic Splink-style pairs
    ingest.py            CSV and Parquet validation, source and pair identity
    clusters.py          file-scoped membership and pair-to-member mapping
    cluster_ui.py        reference comparison, paging and pair navigation
    comparison.py        default labels, exact agreement and character edits
    fields.py            field settings and ordered presentation
    aliases.py           linked CSV loading and alias group index
    rules.py             configurable name, alias, formatting and date checks
    ordinals.py          English street ordinal recognition
    store.py             SQLite schema, transactions, progress, undo and export
    workflow.py          queue navigation and decision rules
    ui.py                view model and Streamlit integration
    frontend/            comparison table, controls, shortcuts and styling
  tests/                 synthetic fixtures and automated regression tests
  .streamlit/config.toml
  requirements.txt
  README.md
  .gitignore
```

## Implementation sequence and acceptance checks

1. Set up a separate Python 3.11+ environment and a repeatable demo. Read CSV as text and Parquet with native nulls. Detect complete suffix pairs in input order. Reject ambiguous headers and empty queues. Reopening the same bytes must recover the same review history.
2. Classify raw values, including one-sided and two-sided missingness, and use RapidFuzz to identify character edits. Verify reconstruction of the original values including punctuation, whitespace, Unicode and leading zeroes.
3. Store current decisions and reversible history in SQLite. Keep match determination nullable and cleanup independent. Make revisions atomic. Test persistence, undo, queue wrap, skipping, completion and export.
4. Build a dense Streamlit workstation with focused keyboard interaction, accessible comparison cues, comments, progress and opt-in model probability. Provide file import and CSV download.
5. Run unit and integration tests. Exercise the rendered app with synthetic data, verify keyboard and mouse interaction, inspect layout, and document setup, data handling, limits and deployment considerations.

## Multi-record review

Group explicit pair endpoints by supplied cluster IDs, resolving repeated records using source and selected keys. Support native member rows by generating stable first-member comparisons. Keep cluster inspection read-only and preserve existing pair decision identity. Test cross-cluster pairs, missing and conflicting keys, source collisions, native member order, navigation, export and undo.

## Later phases

Extend the field settings and rule registry as new review heuristics are validated. Introduce authenticated reviewers, work assignments, database locks, immutable audit events, supervisor decisions and QA sampling before shared production use. Implement an Oracle repository behind the same workflow boundary. Use explicit match labels for evaluation and handle cleanup separately.
