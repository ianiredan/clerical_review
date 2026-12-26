[Back to the reviewer guide](../README.md)

# Import and export files

Use **Import** in solo mode or **Publish a queue** as a supervisor to open a UTF-8 CSV with a header or a Parquet file. The upload limit is 100 MB. Use flat columns with a single value per cell. Wide tables and compressed files can use considerably more memory when opened.

Choose the layout that matches your work. **Prediction pairs** let you specify exactly which records to compare and provide Splink scores. **Cluster members** let you start from a list of records grouped by cluster ID.

## Prediction pairs

Each row represents one comparison. Save this synthetic example as `batch.csv` to try the three-pair decision shown in the [reviewer guide](../README.md#review-a-cluster).

```csv
cluster_id,id_l,id_r,name_l,name_r,match_probability,match_weight
A,01,02,Lee,Li,0.31,-1.1
A,01,03,Lee,Lee,0.99,6.6
A,01,04,Lee,Lea,0.88,2.8
B,08,09,Sam,Samm,0.75,1.6
```

Choose `id_l` and `id_r` as identifiers. Cluster A has three candidate pairs and **four records**. Record 01 appears in all three pairs. Cluster B has two records. To reproduce the preview, open **View cluster A**, choose **Show scores → Select highest** and tick pair 3 as well. Pair 2 and pair 3 should show **Match**. Pair 1 should show **Non-match**.

| Columns | How Pairwise uses them |
| --- | --- |
| `name_l`, `name_r` and other paired fields | Pairwise matches column names by the exact lowercase suffixes `_l` and `_r`. Include at least one complete field pair. Headers must be unique ignoring case. |
| Record identifiers | Pairwise preselects `id` and `unique_id` columns when present. Select multiple columns for a composite key. You can use different names on each side, such as `region_l` and `register_l` opposite `account_r`. |
| `source_dataset_l`, `source_dataset_r` | These name the record columns, distinguish keys reused across sources and appear in the export. |
| `cluster_id` | Groups both records under one ID. Omit it for ordinary pair review. |
| `cluster_id_l`, `cluster_id_r` | A side-specific column overrides the shared ID for that side, even when the cell is blank. Blank IDs have no membership. |
| `gamma_*`, `gamma_*_label` | Optional comparison levels and descriptions for filtering prediction pairs. |
| `match_probability`, `match_weight` | Optional model scores. Pairwise hides both until you choose to see them. |

Selected identifiers come first. Selecting one side of a paired field places the whole field at the top. Pairwise aligns identifiers with different names in selection order. It ignores other unpaired columns unless they supply cluster IDs, scores or comparison metadata.

### Splink comparison labels

Keep the comparison columns in your CSV or Parquet prediction output. Pairwise pairs each `gamma_[comparison]` column with `gamma_[comparison]_label` by name, regardless of column order. For example, if `gamma_full_name` is 2 and `gamma_full_name_label` is “Exact name”, the **Full name** filter shows **2 = Exact name**.

Levels appear in ascending numeric order, so 2 comes before 10. If several levels share a label, one choice lists all their numbers and sorts by the lowest. Selecting it includes every pair with that label. The meaning of each number depends on the Splink model.

A level without a label appears as **Gamma 2** or the corresponding value. Labels without numeric levels follow in alphabetical order. **(Missing)** appears last when both values are blank. Pairwise omits comparisons with no usable values.

Each selected comparison must match at least one of its chosen labels. These filters apply to predictions, since a table of individual cluster members lacks pair-level comparison results. See the [reviewer example](../README.md#filter-pairs-by-splink-comparison).

### How Pairwise counts members

Within one file and cluster, two occurrences share a row when their source, selected identifiers and displayed values agree. Without source columns, the keys share one namespace. Supply both source columns if an ID can occur in more than one dataset.

Missing keys and conflicting versions of the same key appear separately. The label **entries** warns that the distinct record count is uncertain. Choose complete identifiers on both sides and check conflicting values in the source.

A pair spanning two clusters shows both counts. A linked cluster ID lets you inspect a second member outside the current comparison. **Outside** in the pair picker marks the record that belongs elsewhere. The cluster table lists one row per member. Scroll down to view additional members or across for more fields. The reference row and the pair controls stay visible.

A pair involving the reference has a checkbox on the other record’s row when available. For links between two other records, the pair appears on the row with the higher R number. The two record labels beside each checkbox identify the exact pair. Repeated pairs retain separate pair numbers and decisions.

### How score ranking works

**Show scores** ranks pairs by probability if every internal pair has a valid probability between 0 and 1. Otherwise, Pairwise uses weight if every pair has a valid weight. Without a complete ranking, choose manually. If the top score is tied or the top pair is already saved or locked by someone else, select the matches manually. When one row contains multiple pairs, its highest scoring pair determines the row order. The reference stays at the top. **Select highest** adds one pair to your existing choices. You still decide which pairs to save.

## One row per cluster member

Use `cluster_id` with unsuffixed field names and no paired columns. Choose identifiers once for both sides.

```csv
cluster_id,source_dataset,unique_id,first_name,surname
C-01,North,001,Alex,Chen
C-01,Central,002,Alec,Chen
C-01,North,003,Alexis,Cheng
```

The first record in each cluster becomes the reference for generating pairs. This file creates **001 ↔ 002** and **001 ↔ 003**. To include **002 ↔ 003**, prepare a prediction file listing the desired pairs. Changing **Compare against** in the app only changes the display.

Each input row counts as a separate member, even if values repeat. Pairs follow the order of the additional rows. Blank cluster IDs and singletons produce no pairs. Generated pairs have no imported scores.

## Preserve source values

CSV files use commas and standard double quoting. Empty cells, Parquet nulls and NaN count as missing. Spaces and the literal strings `NA`, `NULL` and `None` are values. Pairwise compares displayed text exactly, including case, punctuation and spacing.

Store identifiers as strings. If a numeric Parquet column has already lost leading zeroes, Pairwise cannot recover them.

## Export columns

**Export CSV → Download CSV** creates a UTF-8 file with one row per reviewed pair. Revisions and undo events are available in **Work**. The export shows the current result.

| Columns | Meaning |
| --- | --- |
| `dataset_sha256`, `pair_number` | File digest and queue position, starting at 1. For prediction pairs, this is the data row number excluding the header. For member files, it is the generated pair number. |
| Cluster IDs, source datasets and selected keys | Original source values where supplied. Generated pairs use `_l` and `_r` suffixes for record keys. |
| `determination`, `cleanup` | Effective decision and independent cleanup flag, 0 or 1. A supervisor ruling takes precedence. Cleanup alone can leave the decision blank. |
| `reviewer`, `reviewer_determination`, `reviewer_cleanup`, `comment`, `reviewed_at` | Reviewer, saved assessment, comment and UTC timestamp, retained even after a supervisor ruling. |
| `supervisor`, `supervisor_determination`, `supervisor_cleanup`, `supervisor_reason`, `supervisor_at` | Current supervisor ruling, reason and UTC timestamp. A reopened ruling remains in history only. |
| `assignee` | Historical assignment, if present. Use `reviewer` to identify who reviewed the pair. |

The same file bytes and queue position identify the same decision, even after renaming the file or selecting different identifiers. Repeated rows at different positions have separate decisions. To preserve formatting and prevent formula evaluation, import identifiers and comments as text in spreadsheet software.
