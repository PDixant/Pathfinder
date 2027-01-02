from pathlib import Path
from html import escape
from studies import studies

root = Path(__file__).parent
out = root / "charts"
out.mkdir(exist_ok=True)
assert len(studies) == 18
data = dict(enumerate(studies, 227))
for n, (title, status, unit, rows, note, prs) in data.items():
    assert rows and (not unit or all(a > 0 and 0 <= b <= a for a,b in rows.values()))
    for theme, bg, ink, muted, track, accent in [
        ("light","#ffffff","#182422","#50625f","#e8efed","#09786a"),
        ("dark","#0d1117","#ecf5f3","#a5b6b5","#253334","#5ed4bc")
    ]:
        h = 126 + len(rows)*62
        svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 720 {h}" width="720" height="{h}" font-family="Arial, sans-serif"><rect width="720" height="{h}" rx="14" fill="{bg}"/>']

        def label(x,y,s,size=19,color=ink,align="start"):
            svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{align}">{escape(s)}</text>')

        label(22,29,f"PATHFINDER   /   #{n}     ·     JAN 2027",15,muted)
        label(698,29,status,16,muted,"end")
        label(22,70,title,26)
        if unit:
            label(698,70,"Reduction",16,muted,"end")
        for i,(name,v) in enumerate(rows.items()):
            y = 112+i*62
            label(22,y,name)
            if unit:
                a,b = v
                reduction = (a-b)/a
                label(576,y,f"{a} → {b} {unit}",17,muted,"end")
                label(698,y,f"{reduction:.1%}",19,accent,"end")
                for w,c in [(676,track),(676*reduction,accent)]:
                    svg.append(f'<rect x="22" y="{y+14}" width="{w:.2f}" height="10" rx="5" fill="{c}"/>')
            else:
                label(698,y,v,20,accent,"end")
        label(22,h-15,"Local synthetic workloads" if n==244 else "Engineering evidence",15,muted)
        (out/f"{n}-{theme}.svg").write_bytes(("".join(svg)+"</svg>\n").encode())

gallery = ["# Discussion previews", "", "January 2027 · Select a discussion number to read the source.", ""]
for n, (title, status, unit, rows, note, prs) in reversed(data.items()):
    gallery.extend([
        f'## [#{n}](https://github.com/PDixant/Pathfinder/discussions/{n}) · {title}', '',
        '<picture>', f'  <source media="(prefers-color-scheme: dark)" srcset="charts/{n}-dark.svg">',
        f'  <img src="charts/{n}-light.svg" width="720" alt="{escape(title)}">',
        '</picture>', '', note, ''
    ])
(root/'preview.md').write_bytes('\n'.join(gallery).encode())
