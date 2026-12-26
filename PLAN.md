# Pairwise development plan

**Status on 26 December 2026** · The Phase 1 prototype is complete. Pairwise supports solo and shared review of Splink candidate pairs and clusters on SQLite. The current release is suitable for evaluation on a trusted host with synthetic records. Production deployment with voter information remains a separate milestone.

Pairwise takes prediction or cluster files as input and returns human decisions for each reviewed pair. Splink runs separately. The goal is to let reviewers work through hundreds of comparisons a day while preserving source values, explaining decisions and preventing conflicting edits.

[Reviewer guide](README.md) · [File formats](docs/files.md) · [Field configuration](docs/fields.md) · [Setup and tests](docs/setup.md)

## Implemented capabilities

| Area | Current behaviour |
| --- | --- |
| Import and identity | Reads CSV and Parquet, detects `_l` and `_r` fields and accepts composite identifiers for each side. A file digest and queue position identify each pair. Reopening identical bytes restores its history. |
| Comparison filters | Reviewers can combine Splink labels per tab. Each filter lists levels in ascending numeric order alongside their labels. Original file positions identify pairs throughout navigation, locking and filtered cluster saves. |
| Comparison | Shows identifiers first without highlighting. Colours and character edits distinguish agreement, disagreement and missing values. Field order, labels, linked alias lists, nicknames, numbered street hints (`1 = 1st = First`), formatting and date checks are configurable. |
| Pair review | Supports comments, four decision actions, keyboard shortcuts, progress, direct navigation, skipping, automatic advance, revisions and undo. Match probability and weight stay hidden until requested. |
| Cluster review | Accepts paired predictions or one row per cluster member. Shows one row per member, pins the reference and places each candidate pair’s checkbox beside its record. Counts members and flags uncertain counts. Reviewers can preview and save multiple matches and non-matches together, then undo the batch as one action. |
| Shared library | Supervisors publish one encrypted copy per file and can rename queues, change ID columns and set display labels. Deleting a queue removes its upload, locks and saved selections while retaining review and audit history. Reviewers choose a named queue and see team progress. Duplicate digests and reused names are rejected. |
| Shared queue | Local reviewer and supervisor accounts share work automatically. Claiming a pair acquires an exclusive 15-minute lock in the same transaction. Each reviewer session holds at most one lock. Supervisors can monitor workloads without assigning pairs. |
| Supervision and audit | Supervisors can resolve referrals, issue a final ruling on a reviewed pair and reopen a decision with a reason. The original assessment remains available. SQLite records review, lock and supervisor events alongside the changes they describe. |
| Returning to work | A same-tab reload can restore the session, queue, current pair and active lock. A fresh login restores the last selected shared queue. Users can clear their selection without deleting team data. |
| Export | The CSV contains one row per reviewed pair, source identifiers, cluster columns when present, the effective decision and cleanup flag, reviewer details and any current supervisor ruling. |

## Behaviour to preserve

- **Keep matching and cleanup independent.** A cleanup-only result leaves the determination blank. A referral counts towards review progress while it awaits a decision.
- **Keep people in control of labels.** Comparison hints leave the source and decision unchanged. Score ranking can suggest a unique leader. The reviewer chooses the matches and confirms the preview, including an explicit choice if none match.
- **Keep cluster decisions pair-specific.** Only available pairs with both records inside the cluster participate. Exclude saved decisions, final rulings and other sessions’ locks. Never infer additional links from a cluster. Reject the entire save or undo if a conflict prevents any required change.
- **Protect concurrent work.** Recheck permissions, versions and locks before writing. An expired session must never displace another reviewer. A failed audit write must roll back the associated change.

## Code map

The application uses Python 3.11+ with pip and venv. [requirements.txt](requirements.txt) pins the runtime and test dependencies.

| Responsibility | Implementation |
| --- | --- |
| Streamlit screens and browser controls | [app.py](app.py), [ui.py](review/ui.py), [work_ui.py](review/work_ui.py), [queue_ui.py](review/queue_ui.py), [cluster_ui.py](review/cluster_ui.py), [frontend](review/frontend/) |
| File ingestion and synthetic examples | [ingest.py](review/ingest.py) uses pandas, DuckDB and PyArrow. [demo.py](review/demo.py) builds the pair and cluster demos. |
| Pair filtering | [filters.py](review/filters.py) indexes Splink comparison levels and combines selections. [workflow.py](review/workflow.py) restricts navigation to matching positions. |
| Comparison and hints | [comparison.py](review/comparison.py) uses RapidFuzz. [fields.py](review/fields.py), [rules.py](review/rules.py), [ordinals.py](review/ordinals.py) and [aliases.py](review/aliases.py) apply [fields.toml](fields.toml). |
| Queue and cluster decisions | [workflow.py](review/workflow.py), [clusters.py](review/clusters.py), [batch.py](review/batch.py) |
| Accounts, transactions and review history | [accounts.py](review/accounts.py), [database.py](review/database.py), [store.py](review/store.py) |
| Encrypted imports and tab recovery | [library.py](review/library.py), [imports.py](review/imports.py), [resume.py](review/resume.py) |

## Verification baseline

On 26 December 2026, **227 automated tests passed** on Python 3.13.2 with pytest. The [test suite](tests/) covers shared publication, queue maintenance and selection, import fidelity, comparison rules, cluster membership, batch rollback, concurrent claims, stale writes, supervisor decisions, audit protections and session recovery.

The separate [solo](tests/browser_smoke.py) and [team](tests/browser_team.py) browser checks exercise the rendered workflows. Run them against disposable databases using the [test instructions](docs/setup.md#run-the-tests). These checks cover functional behaviour. Sustained reviewer throughput, larger queues and production recovery still need validation.

## Proposed next milestones

The sequence below is a recommendation. The deployment team still needs to define access policies, infrastructure and quality targets.

### 1. Validate the review workflow at expected volume

Agree on typical and peak file sizes, cluster sizes and concurrent reviewer counts. Use synthetic queues to measure import time, memory use, pair navigation latency, lock contention and completed reviews per hour. Include a full review session with keyboard navigation, interruptions and large clusters.

**Acceptance check.** Record the workload and results against agreed targets. Reconcile the export with saved decisions and audit events after concurrent edits, interrupted batches and reconnects.

### 2. Prepare for sensitive data

All workspace accounts can open published queues and export decisions. A separate workspace key protects shared uploads. Queue names, comments, history and audit details remain in plain text. Database administrators can bypass SQLite audit triggers. Tab recovery depends on one running process and retains up to 64 checkpoints for up to one hour.

Define dataset and export permissions, managed sign-in, account revocation, encryption and key recovery, retention, independent audit storage, backup and restore, and monitoring. Define retention for deleted queues, backups and exports. Test key rotation and recovery.

**Acceptance check.** Demonstrate access denial across datasets, revocation during an active session, recovery from a backup and independent verification of audit history using synthetic accounts and data.

### 3. Implement the Oracle backend

The `Repository` protocol covers the main review workflow. Account management, saved imports, supervisor operations and some UI code still use SQLite-specific interfaces. Isolate those operations, then implement an Oracle adapter and a migration procedure. Retain SQLite for local development.

**Acceptance check.** Run the same persistence and concurrency tests against both databases. Rehearse migration and rollback, compare pair identities, decisions, revisions, rulings and audit events, and verify equivalent CSV exports.

### 4. Add quality assurance and Splink evaluation

Define a reproducible sampling method and an independent second-review workflow. Record disagreements and adjudication separately from the original assessments. Define the evaluation population before using reviewed labels to assess Splink.

**Acceptance check.** Reproduce a sample, trace disagreements through adjudication and link each evaluation label to its source pair. Include only explicit effective `match` and `non_match` decisions. Report unresolved referrals and cleanup-only cases separately.
