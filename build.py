"""Build the STABS Risk Wiki from wiki-data.json.

    python3 build.py

All links between pages are automatic. Each risk is found by its title, and each control and
stakeholder by its title/name plus the "aliases" listed for it in wiki-data.json. Nothing in
the data says which page links where.
  * Markdown pages (risks/, controls/, stakeholders/, deprecated/, README.md) are linked here, at build time.
  * index.html links itself in the browser every time it loads. When served over http it reads
    wiki-data.json directly, so edits to the data show up on reload without rebuilding.
"""
import json, os, re, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
D = json.load(open(os.path.join(HERE, "wiki-data.json")))

def slug(t): return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
def title_rx(t):
    rx = re.escape(t)
    return (r"\b" if re.match(r"\w", t) else "") + rx + (r"\b" if re.search(r"\w$", t) else "")
def band(n): return next(b[2] for b in D["bands"] if b[0] <= n <= b[1])

# Under construction and stub notices come from D["site"]; whether a page is a stub comes from its own text.
STUB = D["site"].get("stub")
TEXT = {"risk": ["hazard", "controls", "additional"], "control": ["text"], "procedure": ["text"]}
def is_stub(p):
    f = TEXT.get(p["kind"])
    return bool(STUB and f) and (sum(len(re.findall(r"\w+", p["src"].get(x) or "")) for x in f) < STUB["minWords"]
                                 or any(m in (p["src"].get(x) or "") for m in STUB["markers"] for x in f))
CONSTRUCTION = [f"> **{D['site']['underConstruction']}**", ""] if D["site"].get("underConstruction") else []

# ---------- pages ----------
P = []  # every page that can be linked to, in link-priority order
for s in D["stakeholders"]:
    P.append(dict(kind="stakeholder", id="stakeholder-" + slug(s["name"]), title=s["name"], dir="stakeholders", src=s,
                  rx=[title_rx(s["name"])] + s["aliases"]))
for c in D["controls"]:
    P.append(dict(kind="control", id=slug(c["title"]), title=c["title"], dir="controls", src=c, rx=[title_rx(c["title"])] + c["aliases"]))
for c in D.get("procedures", []):
    P.append(dict(kind="procedure", id=slug(c["title"]), title=c["title"], dir="procedures", src=c, rx=[title_rx(c["title"])] + c["aliases"]))
for r in D["risks"]:
    P.append(dict(kind="risk", id=slug(r["title"]), title=r["title"], dir="risks", src=r, rx=[title_rx(r["title"])]))
ids = [p["id"] for p in P]
assert len(ids) == len(set(ids)), "two pages would share an address"
for i, p in enumerate(P): p["order"], p["crx"] = i, [re.compile(x, re.I) for x in p["rx"]]
BY = {p["id"]: p for p in P}

def find(text):
    """Non-overlapping mentions of any page in text: earliest first, then longest, then priority."""
    ms = sorted((m.start(), -(m.end() - m.start()), p["order"], m.end(), p["id"])
                for p in P for x in p["crx"] for m in x.finditer(text or "") if m.end() > m.start())
    out, end = [], 0
    for s, _, _, e, pid in ms:
        if s >= end: out.append((s, e, pid)); end = e
    return out

def fields(p):  # text fields of a page, in reading order
    s = p["src"]
    return {"risk": ["hazard", "who", "controls", "additional"], "control": ["text"], "procedure": ["text"], "stakeholder": ["description"],
            "deprecated": ["who", "controls", "additional"]}[p["kind"]], s

links = {}  # page id -> set of page ids it mentions (excluding itself)
for p in P:
    names, s = fields(p)
    links[p["id"]] = {pid for n in names for _, _, pid in find(s.get(n, "")) if pid != p["id"]}
back = {p["id"]: sorted((q for q in links if p["id"] in links[q]), key=lambda q: BY[q]["title"].lower()) for p in P}

risks = [p for p in P if p["kind"] == "risk"]
score = lambda r: r["src"]["likelihood"] * r["src"]["severity"]
RANKED = sorted(risks, key=lambda r: (-score(r), -r["src"]["severity"], r["title"].lower()))
rank = {r["id"]: i + 1 for i, r in enumerate(RANKED)}
ORDER = {"risk": RANKED, **{k: [p for p in P if p["kind"] == k] for k in ("control", "procedure", "stakeholder")}}

def involvement(sid):
    harmed = {r["id"] for r in risks if sid in {pid for _, _, pid in find(r["src"]["who"])}}
    named = {r["id"] for r in risks if any(sid == pid for n in ("hazard", "controls", "additional") for _, _, pid in find(r["src"].get(n, "")))}
    via = {r["id"] for r in risks if any(BY[c]["kind"] == "control" and sid in links[c] for c in links[r["id"]])}
    return harmed, named, via

# ---------- markdown ----------
def md_link(pid, here):
    p = BY[pid]; return f"[{p['title']}]({'' if here == '' else '../'}{p['dir']}/{p['id'].removeprefix('stakeholder-')}.md)"
def md_text(text, self_id, here, seen, all_=False):
    out, pos = [], 0
    for s, e, pid in find(text):
        if pid == self_id or (pid in seen and not all_): continue
        out += [text[pos:s], md_link(pid, here).replace(f"[{BY[pid]['title']}]", f"[{text[s:e]}]")]; pos = e; seen.add(pid)
    return "".join(out) + text[pos:]
li = lambda xs: "\n".join(f"- {x}" for x in xs) or "_None._"
def rating_md(s):
    n = s["likelihood"] * s["severity"]
    return [f"| {s['likelihood']} = {D['likelihood'][str(s['likelihood'])]} | {s['severity']} = {D['severity'][str(s['severity'])]} | **{n} ({band(n)})** |"]

out = HERE
for d in ("risks", "controls", "procedures", "stakeholders", "deprecated"):
    shutil.rmtree(os.path.join(out, d), ignore_errors=True); os.makedirs(os.path.join(out, d))

for p in P:
    s, seen, here = p["src"], set(), p["dir"]
    L = [f"# {p['title']}", "", f"> {p['kind'].title()} · [Back to index](../README.md)", "", *CONSTRUCTION,
         *([f"> {STUB['notice']}", ""] if is_stub(p) else [])]
    if p["kind"] == "risk":
        n = score(p)
        L += [f"**Category:** {s['category']} · **Rank:** {rank[p['id']]} of {len(risks)} · **Year implemented:** {s['implemented']} · **Last modified:** {s['modified']}", ""]
        if s["hazard"]: L += ["## Hazard", md_text(s["hazard"], p["id"], here, seen), ""]
        L += ["## Who may be harmed", md_text(s["who"], p["id"], here, set(), True), "",
              "## Controls", md_text(s["controls"], p["id"], here, seen), "",
              "## Risk rating", "", "| Likelihood (L) | Severity (S) | Rating (L × S) |", "|---|---|---|", *rating_md(s), ""]
        if s["additional"]: L += ["## Additional controls", md_text(s["additional"], p["id"], here, seen), ""]
    elif p["kind"] in ("control", "procedure"):
        L += [md_text(s["text"], p["id"], here, seen), ""]
    else:
        h, nm, via = involvement(p["id"]); allr = h | nm | via
        L += [md_text(s["description"], p["id"], here, seen), "", f"**Involved in {len(allr)} of {len(risks)} risks** "
              f"(may be harmed in {len(h)}, named in {len(nm)}, through controls in {len(via)}).", "",
              "## Involved in", li(md_link(r, here) for r in sorted(allr, key=lambda r: BY[r]["title"].lower())), ""]
    L += ["## What links here", li(md_link(q, here) for q in back[p["id"]]), ""]
    xs = ORDER[p["kind"]]; i = xs.index(p)   # previous / next page of the same kind
    pn = ([f"← {md_link(xs[i - 1]['id'], here)}"] if i else []) + ([f"{md_link(xs[i + 1]['id'], here)} →"] if i + 1 < len(xs) else [])
    L += ["---", " · ".join(pn), ""]
    open(os.path.join(out, p["dir"], p["id"].removeprefix("stakeholder-") + ".md"), "w").write("\n".join(L))

for dpr in D["deprecated"]:
    seen = set()
    L = [f"# {dpr['title']} (deprecated)", "", *CONSTRUCTION, f"> This entry is deprecated. It was part of the {dpr['implemented']} risk assessment and was removed in {dpr['deprecated']}. It is kept for reference only.", "",
         f"**Category:** {dpr['category']} · **Year implemented:** {dpr['implemented']} · **Last modified:** {dpr['modified']} · **Deprecated:** {dpr['deprecated']}", "",
         "## Who may be harmed", md_text(dpr["who"], None, "deprecated", set(), True), "",
         "## Controls", md_text(dpr["controls"], None, "deprecated", seen), "",
         "## Risk rating", "", "| Likelihood (L) | Severity (S) | Rating (L × S) |", "|---|---|---|", *rating_md(dpr), "",
         "## Additional controls", md_text(dpr["additional"], None, "deprecated", seen), ""]
    open(os.path.join(out, "deprecated", slug(dpr["title"]) + ".md"), "w").write("\n".join(L))

stake = [p for p in P if p["kind"] == "stakeholder"]
ctrls = [p for p in P if p["kind"] == "control"]
R = ["# " + D["site"]["title"], "", *CONSTRUCTION, D["site"]["subtitle"] + ". One page per risk, control and stakeholder. Links between pages are found automatically.", "",
     "## Risk rating", "", "Rating = Likelihood (1–5) × Severity (1–5).", "", "| Rating | Level |", "|---|---|",
     *[f"| {a}–{b} | {n} |" for a, b, n in D["bands"]], "",
     "## Risk register (ranked)", "", "| Rank | Risk | L | S | Rating | Category |", "|---|---|---|---|---|---|",
     *[f"| {rank[r['id']]} | {md_link(r['id'], '')} | {r['src']['likelihood']} | {r['src']['severity']} | {score(r)} ({band(score(r))}) | {r['src']['category']} |" for r in RANKED], ""]
for c in D["categories"]:
    R += [f"## {c}", "", li(f"{md_link(r['id'], '')} – {score(r)} ({band(score(r))})" for r in sorted(risks, key=lambda r: r["title"].lower()) if r["src"]["category"] == c), ""]
R += ["## Stakeholders", "", ", ".join(md_link(p["id"], "") for p in stake), "",
      "## Controls", "", li(f"{md_link(c['id'], '')} ({sum(BY[q]['kind'] == 'risk' for q in back[c['id']])} risks)" for c in ctrls), "",
      "## Procedures", "", li(md_link(p["id"], "") for p in P if p["kind"] == "procedure"), ""]
if STUB:
    R += ["## Stubs", "", f"Pages under {STUB['minWords']} words or still marked \"{STUB['markers'][0]}\". They leave this list once expanded.", "",
          li(md_link(p["id"], "") for p in sorted((p for p in P if is_stub(p)), key=lambda p: p["title"].lower())), ""]
open(os.path.join(out, "README.md"), "w").write("\n".join(R))

# ---------- html (links itself in the browser) ----------
html = open(os.path.join(HERE, "template.html")).read().replace("__DATA__", json.dumps(D, ensure_ascii=False).replace("</", "<\\/"))
open(os.path.join(out, "index.html"), "w").write(html)
print(f"{len(risks)} risks, {len(ctrls)} controls, {len(stake)} stakeholders, {len(D['deprecated'])} deprecated -> {out}")
