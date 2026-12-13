# Pairwise · Clerical review for Splink

Pairwise helps you decide whether two records describe the same person. It displays possible matches from Splink side by side. You can review one pair or a whole cluster, flag data that needs correcting and export your decisions as a CSV.

Open Pairwise and sign in if prompted. If you need to run it on your own computer, follow the [setup guide](docs/setup.md). Use synthetic data for this prototype. Both built-in demos run without Splink.

[Review a pair](#review-your-first-pair) · [Import a file](#open-your-own-queue) · [Review a cluster](#review-a-cluster) · [Supervise](#review-referrals-as-a-supervisor) · [Export](#export-decisions)

## Review your first pair

A **pair** is two records to compare. A **queue** is the list of pairs in one file. Check the filename at the top of the screen before saving anything.

1. Choose **Import → Load synthetic demo**. To see the example below, choose **Go to pair** and enter `1`.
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

Selected record identifiers stay at the top without colouring, even with **Differences only** on. Hints such as **Known nickname** or **Equivalent ordinal** explain possible differences. The original text and comparison colours stay visible.

### Choose a decision

| Key | Decision | When to use it |
| --- | --- | --- |
| `1` | **Match** | You conclude the records describe the same person. |
| `2` | **Non-match** | You conclude they describe different people. |
| `3` | **Needs review** | You want a second opinion. In team mode this sends the pair to the supervisor queue. |
| `4` | **Manual cleanup** | Someone needs to correct the data. This keeps any existing match decision and otherwise leaves it blank. |

**You can record a match and request cleanup together.** For example, if the records match but an address needs correcting, check **Also flag decision for cleanup**, then choose **Match**. Pairwise records the flag and leaves the source file unchanged.

All four decisions count towards file progress. To skip a pair without recording a decision, press `N`.

## Open your own queue

1. Choose **Import** and select a CSV or Parquet file. Pairwise accepts Splink prediction pairs or a table with one row per cluster member.
2. Under **Record identifiers**, select the keys that uniquely identify each source record. For example, choose `unique_id_l` on the left and `unique_id_r` on the right. These keys help Pairwise recognise repeated records and link your export back to the source.
3. Choose **Open queue**. In a team, everyone opens the same file. Pairwise automatically gives each reviewer an available pair. Progress covers the whole file.

Keep the original file. Renaming it preserves your review history, but reordering or resaving the rows can create a different queue. See [file examples and column requirements](docs/files.md).

## Review a cluster

A **cluster** groups records that may belong together. If the two records on screen make up the whole cluster, you’ll see a small count. For larger groups, look for the blue record count and **View cluster**.

Try **Import → Load cluster demo → View cluster C-001**. The labels R1, R2 and so on identify records within this cluster. **Compare against** changes the reference column while keeping those labels fixed.

1. In **Cluster decision**, tick every matching pair. You can tick several if either source contains duplicates.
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
- **Work → Sign out** releases your lock. At your next sign-in, Pairwise opens your last imported file with your identifier choices and finds available work. A demo opens if you have no remembered file.
- **Work → Forget dataset** removes the encrypted copy saved for your account. The open queue, decisions and history remain. In solo mode, reopen the original file after a restart.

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
