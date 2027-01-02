"""Preview by default. Explicit --apply edits only the named series."""
import argparse
import json
from pathlib import Path
import subprocess
import urllib.request
from studies import studies

site = "https://pdixant.github.io/Pathfinder/"
marker = "<!-- pathfinder-evidence -->"


def gh(query, **fields):
    args = ["gh", "api", "graphql", "-f", "query=" + query]
    for k,v in fields.items():
        args.extend(["-F" if isinstance(v,int) else "-f",f"{k}={v}"])
    result = json.loads(subprocess.check_output(args))
    if result.get("errors"):
        raise RuntimeError(result["errors"])
    return result["data"]


def read(n):
    return gh('query($n:Int!){repository(owner:"PDixant",name:"Pathfinder"){discussion(number:$n){id title body}}}',n=n)["repository"]["discussion"]


def revise(n, body):
    title,status,u,rows,note,_ = studies[n-227]
    text = body.replace("\r\n","\n")
    if marker in text:
        return body
    head,sep,tail = text.partition("## ")
    if not sep or "at a glance" not in tail.splitlines()[0].lower():
        raise ValueError(f"Unexpected heading in #{n}")
    lines = tail.splitlines(keepends=True)
    end = next(i for i,line in enumerate(lines) if i and (line.startswith("## ") or line.strip()=="---"))
    old = "".join(lines[:end])
    if old.count("```")%2 or "Evidence status" not in old:
        raise ValueError(f"Unexpected intro in #{n}")
    alt = ". ".join(f"{k} {v[0]} to {v[1]} {u}" if u else f"{k} {v}" for k,v in rows.items())
    return head + marker + f"""
## {title}

**{status}** · January 2027

<a href="{site}#{n}">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="{site}{n}-dark.svg">
  <img src="{site}{n}-light.svg" alt="{alt}" width="720">
</picture>
</a>

{note}

[Explore interactive results ↗]({site}#{n})

<details>
<summary>Original measurements and context</summary>

## {old.strip()}

</details>

""" + "".join(lines[end:])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--number",type=int,choices=range(227,245))
    args = parser.parse_args()
    pending = {}
    folder = Path("discussion-review")
    folder.mkdir(exist_ok=True)
    for n in ([args.number] if args.number else range(227,245)):
        d = read(n)
        if not d["title"].startswith("PathFinder engineering |"):
            raise ValueError(n)
        new = revise(n,d["body"])
        if new != d["body"]:
            pending[n] = d,new
            for suffix,body in [("original",d["body"]),("preview",new)]:
                (folder/f"{n}-{suffix}.md").write_bytes(body.encode())
    print("Planned changes",list(pending))
    if not args.apply:
        return
    for name in ["index.html"]+[f"{n}-{t}.svg" for n in pending for t in ["light","dark"]]:
        with urllib.request.urlopen(site+name,timeout=15) as response:
            if response.read() != (Path(__file__).parent/"public"/name).read_bytes():
                raise RuntimeError(f"Deployment mismatch for {name}")
    for n,(d,new) in pending.items():
        if read(n) != d:
            raise RuntimeError(f"Discussion #{n} changed")
        gh("mutation($id:ID!,$body:String!){updateDiscussion(input:{discussionId:$id,body:$body}){discussion{id}}}",id=d["id"],body=new)
        if read(n)["body"].replace("\r\n","\n") != new.replace("\r\n","\n"):
            raise RuntimeError(f"Verify #{n}")
        print("Updated",n)


if __name__=="__main__":
    main()
