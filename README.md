# Pairwise · Clerical review for Splink

Pairwise helps you decide whether two records describe the same person. It displays possible matches from record linkage outputs such as from Splink side by side. You can review one pair or a whole cluster, flag data that needs correcting and export your decisions as a CSV.

Open Pairwise and sign in if prompted. If you need to run it on your own computer, follow the [setup guide](docs/setup.md). Use synthetic data for this prototype. Both built-in demos run without Splink.

[Review a pair](#review-your-first-pair) · [Choose or publish a queue](#choose-or-publish-a-queue) · [Maintain queues](#edit-or-delete-a-shared-queue) · [Filter pairs](#filter-pairs-by-splink-comparison) · [Review a cluster](#review-a-cluster) · [Supervise](#review-referrals-as-a-supervisor) · [Export](#export-decisions)

## Record linkage and clerical review

Record linkage identifies records that refer to the same individual within a dataset or across datasets. When records lack a shared unique identifier, linkage tools compare fields such as name, date of birth and address. The pattern of agreements and differences can be enough to classify a pair automatically as a match or a non-match.

Some potential matches remain uncertain and require **clerical review**. For example, two records may share a name and date of birth but list different addresses. A reviewer considers whether a move could explain the difference, checks the other fields and decides whether the records describe the same person. If the evidence remains inconclusive, the reviewer can request a second opinion.

## Business need for Pairwise

Comparing records across datasets is a recurring business need. Building a custom review form for each dataset takes development time. In wide spreadsheets, reviewers have to scroll between corresponding fields, making small differences easy to miss.

Pairwise gives teams one review process they can reuse regardless of the data source. Once records are [paired for review](docs/files.md), Pairwise displays them side by side, aligns corresponding fields and highlights differences. Reviewers can spot discrepancies and record decisions consistently across projects without waiting for a new form.

## Choose or publish a queue

A **pair** is two records to compare. A **queue** is the list of pairs in one file. Check the queue name at the top of the screen before saving a decision.

**Reviewers** sign in, select a name under **Choose a queue** and click **Open queue**. The picker shows the publisher, publication date and team progress. Pairwise opens the next available pair. If your queue is missing, click **Refresh list** or ask your supervisor to publish it. Use **Queues** in the toolbar to switch. Save your work first, as switching releases your lock and clears unsaved comments.

**Supervisors** publish a file once for the whole workspace. All signed-in accounts in that workspace can view its records, comments and history and export decisions.

1. Open **Publish a queue** on the sign-in landing page or choose **Queues → Publish a queue** from the review screen.
2. Upload a CSV or Parquet file and give it a clear, non-sensitive name, such as `December trial v2`.
3. Check **Record identifiers** for each side, for example `unique_id_l` and `unique_id_r`. For a cluster membership table, select the keys once. These choices apply to every reviewer and export.
4. Choose **Publish queue**. Tell reviewers the queue name. They can start without a copy of the file or an individual assignment.

Identical files share one history even when renamed. Pairwise rejects duplicate uploads and reused queue names. Publish a changed file under a new name. To continue work from an older installation, publish the exact original file once. Previous private uploads stay private.

**Solo users** choose **Import**, select the file and identifiers, then choose **Open queue**. Keep the original file to resume later. See [file examples and column requirements](docs/files.md).

## Edit or delete a shared queue

As a **supervisor**, open **Queues** or use the signed-in queue picker. Select the queue by name. You can manage it without opening a pair.

**Edit queue** lets you rename the queue, change **Record identifiers** or add **ID labels** using the original upload. For example, choose `roll_l` and `roll_r` and enter `Roll number` under **Label for roll**. Choose **Save changes**. The new heading appears in pair and cluster views for everyone. Clear a label to restore the default. CSV exports keep the original column names and include the selected identifiers for earlier decisions too.

Changing ID columns can change how repeated records are counted in clusters. Pair numbers and saved decisions stay the same. If the settings change while you are reviewing, check the refreshed pair and retry any interrupted decision.

**Delete queue** shows the active lock count and saved pair count. Ask reviewers to finish their current work first. Type the exact queue name and choose **Confirm deletion**. This removes the shared upload, releases its locks and clears that queue from saved selections. Open tabs return to the picker on their next page refresh or review action. Unsaved drafts are lost.

Saved decisions, comments, supervisor rulings and audit events remain in the database. To resume, publish the **identical original file** and select the identifiers again. Copies in backups and previous exports are unaffected.

## Review your first pair

For practice, use **Import** in solo mode or **Queues → Practice with synthetic data** in team mode.

1. Choose **Load synthetic demo**. To see the example below, choose **Go to pair** and enter `1`.
2. Compare the first name and date of birth. Both agree. The highlighted K in MacKenzie is lowercase in Mackenzie. Only Record A has a middle name.
3. Turn on **Differences only** to focus on discrepancies. Turn it off again to see the agreements. Choose **Match scores → Show** if you want to see the model’s probability and weight. Both are hidden by default.
4. To practise a referral, find an unreviewed demo pair, enter a comment in **Reviewer comments** and choose **Needs review**. Comments are optional.
5. **Pairwise saves immediately** and moves to the next available pair. Choose **Undo** to reverse your practice decision and return to the pair.

![The first synthetic pair shows MacKenzie beside Mackenzie, a missing middle name and an abbreviation hint for Street and St.](docs/preview.png)

### Read the comparison

| Row colour | Meaning |
| --- | --- |
| Green | Both values agree exactly. |
| Yellow | The values differ. Gold highlights show changed characters. A thin vertical mark shows where text is missing. |
| Red | One record has a value and the other is blank. |
| Grey | Both values are missing. |

Selected record identifiers stay at the top without colouring, even with **Differences only** on. The original text and comparison colours stay visible alongside hints such as **1 = 1st = First**.

**Possible nickname** and **Possible alias** mean a reference list links the two values. The list cannot confirm that an individual uses both names or that the records refer to the same person. Check the other fields before deciding.

### Choose a decision

| Key | Decision | When to use it |
| --- | --- | --- |
| `1` | **Match** | You conclude the records describe the same person. |
| `2` | **Non-match** | You conclude they describe different people. |
| `3` | **Needs review** | You want a second opinion. In team mode this sends the pair to the supervisor queue. |
| `4` | **Manual cleanup** | Someone needs to correct the data. This keeps any existing match decision and otherwise leaves it blank. |

**You can record a match and request cleanup together.** For example, if the records match but an address needs correcting, check **Also flag decision for cleanup**, then choose **Match**. Pairwise records the flag and leaves the source file unchanged.

All four decisions count towards file progress. To skip a pair without recording a decision, press `N`.

## Filter pairs by Splink comparison

Use **Filter pairs** to work through pairs with a common pattern of agreements. The button appears when the prediction file includes [Splink comparison labels](docs/files.md#splink-comparison-labels).

Try the [five-pair example](examples/comparison-filters.csv). Open **Filter pairs**, choose **Exact name** under **Full name** and **Exact address** under **Address**, then choose **Apply filters**. Pairs 2 and 4 meet both conditions. Adding **Similar name** under **Full name** also includes pairs 1 and 5. Leave a comparison blank to accept any of its levels.

The preview counts all matching pairs, including completed reviews. Pairwise keeps the original file numbers and limits navigation, progress, available work and supervisor referrals to your selection. In a cluster you can still see every record. Pairs marked **Outside filters** stay out of the decision and score ranking.

Choose **Clear filters** to return to the whole file. Undo is available when your entire last save falls within the selection. Filters belong to the current tab and survive a same-tab refresh. Switching queues or signing in again starts with all pairs. **Export CSV** always includes the current decisions for the whole file.

## Review a cluster

A **cluster** groups records that may belong together. If the two records on screen make up the whole cluster, you’ll see a small count. For larger groups, look for the blue record count and **View cluster**.

Try **Load cluster demo → View cluster C-001** from the practice options. Each record has its own row, labelled R1, R2 and so on. The reference stays at the top as you scroll down. Colours and character highlights compare each row with that reference. **Differences only** keeps identifiers and fields that differ anywhere in the cluster.

Each checkbox names the two records in a candidate pair. For example, **Pair 2 · R1 ↔ R3** means that checking it marks R1 and R3 as a match. A row can contain several checkboxes when a record appears in several pairs. Changing **Compare against** moves the reference to the top and recalculates highlights. Your selections stay with their original pairs.

1. In **Cluster decision**, tick the checkbox beside each matching pair. You can tick several if either source contains duplicates.
2. Optionally choose **Show scores → Select highest** to add the strongest candidate. Check the evidence before saving. If the top score is tied, unavailable or already reviewed, choose manually.
3. **Check the preview. Every unchecked available pair will become a non-match.** To reject all available pairs, choose **No matches among available pairs**. If one is uncertain, use **Review pair → Open pair** to refer it separately before deciding the rest.
4. Check the totals and click the save button. In the [sample CSV](docs/files.md#prediction-pairs) shown below, **Save 3 decisions** records two matches and one non-match.

![A cluster with four records and three candidate pairs. The reviewer selected pairs 2 and 3 as matches, leaving pair 1 as a non-match.](docs/cluster.png)

Only listed pairs with both records in this cluster are eligible. Pairwise keeps each pair’s draft comment and cleanup flag. Saved decisions, supervisor rulings and pairs locked by others are protected. If a lock or decision changes while you work, Pairwise cancels the save. Choose **Refresh cluster** and recheck your selections. **Undo 3** reverses all three decisions together.

## Navigate and correct your work

| Shortcut | Action |
| --- | --- |
| `←` / `→` | Move one pair back or forward, including reviewed pairs. |
| `G` | Go to a pair number. Press Enter to jump or Esc to cancel. |
| `N` or `S` | Find the next unreviewed pair, available pair or supervisor referral. The search wraps at the end. |
| `U` | Undo your most recent save in this file, including a whole cluster save. |
| `C` / `Esc` | Enter or leave the comment box. Shortcuts pause while you type. |
| `D` | Toggle **Differences only**. |
| `?` | Show keyboard shortcuts. |

To revise an earlier decision, go to that pair. In team mode, choose **Edit review** on your own review. Save the corrected decision. Open **Work** and select the history tab for that pair to see who changed it and when.

### When a pair is read-only

In team mode, only one reviewer can edit a pair at a time. The lock lasts 15 minutes. **Refresh** in the review panel checks the current state and renews a lock you hold. If someone else holds it, choose **Next available**. **Work → Shared queue** lists available pairs. Choose **Release lock** to let another reviewer take an unreviewed pair without leaving the screen. Only a supervisor can reopen a final decision.

### Resume after a break

- **Reload the same tab** to return to your current pair and any active lock. The app can restore a [recent session](docs/setup.md#storage-and-recovery) for up to one hour. Save first, as unsent comments and open dialog selections can be lost.
- **Work → Sign out** releases your lock. Your next sign-in opens your last shared queue and finds available work. Practising with a demo leaves this selection intact.
- **Work → Clear queue selection** brings the queue picker back at your next sign-in. Everyone keeps access to the shared queue and its history.
- **Work → Remove private upload** is available if you have an older private copy. It removes only that copy from the current database.

## Review referrals as a supervisor

Choose **Next referral** to open a pair marked **Needs review**. Read the reviewer’s decision and comment, then choose **Supervisor decision**. Select **Match** or **Non-match**, set the cleanup flag, enter a reason and choose **Save final decision**.

The final decision takes precedence in exports. **Reopen decision** requires a reason and restores the original review. Both actions remain in the pair’s history. **Work → Shared queue** shows review counts and active locks by reviewer.

## Export decisions

Choose **Export CSV → Download CSV**. You can export before finishing the queue. The CSV contains one row per reviewed pair in file order, including the selected identifiers, decision, cleanup flag, comments and any supervisor ruling. Import identifiers as text in spreadsheet software to keep leading zeroes.

For model evaluation, use rows with an explicit `match` or `non_match` in `determination`. A blank decision or a referral is still unresolved.

## Reference

- [File formats, cluster membership and export columns](docs/files.md)
- [Field order, display names, aliases and comparison hints](docs/fields.md)
- [Installation, accounts, storage and tests](docs/setup.md)
- [Project structure and development plan](PLAN.md)
