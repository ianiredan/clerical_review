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
    imports.py           account-scoped encrypted last import and removal
    resume.py            short-lived, single-use tab restoration
    clusters.py          file-scoped membership and pair-to-member mapping
    cluster_ui.py        reference comparison, batch preview and pair navigation
    batch.py             eligible pairs, score ranking and explicit match selection
    comparison.py        default labels, exact agreement and character edits
    fields.py            field settings and ordered presentation
    aliases.py           linked CSV loading and alias group index
    rules.py             configurable name, alias, formatting and date checks
    ordinals.py          English street ordinal recognition
    accounts.py          console account setup
    database.py          SQLite schema, identity, transactions and audit events
    store.py             shared queue, leases, review history and final decisions
    work_ui.py           sign-in, workload, adjudication and history dialogs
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

Group explicit pair endpoints by supplied cluster IDs, resolving repeated records using source and selected keys. Support native member rows by generating stable first-member comparisons. Preserve pair identity across cluster decisions. Preview selected matches and remaining non-matches, skip protected pairs and save or undo the group atomically. Test cross-cluster pairs, missing and conflicting keys, source collisions, native member order, navigation, export and undo.

## Shared review

Enable team mode with a supervisor account. Select the next available pair and acquire its expiring lock in one transaction. Each reviewer session can hold one lock. Check the reviewer, lock and final state on every write. Keep original and final decisions distinct and record audit events atomically. Test concurrent tabs, expiry, stale actions, migration, transaction rollback, undo and reopening.

## Later phases

Extend the field settings and rule registry as new review heuristics are validated. Add managed authentication, protected audit archiving and QA sampling before shared production use. Implement an Oracle repository behind the same workflow boundary. Use explicit match labels for evaluation and handle cleanup separately.
