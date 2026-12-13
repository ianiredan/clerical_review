# Pairwise · Splink clerical review

A local Streamlit workstation for reviewing candidate pairs and comparing records within clusters. Use it solo or enable team review with named reviewer and supervisor accounts. The built-in queue contains 120 invented pairs and requires no Splink installation or real data.

![Synthetic demonstration queue](docs/preview.png)

## Run

Start in the `clerical_review` directory. Use Python 3.11 or later. The prototype was tested with Python 3.13.2. On macOS or Linux, use the following commands for a new environment. Change the Python executable to match your installation.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

When upgrading an existing environment, stop the server and run `.venv/bin/python -m pip install -r requirements.txt` to include `cryptography`. Start the app with `.venv/bin/python -m streamlit run app.py`. On Windows, activate with `.venv\Scripts\Activate.ps1` in PowerShell. Open the local URL printed by Streamlit, normally [127.0.0.1:8501](http://127.0.0.1:8501). The configuration in this folder binds the server to loopback. Stop it with Ctrl+C.

## Team review

Existing workspaces stay in solo mode until the first supervisor is created. To upgrade, stop all instances of the old app and back up the SQLite database first. Startup adds tables and an actor column, leaving existing decisions and undo history in place under `local`. Earlier decisions have no retroactive audit events. Never run an old version against a team database.

From the application directory, use the same Python environment and `REVIEW_DB` for the account commands and the server. For an isolated trial, set `export REVIEW_DB="$(mktemp -d)/trial.sqlite3"` in this shell first. Otherwise the default database is `local/decisions.sqlite3`.

```sh
python -m review.accounts supervisor lead
python -m review.accounts reviewer alex
python -m review.accounts reviewer blair
python -m streamlit run app.py
```

Each account command prompts for a new password twice. Use at least 12 characters and a separate password for each person. Usernames start with a lowercase letter, followed by lowercase letters, digits, dots, underscores or hyphens. Use up to 40 characters. The name `local` is reserved. The first supervisor enables sign-in for the whole database. Only the host operator can create accounts, and passwords are stored as salted PBKDF2 hashes. No default credentials are provided.

Reviewers share a queue automatically. No supervisor action is needed to distribute work. For a local trial, sign in as different reviewers in two browser sessions. Each starts on a different available pair in the synthetic queue. For other queues, each participant imports the same file bytes. The same rules apply to pairs generated from cluster membership.

1. **Take the next pair.** Opening a queue, saving a decision or choosing **Next available** (**N**) selects an unreviewed pair and takes an exclusive 15-minute database lock in one transaction. The search wraps and skips pairs locked by other sessions. If all remaining pairs are locked, use **Next available** again when work becomes free. **Work → Shared queue** also lists available pair numbers.
2. **Review or revise.** Opening an available pair directly also locks it. **Refresh** rechecks the state and renews a held lock. Use **Edit review** to revise your own saved decisions. Other reviewers’ decisions are read-only. **Undo** checks your latest active save in the file and refuses if it was superseded, locked elsewhere or finalized.
3. **Leave a pair.** Moving away, switching queues, **Release lock** and **Work → Sign out** release your lock. Skipped pairs immediately return to the shared queue. Reloading the same tab keeps its active lock. Closing a tab without signing out can leave a lock behind until expiry. A stale tab cannot save after expiry. Refresh and inspect the latest values before retrying.
4. **Supervise.** **Work → Shared queue** shows each reviewer’s current review count and active locks. **Next referral** or **N** opens an outstanding **Needs review** pair. You can also jump to any reviewed pair. Choose **Supervisor decision**, select **Match** or **Non-match**, set the independent cleanup flag, and enter a reason. The final decision takes precedence and prevents reviewer edits. **Reopen decision** requires a reason, restores the reviewer’s decision and retains the earlier ruling in history.
5. **Inspect history.** Open **Work → Pair … history** for dated events with the actor, affected decision and details. Lock acquisition and release, detected expiry, review saves, undo, supervisor decisions and reopening are recorded in the same SQLite transaction as the change. Expiry is logged on the next lock cleanup, with the actor who detected it and the former owner in the details.

Progress covers the whole file. The available count includes the unreviewed pair locked in your current tab. The supervisor count covers unresolved referrals. All signed-in users with the same file can inspect its pairs, comments and history and export its decisions.

When upgrading, stop all older servers first. Existing individual assignments no longer restrict access to unreviewed pairs. Prior assignment events remain in history. The CSV retains the `assignee` column for historical assignments, which can differ from the person who reviewed the pair. Use `reviewer` for the actual reviewer.

## Resume work

**Refresh the current tab.** Pairwise restores the signed-in account, open dataset, identifier choices, pair number and any still-active lock. This also works for a solo session. The server rechecks current decisions and locks before enabling editing. A reload does not extend a lock or displace another reviewer. A new tab requires its own sign-in.

**Sign in again.** Pairwise automatically opens the last CSV or Parquet imported by that account, including its identifier choices. Reviewers start on the next available unreviewed pair. Supervisors start on an outstanding referral when one exists. The first successful import after this upgrade enables restoration. Older versions kept only the file digest. Loading a demo does not replace the remembered import. Accounts without a remembered file start on the synthetic demo.

**Remove the remembered file.** Choose **Work → Forget dataset**. This deletes the account's saved import while keeping the current queue, decisions and audit history. The next sign-in starts with the demo unless another file is imported. **Sign out** ends the current tab session and releases its lock. It keeps the remembered import for next time.

The browser holds a random single-use reload token in tab storage. Each reload rotates it. The Streamlit process keeps up to 64 recent tab checkpoints. Restoration requires the same running process, browser tab storage and a checkpoint less than one hour old. If restoration expires, the server restarts, or browser storage is blocked, sign in again. The encrypted last import remains available after restart. Solo mode has no account and keeps no permanent copy of the upload. Save edits before reloading because unsent comments and open dialog selections can be lost.

## Load predictions

Select **Import** and choose a UTF-8 CSV with a header or a Parquet file. Select any identifier columns for the left and right records, then choose **Open queue**. Choose **Load synthetic demo** to return to the example. In a prediction file, each row is one pair. A minimal synthetic example follows.

```csv
unique_id_l,unique_id_r,surname_l,surname_r,unit_l,unit_r,match_probability
00017,00021,MacKenzie,Mackenzie,12,,0.81
00032,00044,Patel,Patel,,,0.56
```

- Use exact lowercase suffixes `_l` for Record A and `_r` for Record B. By default, complete pairs follow the order their first column occurs in the file. Names must be unique ignoring case. Unpaired fields are ignored except for cluster IDs, selected identifiers and the optional `match_probability` and `match_weight` columns.
- Under **Match scores**, choose **Show** to reveal both values for the current pair. **Hide** or moving to another pair conceals both. Missing scores are marked **Unavailable**. The app uses the supplied scores for imported files and calculates a sample weight only for the built-in demo.
- The two **Record identifiers** selectors accept multiple columns for composite keys. For example, choose `region_l` and `register_l` on the left and `account_r` on the right. Selected identifiers need no matching column on the opposite side. The app preselects `unique_id` and `id` columns when available. Clear a selector to omit those IDs. These choices apply to the current import. Reopening the same file with different selections retains saved decisions.
- Selected record keys appear first as plain text, without comparison colors, status symbols or character highlights. **Differences only** keeps them visible. Selecting either side of a paired field places the whole row at the top. Keys without matching column names appear side by side in selection order.
- Optional paired `source_dataset_l` and `source_dataset_r` values name the two table columns. They are also included in CSV exports and are not shown as comparison fields.
- CSV uses commas and standard double quoting. Empty cells, Parquet nulls and NaN are missing. Spaces and literal strings such as `NA`, `NULL` and `None` remain values. Store identifiers as strings to retain leading zeroes. Parquet cannot recover formatting already lost when a value was stored numerically.
- Use flat scalar columns. The app compares the displayed text exactly, with no case folding, trimming or substitutions. Green means equal, yellow means different, red means one missing and grey means both missing. The row symbols provide a second cue. Gold marks show changed characters, and a vertical tick identifies an insertion or deletion on the shorter side. **Differences only** hides agreements and double blanks.
- File uploads are limited to 100 MB. Use smaller batches for wide or heavily compressed files. Input and selected columns are processed in memory. Use trusted synthetic files for this prototype.

## Compare cluster members

Select **Import → Load cluster demo** and open **View cluster C-001**. This separate example has seven invented records across two clusters and synthetic scores. Try **Show scores → Select highest**, then add a second matching pair. It leaves your original demo history intact.

The comparison header shows the number of records in each cluster in the imported file. A two-record cluster already shown in full has a quiet size label and no **View cluster** button. Three or more records get a blue count badge and a **Multiple potential matches** prompt. For a pair spanning different clusters, a small linked cluster ID gives access to the other member of a two-record group.

Counts follow the same membership rules as the cluster view. For prediction files with incomplete or conflicting identifiers, **entries** counts the displayed columns and flags the uncertainty. Select stable record identifiers on both sides when importing to distinguish repeated records from separate members.

![Four synthetic records compared against a reference](docs/cluster.png)

**Compare against** moves the selected member into the reference column. Each other column shows agreement, missing values, character differences and configured hints relative to that reference. Keys stay first and unformatted. Larger groups page through eight comparison columns at a time. R1, R2 and so on are local display numbers within this cluster.

**Review pair** lists queue positions, the corresponding member numbers and each pair's review status. **Open pair** returns to the main desk to decide or revise a single pair. Switching the reference only changes the comparison. The pair numbers and R labels in the decision list stay fixed.

### Decide a cluster in one pass

1. Open **View cluster**. Check the matching pairs in **Cluster decision**. Each row names the two records using the same R numbers as the comparison below. Select multiple rows for duplicate matches on either side. For example, if R1 matches both R2 and R3, check both pairs.
2. Optionally choose **Show scores** to see match probability and weight. Ranking uses probability if present and valid for every internal pair, otherwise weight if complete. **Select highest** adds the unique top pair to your selections. A tie, an incomplete ranking or an unavailable top pair requires manual selection. Review the evidence before accepting a suggestion. The app never saves a decision based on score alone.
3. Check the preview. Selected rows become **Match** and every other available row becomes **Non-match**. If none qualify, explicitly choose **No matches among available pairs**. A saved match is preserved if you use this option to close out the remaining pairs. For uncertain cases, leave without saving and use **Open pair** to record **Needs review** separately.
4. Choose **Save … decisions** once. The app retains each pair's draft comment and cleanup flag, writes one decision per pair, then advances to the next available pair. Non-matches leave the unreviewed queue and remain available in exports and history. Closing the dialog or choosing **Open pair** discards unsaved cluster selections.

The batch covers only existing queue pairs with both records inside the selected cluster. Cross-cluster pairs, previous decisions, supervisor rulings and pairs locked in other sessions are excluded. You can see which internal rows are protected. A cluster with one row per member uses the generated anchor pairs described below. No extra links are inferred. Supervisors continue to adjudicate reviewed pairs individually.

Saving and undoing a cluster each use a single transaction. If a decision or lock changes during review, the batch is rejected. Choose **Refresh cluster** to clear your selection and load the latest preview. Each saved pair has its own audit event linked by a common batch ID. **Undo 3**, for example, reverses the entire three-pair save. If a later lock or final decision protects any member of that save, the entire undo is blocked.

### Prediction pairs with cluster IDs

Supply `cluster_id` when both sides belong to one cluster, or `cluster_id_l` and `cluster_id_r` for individual memberships. Use CSV or Parquet. A side-specific column takes precedence over the shared column for that side. Blank IDs have no membership. An ordinary prediction file without cluster columns still works as before.

```csv
cluster_id,unique_id_l,unique_id_r,first_name_l,first_name_r
C-01,001,002,Alex,Alec
C-01,002,003,Alec,Alexis
```

The two pairs above give three members. Select complete, stable record keys for both sides. Membership is scoped to the file and exact cluster ID. Within a cluster, repeated occurrences with the same source dataset, selected key values and displayed fields share one column. Missing keys and conflicting versions stay separate, with a notice. Include paired `source_dataset` columns when IDs can repeat across sources. With no source fields, the keys share one namespace.

A pair spanning two clusters shows both counts. Only the members of the selected cluster appear. **Outside** marks the other endpoint in the pair picker. The app does not infer memberships from match scores or saved decisions.

### One row per member

Alternatively, provide a table with `cluster_id`, unsuffixed record fields and no paired columns. The import dialog detects the layout and provides one identifier selector.

```csv
cluster_id,source_dataset,unique_id,first_name,surname
C-01,North,001,Alex,Chen
C-01,Central,002,Alec,Chen
C-01,North,003,Alexis,Cheng
```

The first row in each cluster becomes its anchor. Each additional row creates one review pair against that anchor. The example yields two pairs, 001 with 002 and 001 with 003. Every input member remains distinct, even if values repeat. The queue follows the file order of the additional rows. Singletons and blank cluster IDs produce no review pairs. The importer leaves scores blank for generated pairs. To review a different set of pairings, import those explicit prediction pairs instead.

## Configure fields and review hints

**Try the hints** with [review-hints.csv](examples/review-hints.csv). Import it as a cluster table. The first pair shows **Known nickname** for Robert and Bob, **Equivalent ordinal** for West Twenty-first and West 21st, and **Known alias** for Westhaven and West Haven. Open cluster A to see the same checks across three records.

Hints appear below the field label or a cluster member's value. An exact disagreement stays yellow with the original character highlights, including under **Differences only**. Hints never change the source, match scores, decisions, cleanup flags or exports. Identifiers and missing or identical values receive no hints. A known relationship between values does not establish that the two records refer to the same person.

Edit [fields.toml](fields.toml) beside `app.py`. Use the field name without `_l` or `_r`. The app reads settings once per session. After saving changes, refresh the page to reload the settings. Save any pending decision first. Invalid configuration produces a warning and the default view.

### Enabled in the supplied configuration

| Fields | Rules | Meaning |
| --- | --- | --- |
| `first_name`, `middle_name` | `detect_nicknames = true`, `alias_file` | The offline `nicknames` package supplies direct English name–nickname links in either direction. A listed nickname takes priority over an alias hint. |
| `street_name`, `std_street_name` | `normalize_ordinals = true` | Compare English ordinals from 1 to 999, including hyphenated compounds, correctly suffixed numbers and plain numbers. The rest of the street text must agree ignoring case. East Third and West 3rd do not qualify. |
| `city`, `municipality` | `alias_file` | Check membership in the configured city groups. |
| `street_type` | `abbreviation_file` | Display **Equivalent abbreviation** for listed forms such as Avenue and Ave. |

The included CSVs are starter examples. Review the mappings against your local conventions before relying on them. To extend nicknames, set `nickname_file` to a CSV of direct pairs. Set `detect_nicknames = false` to use only your own nickname list. The built-in dictionary uses no network requests.

### Optional rules

The additional checks below are off by default. Enable them only on suitable fields. This example shows how to combine settings in a profile. Edit existing field tables in place to avoid duplicate TOML sections.

```toml
order = ["surname", "first_name", "dob"]

[fields.first_name]
label = "Given name"
detect_nicknames = true
alias_file = "aliases/names.example.csv"
detect_initials = true
detect_phonetic_similarity = true

[fields.dob]
label = "Birth date"
date_format = "%Y-%m-%d"
detect_digit_transposition = true
detect_year_difference = true

[fields.surname]
detect_spelling_variants = true
ignore_punctuation = true

[fields.postal_code]
ignore_spacing = true
```

- `order` belongs above the field tables. Keys stay first and unformatted. Unlisted fields retain file order. Unknown field names are ignored. `label` changes the display name only.
- `detect_initials` checks a single letter, optionally followed by a period, against a longer name. `detect_phonetic_similarity` compares nonempty Metaphone codes for alphabetic strings of at least three characters. `detect_spelling_variants` flags one edit between alphabetic names of at least five letters starting with the same letter. These are suggestions for review.
- `ignore_spacing` and `ignore_punctuation` check independently whether removing whitespace or punctuation alone explains the difference.
- `date_format` enables a day/month swap hint for two valid dates in the same year. Choose one explicit format per field from `%Y-%m-%d`, `%Y%m%d`, `%d/%m/%Y`, `%m/%d/%Y`, `%d-%m-%Y` or `%m-%d-%Y`. With a date format, `detect_year_difference` flags a one-year difference with the same month and day. Invalid dates receive no date hints.
- `detect_digit_transposition` checks for one adjacent digit swap, including year digits in configured dates. It also works on unformatted text, such as a comparison field containing an identification number. Selected record keys always bypass this check.

To add another rule, register a two-string function in `SWITCHES` in [review/rules.py](review/rules.py). Return a short message or `None`. Use `RULES` for a factory that validates and compiles a structured setting, or `FILE_RULES` for another CSV group lookup. Both pair and cluster views call the same checks.

### Link larger alias lists

The [name](aliases/names.example.csv), [city](aliases/cities.example.csv) and [street type](aliases/street-types.example.csv) lists use the same CSV format. Change the paths in [fields.toml](fields.toml) to use your own lists. Use the field name in your data, such as `city` or `municipality`. Two fields can point to the same file.

Use a UTF-8 CSV with a header and one alias per row. Either column can come first.

```csv
canonical,alias
Robert,Rob
Robert,Bob
Roberta,Bobby
```

Here, Robert, Bob and Rob all belong to the same group. A spelling can occur in multiple groups without merging them. Comparisons ignore case for alias lookup and retain whitespace and punctuation. The **Known alias** hint uses group membership. A **Known nickname** from a nickname file requires a direct canonical-to-variant link. Small inline lists such as `aliases = [["Robert", "Rob", "Bob"]]` still work.

- Use a path relative to `fields.toml`, an absolute path, a local `file://` URL or a direct HTTPS link such as `alias_file = "https://intranet.example.org/review/cities.csv"`. The server must be able to read the CSV directly. Use trusted links and keep credentials out of the configuration.
- A browser session loads and indexes each configured link once. Only the alias file is requested. Pair values are never sent to the file server. Refresh the app to pick up file changes. If a file is unavailable or malformed, a warning names the affected field and the other settings stay in effect.
- Keep your own CSVs separate from the checked-in examples, for example in `local/aliases/`. If you already have a Python dictionary mapping variants to standard names, export it with `pd.Series(lookup, name="canonical").rename_axis("alias").to_csv("names.csv")` and link that file.

## Review and correct decisions

Enter an optional comment **before** making a decision. Each of the four actions saves immediately and moves to the next unreviewed pair, wrapping to include skipped rows. All four count toward progress. On completion, the current pair stays open for inspection or revisions.

| Key | Action | Saved result |
| --- | --- | --- |
| 1 | Match | `match` |
| 2 | Non-match | `non_match` |
| 3 | Needs review | `needs_review` |
| 4 | Manual cleanup | Set cleanup, retaining any previous determination or leaving it blank |

Use **Also flag decision for cleanup** with 1, 2 or 3 to record both in one step. To clear the flag on a saved pair, uncheck it and save a determination. A cleanup-only decision is never interpreted as a non-match.

| Key | Navigation and editing |
| --- | --- |
| ← / → | Previous / next in queue order, including saved rows |
| G | **Go to pair** by its one-based number in the queue. Press Enter to jump or Esc to cancel |
| N or S | **Next unreviewed** in solo mode, **Next available** for reviewers or **Next referral** for supervisors |
| U | Undo your latest single or cluster save in this file, including across restarts |
| C / Esc | Focus / leave comments. Decision shortcuts pause while typing |
| D | Toggle differences only |
| ? | Open the keyboard reference |

Changing a saved decision creates a revision. Undo restores the prior revision, including its comment and flag. Unsaved drafts survive navigation within the current queue only. Switching files, refreshing or ending the session can discard drafts.

## Persistence and export

SQLite defaults to `local/decisions.sqlite3`. Set `REVIEW_DB` to a different writable database path before launch to use another workspace. Each original file's SHA-256 digest and one-based queue number identify a pair in the export. For prediction files this is the original data row number. Cluster membership is reconstructed from the same file on import. Identical rows at different positions remain distinct. For signed-in accounts, SQLite stores one encrypted copy of the original upload per account, including columns outside the comparison, the file name and identifier selections. Each new import replaces the previous saved copy. The app uses AES-GCM with a password-derived key separate from the sign-in verifier. A password or account reset can make that copy unreadable. Keep the original source and reimport the **same file bytes** to recover the review history if needed. Renaming the file is fine. Re-exporting or reordering it can create a different queue.

Choose **Export CSV** → **Download CSV** after a save. The UTF-8 CSV contains the effective decision for each reviewed row in input order. It includes the digest, pair number, supplied cluster ID columns, paired `source_dataset` values when present, selected identifiers (with `_l` and `_r` added for generated pairs), `determination`, independent `cleanup` (0 or 1), comment and UTC review timestamp. When a final decision exists, `determination` and `cleanup` reflect that ruling. The original `comment` and `reviewed_at` remain paired with `reviewer`, `reviewer_determination` and `reviewer_cleanup`. Additional columns include `assignee`, `supervisor`, `supervisor_determination`, `supervisor_cleanup`, `supervisor_reason` and `supervisor_at`. Reopened rulings remain in history only. For model evaluation use only explicit match and non-match labels. Identifiers and comments are unmodified. Import them as text in spreadsheet software to avoid formula evaluation or numeric conversion.

## Tests

From this directory with the environment active, run the Python regression suite.

```sh
python -m pytest -q
```

The optional browser smoke test uses a fresh development database. It saves and undoes synthetic decisions, so run it only against a dedicated test instance. The following example uses two terminals on macOS or Linux.

```sh
# Terminal 1
REVIEW_DB="$(mktemp -d)/test.sqlite3" python -m streamlit run app.py --server.port 8537

# Terminal 2, in the same activated environment
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py 8537
```

For the optional team browser test, use another empty disposable database and the team setup above with synthetic accounts `lead`, `alex` and `blair`. Give all three the same temporary test password for this test only. Set `TEST_PASSWORD` to that value in the browser test terminal and run `python tests/browser_team.py 8501` with the server port. The test opens the shared queue with two reviewers and saves and reopens a supervisor decision.

## Architecture and deployment limits

See [the development plan](PLAN.md) for the structure and roadmap. Streamlit owns the session and native import and download dialogs. A small Streamlit v2 component renders the table and handles shortcuts without a JavaScript build step. Python owns comparisons, decision rules and persistence. The repository protocol separates SQLite from a future Oracle implementation.

Team mode uses short SQLite write transactions with database-backed leases keyed by file and pair. Solo mode assumes one user and checks the version shown before saving. SQLite triggers reject changing, deleting or replacing audit events. An operator with permission to alter the database schema or replace the file could bypass those protections. Use separately protected audit storage if you need guarantees against database administrators.

Keep this prototype on a trusted host with synthetic data. The saved upload is encrypted separately. Comments, decision history and audit details are still stored in plain text, and SQLite also contains credential hashes. Plan for the database and its backups to grow by up to one upload per account. Forgetting an import does not erase historical backups. Protect its directory, backups and exports. Before shared production deployment, plan for managed identity, account revocation, login throttling, transport and storage protection, dataset access controls, retention, backups and operational monitoring. Test the chosen database and concurrency limits under realistic load.
