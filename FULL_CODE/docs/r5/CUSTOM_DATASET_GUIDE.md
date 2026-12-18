# Custom dataset guide

The **Custom dataset lab** page validates and scores a dataset you bring, in a workspace kept apart from the
official data. Nothing in it can change `submission/`, the official data folder or any committed result.

## Format

A dataset is a set of CSV files with the RT-05 names and columns. The lab's **Format & templates** tab lists the
columns and lets you download a one-row template of each file.

| File | Needed for | Columns |
|---|---|---|
| `feedback.csv` | every run | feedback_id, channel, created_at (`YYYY-MM-DDTHH:MM:SS`), store_id, rating, text |
| `feedback_labels_train.csv` | train & evaluate; optional for predict-only (enables a check) | feedback_id, issue_type_id, severity, actionable |
| `store_master.csv` | every run | store_id, store_name, city, state, region, format, size_sqft, avg_weekly_footfall, opened_date |
| `issue_taxonomy.csv` | every run | the official taxonomy columns |
| `week_calendar.csv` | every run | the official calendar columns |

If you only have feedback (and labels), the lab offers to **borrow** the official store master, taxonomy and
calendar. Borrowing is recorded in the workspace's `meta.json`.

## Steps

1. **Create a dataset** (New empty dataset), or click **Demo: synthetic bundle** (a seeded, clearly labelled
   synthetic set) or **Demo: public-data slice** (a copy of the official labelled weeks, not new data).
2. **1 · Upload & map:** upload CSVs or one ZIP. If your column names differ, map them to the expected names.
   The mapping writes a new copy; your upload is never changed.
3. **2 · Validate:** run validation. Each check is *Passed*, *Warning* or *Failed*. The report is downloadable
   as Markdown or JSON. *Failed* blocks the run modes that need that file.
4. **3 · Run:**
   - **Predict-only (mode A):** the official model scores your feedback. Rows that the official model saw in
     training are excluded from any check. Without labels the accuracy is shown as **unverifiable**.
   - **Train & evaluate (mode B):** a new model is trained on your labels with the submitted configuration. The
     latest weeks (20 % by default, at least one week) are held out; training uses strictly earlier weeks only,
     and the run checks that the last training record is before the first test record.
5. **Workspaces & compare:** list workspaces, compare two runs side by side, download predictions and metrics,
   or delete a workspace (with confirmation).

Model lab's source selector also lists your custom runs.

## Safety limits

Set in `FULL_CODE/configs/r5/lab.json`:

- file size 50 MB; ZIP size 50 MB; unzipped total 250 MB; at most 20 ZIP entries; compression ratio at most 100;
- ZIP entries with absolute paths, `..`, drive letters, symbolic links, hidden or `__MACOSX` files, unknown
  names or duplicates are skipped and listed; files are written only under their known names;
- workspaces live in `<repo>/.r5_workspace/` (gitignored) or `$R5_WORKSPACE_DIR`; deleting refuses any path
  outside that root.

## What the numbers mean

A score on your data says how the model does **on your data**. It is not evidence about the organisers' hidden
split, and a model trained on a small upload can look better or worse than the official one for reasons of
size and domain, not quality. The run page repeats this caveat.
