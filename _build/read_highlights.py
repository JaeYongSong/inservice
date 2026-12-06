#!/usr/bin/env python3
"""List the user's highlighted passages (phone records) with question context and linked NR notes.
usage: ISN_KEY=… python3 _build/read_highlights.py --page PAGE.html --out hl.json [--done done_zones.json]
  --done: a JSON {zone: signature} of already-processed highlights; only new/changed zones are written.
Each item: zone, sig, kind(exp|stem|nsup|dspi|…|sum), qid, topic, stem, fragments (highlighted text), text (whole zone text,
first 1500 chars), notes (linked NR note keys from the app's EXTRA.qnote/nsup)."""
import argparse, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import read_records as rr, check_edit as ce
from playwright.sync_api import sync_playwright
ap = argparse.ArgumentParser(); ap.add_argument("--page", required=True); ap.add_argument("--out", required=True)
ap.add_argument("--done"); a = ap.parse_args()
repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
subprocess.run(["git", "-C", repo, "fetch", "-q", "--depth", "1", "origin", "+refs/heads/sync:refs/remotes/origin/sync"], check=True)
blob = subprocess.run(["git", "-C", repo, "show", "origin/sync:records.enc"], capture_output=True, check=True).stdout
rec = rr.open_records(blob, rr.site_key())
hl = {z: v for z, v in (rec.get("hl") or {}).items() if v}
sig = lambda v: ";".join(f"{h['s']}-{h['e']}" for h in sorted(v, key=lambda h: (h["s"], h["e"])))
done = json.load(open(a.done)) if a.done and os.path.exists(a.done) else {}
todo = {z: v for z, v in hl.items() if done.get(z) != sig(v)}
page = open(a.page, encoding="utf-8").read().split("\n")
ex = next(l for l in page if l.startswith("const EXTRA"))
E = json.loads(ex[ex.index("=") + 1:].strip().rstrip(";"))
out = []
with sync_playwright() as p:
    b = p.chromium.launch(); errs = []
    pg = ce.open_page(b, a.page, errs, "P")
    meta = pg.evaluate("""()=>{const o={}; for(const sid in CONTENT) CONTENT[sid].forEach((t,ti)=>(t.q||[]).forEach(q=>{const id=hsh(q.stem);
        if(!o[id]) o[id]={sec:sid,topic:t.t||t.title||t.ko||String(ti+1),stem:(q.disp||q.stem).replace(/<[^>]+>/g,'').slice(0,200)}}));
      const s={}; for(const sid in CONTENT) CONTENT[sid].forEach((t,ti)=>{s[sid+'|'+ti]=t.t||t.title||t.ko}); return {q:o,t:s}; }""")
    for z, v in sorted(todo.items()):
        parts = z.split("|")
        try: txt = pg.evaluate("([z,c])=>window.__zoneText(z,c)", [z, 0]).get("text") or ""
        except Exception: txt = ""
        frags = [re.sub(r"\s+", " ", txt[h["s"]:h["e"]]).strip() for h in v] if txt else []
        item = {"zone": z, "sig": sig(v), "kind": parts[1] if len(parts) > 1 else parts[0], "fragments": frags, "text": txt[:1500]}
        if parts[0] == "sum":
            item.update(kind="sum", topic=meta["t"].get(parts[1] + "|" + parts[2]), notes=[])
        elif parts[0] == "note":
            item.update(kind="note", notes=[parts[1]])
        else:
            m = meta["q"].get(parts[0], {}); ns = E.get("qnote", {}).get(parts[0]) or []
            if parts[1] == "nsup": ns = [n["k"] for n in E.get("nsup", {}).get(parts[0], [])][:1] or ns
            item.update(qid=parts[0], topic=m.get("topic"), stem=m.get("stem"), notes=ns)
        out.append(item)
json.dump({"all_sigs": {z: sig(v) for z, v in hl.items()}, "new": out}, open(a.out, "w"), ensure_ascii=False, indent=1)
print(f"highlights {len(hl)} · new/changed {len(out)}")
