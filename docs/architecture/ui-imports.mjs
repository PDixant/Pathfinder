/** Extract module references with the parser shipped with our locked Vite build. */
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const require = createRequire(new URL("../../ui/package.json", import.meta.url));
const { parseSync } = await import(pathToFileURL(require.resolve("rolldown/utils")));
const edges = [];
for (const file of JSON.parse(readFileSync(0, "utf8"))) {
  const text = readFileSync(file, "utf8");
  const { program, errors } = parseSync(file, text);
  if (errors.length) throw new Error(file + JSON.stringify(errors));
  function visit(node) {
    if (!node || typeof node !== "object") return;
    if (node.source && ["ImportDeclaration", "ImportExpression", "ExportNamedDeclaration", "ExportAllDeclaration"].includes(node.type)) {
      const kind = node.type === "ImportExpression" ? "dynamic"
        : (node.importKind ?? node.exportKind) === "type" ? "type"
        : node.type.startsWith("Export") ? "reexports" : "imports";
      edges.push([file, node.source.value, kind, text.slice(0, node.start).split("\n").length]);
    }
    for (const child of Object.values(node)) visit(child);
  }
  visit(program);
}
console.log(JSON.stringify(edges));
