# Pairwise · Splink clerical review

A local Streamlit workstation for reviewing candidate pairs and comparing records within clusters. Phase 1 is for one reviewer and one active browser tab. The built-in queue contains 120 invented pairs and requires no Splink installation or voter data.

![Synthetic demonstration queue](docs/preview.png)

## Run

Start in the `clerical_review` directory. Use Python 3.11 or later. The prototype was tested with Python 3.13.2. On macOS or Linux, use the following commands for a new environment. Change the Python executable to match your installation.

```sh
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

For the existing development environment, run `.venv/bin/python -m streamlit run app.py`. On Windows, activate with `.venv\Scripts\Activate.ps1` in PowerShell. Open the local URL printed by Streamlit, normally [127.0.0.1:8501](http://127.0.0.1:8501). The configuration in this folder binds the server to loopback. Stop it with Ctrl+C.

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

Select **Import → Load cluster demo** and open **View cluster C-001**. This separate example has seven invented records across two clusters. It leaves your original demo history intact.

![Four synthetic records compared against a reference](docs/cluster.png)

**Compare against** moves the selected member into the reference column. Each other column shows agreement, missing values, character differences and configured hints relative to that reference. Keys stay first and unformatted. Larger groups page through eight comparison columns at a time. R1, R2 and so on are local display numbers within this cluster.

**Review pair** lists queue positions, the corresponding member numbers, and each pair's review status. Select **Open pair** to return to the regular decision screen. The cluster view is read-only. Changing the reference neither creates a decision nor changes the pair being reviewed. The reference can be any member, but decisions apply only to pairs in the queue. Undo, progress and comments remain pair-specific.

### Prediction pairs with cluster IDs

Supply `cluster_id` when both sides belong to one cluster, or `cluster_id_l` and `cluster_id_r` for individual memberships. Use CSV or Parquet. A side-specific column takes precedence over the shared column for that side. Blank IDs have no membership. An ordinary prediction file without cluster columns still works as before.

```csv
cluster_id,unique_id_l,unique_id_r,first_name_l,first_name_r
C-01,001,002,Alex,Alec
C-01,002,003,Alec,Alexis
```

The two pairs above give three members. Select complete, stable record keys for both sides. Membership is scoped to the file and exact cluster ID. Within a cluster, repeated occurrences with the same source dataset, selected key values and displayed fields share one column. Missing keys and conflicting versions stay separate, with a notice. Include paired `source_dataset` columns when IDs can repeat across sources. With no source fields, the keys share one namespace.

A pair spanning two clusters offers both views. Only the members of the selected cluster appear. **Outside** marks the other endpoint in the pair picker. The app does not infer memberships from match scores or saved decisions.

### One row per member

Alternatively, provide a table with `cluster_id`, unsuffixed record fields and no paired columns. The import dialog detects the layout and provides one identifier selector.

```csv
cluster_id,source_dataset,unique_id,first_name,surname
C-01,North,001,Alex,Chen
C-01,Central,002,Alec,Chen
C-01,North,003,Alexis,Cheng
```

The first row in each cluster becomes its anchor. Each additional row creates one review pair against that anchor. The example yields two pairs, 001 with 002 and 001 with 003. Every input member remains distinct, even if values repeat. The queue follows the file order of the additional rows. Singletons and blank cluster IDs produce no review pairs. No match scores are assigned to generated pairs. To review a different set of pairings, import those explicit prediction pairs instead.

## Configure fields and review hints

Edit [fields.toml](fields.toml) beside `app.py`. The active `order` setting controls the display order. The optional hint examples are commented out. Settings load at the start of each browser session and apply to all queues in that session. To pick up changes, save any decisions, refresh the page and reopen the prediction file. Invalid settings produce a warning and the default view.

Use the original field name without `_l` or `_r`. For example, the following settings work with `surname_l`, `first_name_l`, `dob_l` and the corresponding right-hand columns.

```toml
order = ["surname", "first_name", "dob"]

[fields.first_name]
label = "Given name"
alias_file = "aliases/names.example.csv"

[fields.city]
alias_file = "aliases/cities.example.csv"

[fields.dob]
label = "Birth date"
date_format = "%Y-%m-%d"
```

- `order` belongs above the field tables. Record keys stay first and unformatted. Unlisted fields follow in file order. Names absent from a file are ignored.
- `label` changes the display name only. Each `aliases` group lists known variants for that field. The hint checks group membership case-insensitively, preserving punctuation and spaces. Case differences alone do not produce a variant hint.
- `date_format` enables a day/month swap hint for two valid, distinct dates in the same year. Choose one explicit format per field from `%Y-%m-%d`, `%Y%m%d`, `%d/%m/%Y`, `%m/%d/%Y`, `%d-%m-%Y` or `%m-%d-%Y`. Invalid or missing dates get no hint.

Hints appear under the field label. The original values, disagreement colors and character highlights remain visible, including under **Differences only**. These settings have no effect on the source data, scores, decisions, queue identity or export. To add a new hint type, register a factory in `review/rules.py`. The factory validates the field setting and returns a function that accepts two source strings and returns a short hint or `None`.

### Link larger alias lists

Give each field an `alias_file` in [fields.toml](fields.toml). Uncomment the field table and its setting to try the [name example](aliases/names.example.csv) or [city example](aliases/cities.example.csv). Use the field name in your data, such as `city` or `municipality`. Two fields can point to the same file.

Use a UTF-8 CSV with a header and one alias per row. Either column can come first.

```csv
canonical,alias
Robert,Rob
Robert,Bob
Roberta,Bobby
```

Here, Robert, Bob and Rob all belong to the same group. A spelling can occur in multiple groups without merging them. Comparisons ignore case for alias lookup and retain whitespace and punctuation. A **Possible alias** hint leaves the source values and exact comparison unchanged. Small inline lists such as `aliases = [["Robert", "Rob", "Bob"]]` still work.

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
| N or S | **Next unreviewed** skips saved pairs and wraps at the end without saving the current pair |
| U | Undo the latest active save in this file and return to that pair, including across restarts |
| C / Esc | Focus / leave comments. Decision shortcuts pause while typing |
| D | Toggle differences only |
| ? | Open the keyboard reference |

Changing a saved decision creates a revision. Undo restores the prior revision, including its comment and flag. Unsaved drafts survive navigation within the current queue only. Switching files, refreshing or ending the session can discard drafts.

## Persistence and export

SQLite defaults to `local/decisions.sqlite3`. Set `REVIEW_DB` to a different writable database path before launch to use another workspace. Each original file's SHA-256 digest and one-based queue number identify a pair in the export. For prediction files this is the original data row number. Cluster membership is reconstructed from the same file on import. Identical rows at different positions remain distinct. The app does not persist an uploaded prediction file in SQLite. After a refresh or restart, reopen the **same file bytes** to resume at the first unreviewed row. Renaming the file is fine. Re-exporting or reordering it can create a different queue.

Choose **Export CSV** → **Download CSV** after a save. The UTF-8 CSV contains the latest active revision for each reviewed row in input order. It includes the digest, pair number, supplied cluster ID columns, paired `source_dataset` values when present, selected identifiers (with `_l` and `_r` added for generated pairs), `determination`, independent `cleanup` (0 or 1), comment and UTC review timestamp. For model evaluation use only explicit match and non-match labels. Identifiers and comments are unmodified. Import them as text in spreadsheet software to avoid formula evaluation or numeric conversion.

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

## Architecture and deployment limits

See [the development plan](PLAN.md) for the structure and roadmap. Streamlit owns the session and native import and download dialogs. A small Streamlit v2 component renders the table and handles shortcuts without a JavaScript build step. Python owns comparisons, decision rules and persistence. The repository protocol separates SQLite from a future Oracle implementation.

The database stores unencrypted comments and revision history, including undone decisions. Protect the database directory, backups and exports. The prototype has no reviewer identity, authentication, assignment, record locking or supervisor controls. Tabs sharing a database can overwrite or undo one another's work. Before deployment with sensitive records, add access control, transport and storage protection, concurrency controls, retention rules and an attributable audit trail. Validate those controls with synthetic data first.
