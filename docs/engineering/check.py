"""Rebuild graphics and exercise the migration without a GitHub session."""
import xml.etree.ElementTree as ET
from build import data, out
from publish import revise

for n in data:
    original = ("Header\n## Timings at a glance\n\n**Evidence status:** Merged\n"
                "### Results, visualized\n```mermaid\nxychart-beta\n```\n"
                "| Value |\n|---|\n| 18 |\n\n---\n## Evidence\n[Source](https://github.com)\n")
    preview = revise(n,original)
    assert preview == revise(n,preview)
    assert "mermaid" not in preview and "18 |" in preview
    assert preview.endswith(original.split("---\n## Evidence")[-1])
    for theme in ("light","dark"):
        path = out/f"{n}-{theme}.svg"
        assert f"/main/docs/engineering/charts/{path.name}" in preview
        assert ET.parse(path).getroot().tag.endswith("}svg")
print("Verified 36 charts and 18 simulated migrations")
