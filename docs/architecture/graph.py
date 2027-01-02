"""Run from a clean checkout root after npm ci in ui. Never imports Pathfinder."""
import argparse
import ast
import json
import posixpath
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def git(*args):
    return subprocess.check_output(["git", *args], encoding="utf8").strip()


TABLES = {"jobs": "tracked-jobs", "postings": "postings", "opens": "posting-opens",
          "readings": "board-readings", "meta": "app-meta", "runs": "run-history",
          "company_edits": "company-edit-queue", "drafts": "outreach-drafts"}


def data_edges(call):
    """Only static evidence. Never run SQL or record argument values.

    >>> def edges(code):
    ...     return list(data_edges(ast.parse(code, mode="eval").body))
    >>> edges('db.execute("SELECT jobs.key FROM jobs JOIN postings USING (key)")')
    [('data:tracked-jobs', 'reads'), ('data:postings', 'reads')]
    >>> edges('db.executemany("INSERT OR REPLACE INTO readings VALUES (?,?)", rows)')
    [('data:board-readings', 'writes')]
    >>> edges('db.execute(f"SELECT key FROM {table}")')
    []
    >>> edges("files.edit_state()")
    [('data:run-state', 'edits')]
    >>> edges("save_json(STATE_PATH, data)")
    [('data:run-state', 'writes')]
    """
    name = ast.unparse(call.func)
    leaf = name.rsplit(".", 1)[-1]
    if leaf in ("set_meta", "get_meta"):
        yield "data:app-meta", "writes" if leaf == "set_meta" else "reads"
    if name in ("files.state", "files.edit_state"):
        yield "data:run-state", "edits" if leaf == "edit_state" else "reads"
    if not call.args:
        return
    arg = call.args[0]
    if leaf in ("load_json", "save_json") and ast.unparse(arg).split(".")[-1] == "STATE_PATH":
        yield "data:run-state", "writes" if leaf == "save_json" else "reads"
    if leaf not in ("execute", "executemany"):
        return
    # Inspect only the literal prefix. Stop before any interpolated identifier.
    if isinstance(arg, ast.JoinedStr) and arg.values:
        arg = arg.values[0]
    if not isinstance(arg, ast.Constant) or not isinstance(arg.value, str):
        return
    sql = arg.value.lower().strip()
    match = re.match(r"(?:insert(?: or \w+)? into|replace into|delete from|update)\s+(\w+)\b", sql)
    if match and match[1] in TABLES:
        yield "data:" + TABLES[match[1]], "writes"
    if sql.startswith("select "):
        for table in re.findall(r"\b(?:from|join)\s+(\w+)\b", sql):
            if table in TABLES:
                yield "data:" + TABLES[table], "reads"


def python_edges(path, source, modules, data=False):
    package = path.rpartition("/")[0].replace("/", ".")
    tree = ast.parse(source, path)
    decorators = {dec for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                  for dec in fn.decorator_list}
    for node in ast.walk(tree):
        if data and isinstance(node, ast.With):
            for item in node.items:
                if ast.unparse(item.context_expr).split(".")[-1] == "STATE_EDIT_LOCK":
                    yield "data:run-state", "serializes", node.lineno
        if data and isinstance(node, ast.Call):
            for target, kind in data_edges(node):
                yield target, kind, node.lineno
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in modules:
                    yield modules[alias.name], "imports", node.lineno
        elif isinstance(node, ast.ImportFrom):
            prefix = node.module or ""
            if node.level:
                parent = package.split(".")[:len(package.split(".")) - node.level + 1]
                prefix = ".".join(filter(None, [*parent, prefix]))
            for alias in node.names:
                target = modules.get(prefix + "." + alias.name, modules.get(prefix))
                if target and target != path:
                    yield target, "wildcard" if alias.name == "*" else "imports", node.lineno
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant):
            name = ast.unparse(node.func)
            value = node.args[0].value
            if name in ("importlib.import_module", "__import__") and value in modules:
                yield modules[value], "dynamic", node.lineno
            if name == "DurableObject" and path == "jobwatcher/contracts.py":
                yield "data:" + value, "declares", node.lineno
            if node in decorators and re.fullmatch(r"(app|router)\.(get|post|put|patch|delete|api_route)", name):
                yield f"route:{name.split('.')[1]} {value}", "registers", node.lineno


def ui_edges(files):
    scripts = sorted(p for p in files if p.endswith((".ts", ".tsx")))
    raw = subprocess.check_output(["node", HERE / "ui-imports.mjs"], input=json.dumps(scripts), encoding="utf8")
    refs = json.loads(raw)
    for path in sorted(files):
        if path.endswith(".css"):
            for line, text in enumerate(Path(path).read_text("utf8").splitlines(), 1):
                match = re.match(r"""\s*@import\s+["']([^"']+)""", text)
                if match:
                    refs.append([path, match[1], "imports", line])
    aliases = json.loads(Path("ui/tsconfig.json").read_text())["compilerOptions"]["paths"]
    for path, spec, kind, line in refs:
        if not spec:
            raise ValueError(f"Check computed import at {path}:{line}")
        if spec.startswith("@/"):
            base = "ui/" + aliases["@/*"][0].replace("*", spec[2:])
        elif spec.startswith("."):
            base = posixpath.join(posixpath.dirname(path), spec)
        else:
            continue
        base = posixpath.normpath(base)
        for suffix in ("", ".ts", ".tsx", "/index.ts", "/index.tsx"):
            if base + suffix in files:
                yield path, base + suffix, kind, line
                break
        else:
            raise ValueError(f"Unresolved {spec} at {path}:{line}")


def reachable(start, links):
    seen, todo = set(), list(start)
    while todo:
        current = todo.pop()
        if current not in seen:
            seen.add(current)
            todo.extend(links.get(current, ()))
    return seen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--impact", nargs="+", metavar="PATH", help="report reverse reachability including tests")
    parser.add_argument("--output", type=Path, help="write an alternate snapshot, including for staged integration")
    parser.add_argument("--data", action="store_true", help="include direct storage calls and SQL prefixes")
    parser.add_argument("--check", action="store_true", help="verify the tracked graph without writing it")
    args = parser.parse_args()
    if args.check and (args.output or args.data or args.impact):
        parser.error("--check verifies the default snapshot only.")
    files = set(git("ls-files").splitlines())
    py = {p for p in files if p.endswith(".py") and ("/" not in p or p.startswith(("jobwatcher/", "tests/")))}
    ui = {p for p in files if p.startswith("ui/src/") and p.endswith((".ts", ".tsx", ".css"))}
    modules = {p[:-3].replace("/", ".").removesuffix(".__init__"): p for p in py}
    # Pytest places tests/ on the import path for these top-level test modules.
    test_modules = modules | {name[6:]: path for name, path in modules.items()
                              if name.startswith("tests.") and name.count(".") == 1}
    edges = set(ui_edges(ui))
    sizes = Counter()
    for path in sorted(py | ui):
        source = Path(path).read_text("utf-8-sig")
        group = "tests" if path.startswith("tests/") else Path(path).suffix
        sizes[group] += len(source.splitlines())
        if path in py:
            imports = test_modules if path.startswith("tests/") else modules
            edges.update((path, *row) for row in python_edges(path, source, imports, args.data))

    # Explicit non-import relationships. Locate the declaration again on each run.
    for path, needle, kind, target in [
        ("jobwatcher/maintenance.py", '/ "retired.py"', "launches", "jobwatcher/retired.py"),
        (".github/workflows/tests.yml", "npm run build", "builds", "ui/vite.config.ts"),
        ("pyproject.toml", "pathfinder =", "launches", "jobwatcher/desktop.py"),
        ("packaging/pathfinder.spec", "ui_dist", "packages", "jobwatcher/ui_dist"),
        ("ui/vite.config.ts", "outDir:", "builds", "jobwatcher/ui_dist"),
        ("jobwatcher/server.py", "UI_DIR =", "serves", "jobwatcher/ui_dist"),
        ("tests/test_published_updater.py", "update_archive_v1_10_0.py\"", "tests", "tests/published/update_archive_v1_10_0.py"),
    ]:
        lines = Path(path).read_text("utf8").splitlines()
        edges.add((path, target, kind, next(i for i, line in enumerate(lines, 1) if needle in line)))

    # How companies, boards, sources, scans and matches belong together, as company_graph.py declares it.
    domain = "jobwatcher/company_graph.py"
    declared = next(node for node in ast.parse(Path(domain).read_text("utf8")).body
                    if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "RELATIONS")
    for row in declared.value.elts:
        source, relation, target, saved = ast.literal_eval(row)
        edges.add(("domain:" + source, "domain:" + target, relation, row.lineno))
        edges.add((domain, "domain:" + source, "describes", row.lineno))
        edges.add((domain, "domain:" + target, "describes", row.lineno))
        edges.add(("domain:" + source, "data:" + saved, "saved-in", row.lineno))

    if args.impact:
        reverse = defaultdict(set)
        for src, dst, _, _ in edges:
            reverse[dst].add(src)
        unknown = set(args.impact) - files - reverse.keys()
        if unknown:
            parser.error(f"Unknown paths or IDs: {sorted(unknown)}")
        print(json.dumps({path: sorted(reachable([path], reverse) - {path})
                          for path in sorted(args.impact)}, indent=2))
        if not args.output:
            return

    prod = {p for p in py | ui if not p.startswith("tests/")}
    links = defaultdict(set)
    for src, dst, kind, line in edges:
        if src in prod and dst in prod:
            links[src].add(dst)
    closure = {p: reachable([p], links) for p in prod}
    groups = {tuple(sorted(q for q in closure[p] if p in closure[q])) for p in prod}
    roots = ["app.py", "job_watcher.py", "outreach.py", "jobwatcher/desktop.py",
             "jobwatcher/__init__.py", "jobwatcher/eval.py", "ui/src/main.tsx"]
    incoming = Counter(q for values in links.values() for q in values)
    summary = {
        "schema": 1, "branch": git("branch", "--show-current"),
        "sourceCommit": git("log", "-1", "--format=%H", "--", *sorted(py | ui)),
        "lines": dict(sorted(sizes.items())), "roots": roots,
        "wildcards": sum(kind == "wildcard" and src in prod for src, _, kind, _ in edges),
        "components": sorted(g for g in groups if len(g) > 1),
        "outsideRoots": sorted(prod - reachable(roots, links)),
        "fanIn": sorted(incoming.items(), key=lambda x: (-x[1], x[0]))[:10],
        "fanOut": sorted(((p, len(v)) for p, v in links.items()), key=lambda x: (-x[1], x[0]))[:10],
        "columns": ["source", "target", "kind", "line"],
    }
    # An integration worktree can include several branches beyond HEAD. Do not label
    # that snapshot as a clean commit or overwrite the tracked reference with it.
    changed = git("diff", "--name-only", "--no-renames", "HEAD", "--",
                  "*.py", "ui/src", "pyproject.toml", "packaging/pathfinder.spec",
                  ".github/workflows/tests.yml", "ui/vite.config.ts")
    reference = Path("docs/architecture/dependency-graph.json")
    target = args.output or reference
    if args.data:
        if target.resolve() == reference.resolve():
            parser.error("Use --impact or a separate --output for data edges.")
        summary["dataEvidence"] = "Static call and literal SQL prefix matches only"
    if changed:
        if target.resolve() == reference.resolve():
            parser.error("Commit source changes first or pass --output for a local snapshot.")
        summary["workingChanges"] = changed.splitlines()
    # One row per edge keeps diffs local. File paths and prefixed identifiers serve as node IDs.
    header = json.dumps(summary, indent=2)[:-2]
    rows = ",\n".join("    " + json.dumps(row) for row in sorted(edges))
    output = header + ',\n  "edges": [\n' + rows + '\n  ]\n}\n'
    generated = json.loads(output)
    if args.check:
        tracked = json.loads(reference.read_text(encoding="utf8"))
        # A checkout can change branch names without changing the source snapshot.
        if tracked | {"branch": generated["branch"]} != generated:
            parser.error("Stale dependency graph. Follow docs/architecture/README.md.")
        print(f"Verified {len(edges)} edges at {generated['sourceCommit']}")
        return
    target.write_text(output, encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
