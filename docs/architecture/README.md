# Pathfinder knowledge graph

Agents should start with the [code map](code-map.md) and the [tracked graph](dependency-graph.json).
The graph records static imports, route links and declared storage contracts. Each edge lists the
source, target, kind and line. Verify reachability and runtime decisions in source and tests.

## Before editing

Read [agent coordination](../AGENTS.md). Run commands from the repository root with the project's
Python environment and pinned Node version. Install the locked UI dependencies with `npm --prefix ui ci`.
Check which callers and tests might be affected, substituting the paths you plan to edit.

```sh
python docs/architecture/graph.py --impact ui/src/components/charts/TimeSeriesChart.tsx
```

## After every change

1. Review `git status --short`. Commit your source and tests first, including new modules. The
   generator reads tracked files and refuses to replace the reference with uncommitted source.
2. Run `python docs/architecture/graph.py --check`. If stale, regenerate and review the result.

```sh
python docs/architecture/graph.py
git diff -- docs/architecture/dependency-graph.json
python docs/architecture/graph.py --check
```

3. Check new modules, deleted paths, route links and affected callers. Update the code map when
   ownership changes. Commit the generated JSON separately in the same pull request. Never edit
   edges or provenance by hand. If the check already passed, no graph commit is needed.
4. Repeat after further edits, rebases or merges. Include the check result in the pull request.
   If blocked, report the stale graph and the failing command.

`sourceCommit` is the most recent commit touching the generator's selected Python or UI files.
It can precede HEAD. The check ignores the branch name and compares the source commit and graph
contents. Use full Git history for this check.

For unfinished changes, pass `--output` with a scratch path outside the repository. Optional
`--data` adds direct calls and literal SQL evidence to a separate snapshot. Keep that output
local. The graph does not need personal data, API keys or a running app.
