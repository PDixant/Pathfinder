# Engineering evidence

Run `python engineering/build.py` from the repository root. Open `engineering/public/index.html` locally. The January snapshot uses the public summaries from discussions 227 through 244. Edit studies.py to refresh the dataset. Each row compares one independent workload. Absolute values share a scale within each study.

## Publication

Select GitHub Actions under Settings → Pages. After integration into main, the engineering-pages workflow publishes only the generated directory. For manual runs select main. Check that https://pdixant.github.io/Pathfinder/ serves the expected build.

Run the following from the engineering directory with GitHub CLI authenticated as a discussion editor.

1. Run `python publish.py` to write previews and backup copies under discussion-review. Review the diffs. Keep the backups private.
2. Run `python publish.py --number 244 --apply` and check the links, themes and disclosure on GitHub.
3. Run `python publish.py --apply` for the remaining series. Existing markers are skipped. The script checks deployment bytes and rechecks discussion contents immediately before each edit. GitHub edits are separate operations. Avoid concurrent edits.
4. To revert a post, compare its current source with the preview and restore its original Markdown while keeping any later edits. Restore posts before disabling Pages.

The original intro and diagrams remain collapsed. GitHub can still render them on expansion. Refresh snapshot text separately if the evidence changes.
