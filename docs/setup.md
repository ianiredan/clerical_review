[Back to the reviewer guide](../README.md)

# Set up Pairwise

Pairwise is a Python and Streamlit prototype with a local SQLite database. The supplied configuration listens on the local computer. Use a trusted host and synthetic records for evaluation. The demos and review tools run without a Splink installation.

## Run locally

Install Python 3.11 or later. From the directory containing `app.py` and `requirements.txt`, create a virtual environment and install the dependencies.

**macOS or Linux**

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

**Windows PowerShell**

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Use the Python version installed on your computer. Open the URL printed in the terminal, normally [http://127.0.0.1:8501](http://127.0.0.1:8501). A new database opens in solo mode with 120 invented pairs. Try [reviewing your first pair](../README.md#review-your-first-pair). Stop the server with Ctrl+C.

For subsequent launches, activate the environment and run `python -m streamlit run app.py`. You can also run `.venv/bin/python -m streamlit run app.py` directly on macOS or Linux. If a module is missing, run `python -m pip install -r requirements.txt` in that same environment.

## Choose a workspace

The default database is `local/decisions.sqlite3`. Set `REVIEW_DB` to a writable file path before launching to use another database. Use the same path for the account commands and the server. The examples below assume the virtual environment is active.

To try team review without changing your solo workspace, stop the server and select a disposable database in the current shell.

```sh
# macOS or Linux
export REVIEW_DB="$(mktemp -d)/trial.sqlite3"
```

```powershell
# Windows PowerShell
$env:REVIEW_DB = Join-Path $env:TEMP ("pairwise-" + [guid]::NewGuid() + ".sqlite3")
```

When updating an existing installation, stop all instances and back up the database first. Install the dependencies from `requirements.txt` before restarting. The app updates the schema at startup. Avoid running different versions against the same database. Reviews saved without an account appear under `local`. History starts when the app first records an event.

## Enable team review

**Creating the first supervisor enables sign-in for everyone using this database.** Create accounts from the terminal on the application host, starting with a supervisor.

```sh
python -m review.accounts supervisor lead
python -m review.accounts reviewer alex
python -m review.accounts reviewer blair
python -m streamlit run app.py
```

The command prompts for a password twice. Give each person a different password of at least 12 characters. Usernames start with a lowercase letter and may contain lowercase letters, digits, dots, underscores and hyphens. The limit is 40 characters. The name `local` is reserved. There are no default credentials.

For a local trial, open separate browser tabs for the two reviewers and the supervisor. As the supervisor, [publish a queue](../README.md#choose-or-publish-a-queue) using the synthetic [review-hints.csv](../examples/review-hints.csv). Have both reviewers choose that queue. They should receive different available pairs. Have one choose **Needs review**. As the supervisor, choose **Next referral** and follow the [supervisor instructions](../README.md#review-referrals-as-a-supervisor).

**Use one workspace per group allowed to see the same records.** Every signed-in account in the workspace can open every published queue, inspect comments and history and export decisions. Only supervisors can publish, edit or delete shared queues. A reviewer can revise their own work, and a supervisor can issue or reopen a final decision.

When upgrading, have a supervisor publish each original source file once. The original bytes reconnect reviews by file digest and pair position. Existing queues support [identifier changes and labels](../README.md#edit-or-delete-a-shared-queue) without uploading the file again. Publish changed file contents as a separate queue. Previous account uploads are never published automatically.

## Storage and recovery

| Data | Where it lives and how to recover it |
| --- | --- |
| Decisions and comments | SQLite stores revisions, including undone decisions. Reopen the original file bytes in the same database to retrieve them. Keep a copy of the source. |
| Shared files | SQLite stores one encrypted upload per queue including the original filename, identifier choices, ID labels and unused columns. Accounts remember just the digest of their last shared queue. Solo imports stay in memory. |
| Workspace key | First publication creates a private key file beside the database, using its filename plus `.queues.key`. For example, `local/decisions.sqlite3.queues.key` goes with `local/decisions.sqlite3`. |
| Tab session | A single-use token in browser tab storage lets the same running server restore a recent session. Each reload rotates the token. The process retains up to 64 tab checkpoints for up to one hour each. |
| Locks | Each reviewer session can hold one 15-minute lock. Reloading a tab checks the lock without extending it. Closing a tab without signing out may leave its lock active until expiry. |
| Audit history | The app records queue publication, edits, deletion, reviews, undo, supervisor decisions, reopening and lock changes in the same transaction as each change. Expiry appears when the app next clears the expired lock. |

If tab storage is blocked, the checkpoint expires or the server restarts, sign in again. A new login restores the last shared queue or shows the picker. **Work → Clear queue selection** resets that preference. **Work → Remove private upload** deletes an older account-specific upload from the current database. Copies in backups may remain.

**Back up the database and protect the matching key separately.** Restore both on the server before reopening the workspace. When renaming the database, rename the key to match. If the key is missing or wrong, the app blocks access to the encrypted files and refuses new publications until the correct key is restored. Keep the original source files.

The app uses salted PBKDF2 password verifiers and AES-GCM for uploads. The server reads the shared key using its service account. Restrict access to the directory, key, backups and exports. Anyone who obtains both the database and key can decrypt uploads. Queue names, publisher details, comments, decisions and audit events remain readable in SQLite. Allow space for all published files and legacy uploads. Deleting a queue removes its shared upload and saved selections. Retained review and audit data, backups, legacy private uploads and exported files require separate retention policies.

SQLite triggers reject updates, deletion and replacement of audit events. Someone able to change the database schema or replace the file could bypass those controls. Before deployment with sensitive data, assess access to individual datasets, managed authentication, account revocation, login throttling, transport and storage protection, retention, backups, independent audit storage and concurrency under expected load.

## Run the tests

Run the automated suite from the project directory with the virtual environment active.

```sh
python -m pytest -q
```

Browser tests save decisions and change review state. Use a fresh disposable database for each test. The following example uses two terminals on macOS or Linux, both with the project environment active.

**Terminal 1**

```sh
REVIEW_DB="$(mktemp -d)/test.sqlite3" python -m streamlit run app.py --server.port 8537
```

**Terminal 2**

```sh
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py 8537
```

For the team browser test, create another disposable workspace and follow [Enable team review](#enable-team-review) with the synthetic accounts `lead`, `alex` and `blair`. This test expects all three to use the same temporary test password. Set `TEST_PASSWORD` in the test terminal to that value and run `python tests/browser_team.py 8501`, substituting the port printed by the team server.

See the [development plan](../PLAN.md) for the code layout and architecture.
