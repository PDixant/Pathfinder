# Settings cleanup and undo

## Reproduction on d88169a

Use only a temporary SQLite database. The regression tests in
[tests/test_settings_cleanup.py](../../tests/test_settings_cleanup.py) use real posting and
tracker connections. To compare revisions, copy that test file alone into a clean checkout of
`d88169a` and run the same command on each revision.

```sh
python -m pytest -q tests/test_settings_cleanup.py
```

1. Save two fresh Toronto Software Engineer postings requiring 12 years. Track both as open
   New jobs. Set experience to four years, allowance to one and the over-limit policy to skip.
2. Run `server._prune_after_settings`. The test wraps `prune_unacted` to pause after both
   keys are selected. Before returning the candidates, use `tracked.edit_job` on another
   connection to mark the target Applied and add a note. Reopen and confirm the edit committed.
3. Resume cleanup. On the original revision both records disappear. Only the untouched control
   may be removed. The application, date and note must survive unchanged, with only the control
   counted and available for undo.
4. In a fresh fixture, skip the intervening edit and prune both rows. Reopen the database and
   read `meta.refilter_prune`. On the original revision it is absent because the deletion
   committed before the metadata write and closing the connection rolled that write back.
   No citizenship transition occurs to incidentally commit the metadata.
5. Exercise undo with a newer row already occupying one key. Only the missing row should be
   restored. On another connection the batch must be empty. A second undo restores zero rows.

## Invariants

Eligibility evaluation runs outside the SQLite write reservation. Before deleting, cleanup
reserves the writer with `BEGIN IMMEDIATE` and checks the stored payload and edit time against
the candidate. It preserves changed jobs and checks for separate drafts and logged opens.
Only actual removals go into the last undo batch. If writing that batch fails, all deletions
roll back. An empty cleanup leaves an earlier undo available.

Undo reads, restores and consumes the batch under the same writer reservation. It never
overwrites an existing key. Restored rows carry an edit timestamp for scans already in progress.
A failed clear rolls back insertions. SQLite abort triggers exercise both rollback paths.

These tests force specific interleavings. They do not establish that anyone lost real data.
The shared eligibility checks cover settings preview, the offline refilter after a save, and
the older age and retired-feed cleanup paths. Explicit and automatic Old transitions share a
timestamp field. Until their origin can be distinguished, both are retained when timestamped.
This can keep some automatically aged rows in review. The offline refilter uses the same check
(`filters.take_off`), and adds to the batch that a settings change left, so Undo brings back both.
