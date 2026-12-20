"""Export the read-only online demo: every dashboard API response as a JSON file.

Reads from a running server and writes into site/data/, which scripts/deploy_static.sh
copies next to the static build. Stats windows are computed as of the export time.

    python3 scripts/export_static.py [--base http://localhost:8100]
"""

import argparse
import json
import shutil
import urllib.parse
import urllib.request
from itertools import permutations
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "site" / "data"
DAYS = (1, 7, 14, 30)  # the Overview range buttons


def get(base: str, path: str, **params):
    qs = f"?{urllib.parse.urlencode(params)}" if params else ""
    with urllib.request.urlopen(f"{base}/api{path}{qs}", timeout=120) as r:
        return json.load(r)


def save(rel: str, data) -> None:
    path = OUT / f"{rel}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8100")
    base = ap.parse_args().base
    if OUT.exists():
        shutil.rmtree(OUT)
    projects = get(base, "/projects")
    save("projects", projects)
    traces = 0
    for p in (x["project"] for x in projects):
        for d in DAYS:
            save(f"stats/{p}-{d}", get(base, "/stats", project=p, days=d))
        rows, offset = [], 0
        while True:
            page = get(base, "/traces", project=p, include_evals="true", limit=200, offset=offset)
            rows += page["items"]
            offset += 200
            if offset >= page["total"]:
                break
        save(f"trace-lists/{p}", rows)
        for t in rows:
            save(f"traces/{t['id']}", get(base, f"/traces/{t['id']}"))
        traces += len(rows)
        prompts = get(base, "/prompts", project=p)
        save(f"prompts/{p}", prompts)
        for fam in prompts:
            for v in fam["versions"]:
                save(f"prompt-text/{v['hash']}", get(base, f"/prompts/{v['hash']}"))
        runs = get(base, "/eval-runs", project=p)
        save(f"runs-by-project/{p}", runs)
        for r in runs:
            save(f"eval-runs/{r['id']}", get(base, f"/eval-runs/{r['id']}"))
        for a, b in permutations([r["id"] for r in runs], 2):
            save(f"compare/{a}-{b}", get(base, "/eval-runs/compare", a=a, b=b))
    files = list(OUT.rglob("*.json"))
    print(f"{len(projects)} projects, {traces} traces, {len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
