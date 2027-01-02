# Native Discussion graphics

[Review all 18 graphics](preview.md) in GitHub light or dark mode. The source is the January 2027 snapshot of PathFinder Discussions #227–244. Each reduction compares one workload with its own baseline.

## Refresh the graphics

Edit studies.py, run `python engineering/check.py` from the repository root and commit the generated charts and preview alongside the data. Pull requests regenerate and verify the files automatically. The graphics use the main branch and may be cached by GitHub. Update text alternatives and notes in existing posts when changing the underlying data.

## Publish after integration

1. On main, run Actions → Discussion graphics with publication unchecked. Review the discussion-review artifact containing original posts and previews. Confirm the same headings, measurements, links and narrative are retained.
2. Run again on main with publication checked. The workflow saves fresh originals for 30 days and checks that the charts match main. Discussion changes are individual edits. Avoid concurrent editing. Existing markers are skipped.
3. Verify the posts on desktop and mobile in both themes. To roll back, compare each current body with the saved preview, restore the original Markdown and preserve later edits.

For a single post with authenticated GitHub CLI, run `python publish.py --number 244` from this directory, inspect discussion-review, then run `python publish.py --number 244 --reviewed --apply`. No credentials are required for generation.
