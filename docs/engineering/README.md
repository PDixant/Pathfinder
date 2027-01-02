# Native Discussion graphics

[Review all 18 graphics](preview.md) in GitHub light or dark mode. The source is the January 2027 snapshot of PathFinder Discussions #227–244. Each reduction compares one workload with its own baseline.

## Refresh the graphics

Edit studies.py, run `python docs/engineering/check.py` from the repository root and commit the generated charts and preview alongside the data. Pull requests regenerate and verify the files automatically. The published posts pin the [original charts](https://github.com/PDixant/Pathfinder/tree/daaa195df2964218f61f37297ad47d6ca88695ae/engineering/charts). Moving these files leaves those links intact. The generator uses the new path for future previews and skips posts with existing markers. No publication is needed for this move.

## Review a future change

The manual Discussion graphics workflow on main can read posts and produce a review artifact. It cannot edit discussions. If every post already has a marker, there may be no previews to upload.

For a separately authorized migration of an unmarked post, use an authenticated GitHub CLI from this directory on current main.

1. Run `python publish.py --number 244` with the intended discussion number. Review the original and preview in `discussion-review`. Preserve the original privately.
2. After approval, run `python publish.py --number 244 --reviewed --apply` for that same post. The script checks the saved review, chart bytes on main and current discussion before editing.
3. Verify the result in both themes. If a correction is necessary, compare against the saved original and preserve any later edits.
