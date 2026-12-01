#!/usr/bin/env python3
"""Publish the public BenchFuzz preprint on Zenodo whenever the draft version goes up.

main.tex carries a line "Draft vX.Y --- Month YYYY".  When a push to main
raises that number above the newest version on Zenodo, the paper is built in
its public form (no university affiliation, links to private repositories
removed, DOI on page one) and published as a new version of the existing
Zenodo record, so https://doi.org/10.5281/zenodo.<CONCEPT_ID> always points
at the newest one.  Ordinary pushes that keep the same version do nothing.

Sub-commands (run in this order by .github/workflows/public-preprint.yml):
  select   decide what to publish; writes GitHub step outputs
  prepare  create the Zenodo draft, reserve its DOI, write the public sources
  check    check the compiled PDF for anything that must stay private
  publish  set metadata, upload the PDF and publish
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

SYD = ZoneInfo("Australia/Sydney")

ZENODO = os.environ.get("ZENODO_URL", "https://zenodo.org").rstrip("/")
CONCEPT_ID = os.environ.get("ZENODO_CONCEPT_ID", "24692220")  # doi:10.5281/zenodo.24692220 (all versions)
TOKEN = os.environ.get("ZENODO_TOKEN", "").strip()  # pasted secrets often end in a newline
DRY_RUN = os.environ.get("DRY_RUN", "false").lower() == "true" or not TOKEN
BUILD = Path(os.environ.get("BUILD_DIR", "public_build"))
STATE = BUILD / "state.json"
PDF_NAME = "Dalvi_BenchFuzz_preprint_{ver}.pdf"

AFFILIATION = "Independent researcher, Sydney, Australia"
UPDATED = "updated " + datetime.now(SYD).strftime("%-d %B %Y")
ARTIFACT_TEXT = (
    "\\section*{Artifact}\n{\\sloppy\nThe code, result logs and the generator of every table and figure "
    "are available from the author on request.\\par}\n\n"
)
# Anything matching these must never appear in the public PDF.
FORBIDDEN = [r"University\s+of\s+Sydney", r"\bUSYD\b", r"capstone",
             r"School\s+of\s+Electrical\s+and\s+Computer"]

VER_RE = re.compile(r"Draft\s+v(\d+(?:\.\d+)*)")


# ---------------------------------------------------------------- helpers
def sh(*args, **kw):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kw).stdout


def vtuple(v):
    return tuple(int(x) for x in v.split("."))


def output(**kv):
    path = os.environ.get("GITHUB_OUTPUT")
    lines = "".join(f"{k}={v}\n" for k, v in kv.items())
    if path:
        with open(path, "a") as f:
            f.write(lines)
    print(lines, end="")


def api(method, path, body=None, raw=None, ctype="application/json"):
    url = path if path.startswith("http") else f"{ZENODO}{path}"
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", ctype)
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            txt = r.read().decode() or "{}"
            return json.loads(txt)
    except urllib.error.HTTPError as e:
        sys.exit(f"Zenodo {method} {url} failed: HTTP {e.code}\n{e.read().decode()[:2000]}")


def find_tex():
    """The paper's main.tex: the tracked main.tex that has a 'Draft vX' line."""
    for p in sorted(sh("git", "ls-files", "*main.tex").split()):
        if VER_RE.search(Path(p).read_text(errors="ignore")):
            return p
    sys.exit("No main.tex with a 'Draft vX.Y' line found")


def version_at(commit, tex):
    try:
        m = VER_RE.search(sh("git", "show", f"{commit}:{tex}"))
    except subprocess.CalledProcessError:
        return None
    return m.group(1) if m else None


def published_version():
    """(record id, version, commit it was built from) of the newest public version."""
    if os.environ.get("ZENODO_PUBLISHED_OVERRIDE"):  # local testing only, e.g. "24692221:0.4"
        rid, v = os.environ["ZENODO_PUBLISHED_OVERRIDE"].split(":")
        return rid, v, ""
    res = api("GET", f"/api/records?q=conceptrecid:{CONCEPT_ID}&all_versions=true&size=100&sort=mostrecent")
    hits = (res.get("hits") or {}).get("hits") or []
    if not hits:
        sys.exit(f"No published record found for concept {CONCEPT_ID}")
    h = max(hits, key=lambda h: h.get("created", ""))
    md = h.get("metadata") or {}
    m = re.search(r"(\d+(?:\.\d+)*)", md.get("version", "") or "")
    c = re.search(r"commit ([0-9a-f]{7,40})", md.get("notes", "") or "")
    return h["id"], (m.group(1) if m else "0"), (c.group(1) if c else "")


def save_state(**kv):
    BUILD.mkdir(parents=True, exist_ok=True)
    st = json.loads(STATE.read_text()) if STATE.exists() else {}
    st.update(kv)
    STATE.write_text(json.dumps(st, indent=1))
    return st


def load_state():
    return json.loads(STATE.read_text())


# ---------------------------------------------------------------- select
def cmd_select():
    if TOKEN:  # fail early, and on dry runs too, if the secret is missing scopes or expired
        api("GET", "/api/deposit/depositions?size=1")
        print("ZENODO_TOKEN accepted by Zenodo")
    else:
        print("No ZENODO_TOKEN secret: build and check only")
    tex = find_tex()
    paper_dir = str(Path(tex).parent)
    current = version_at("HEAD", tex)
    head = sh("git", "log", "-1", "--format=%H", "--", paper_dir).strip()
    latest_id, pub, pub_commit = published_version()
    forced = os.environ.get("FORCE_VERSION", "").strip().lstrip("v")
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    today = datetime.now(SYD).strftime("%Y-%m-%d")
    changed = not (pub_commit and head.startswith(pub_commit))

    if forced:
        commit = next((c for c in sh("git", "log", "--format=%H", "--", tex).split()
                       if version_at(c, tex) == forced), None)
        if not commit:
            sys.exit(f"Version v{forced} never appears in {tex}")
        target = forced
    elif vtuple(current) > vtuple(pub):
        target, commit = current, head          # new draft number: publish straight away
    elif event == "push":
        output(publish="false")
        print(f"Same draft number (v{current}); content updates are published by the daily run")
        return
    elif changed:
        target, commit = current, head          # daily / manual run: paper changed since last publish
    else:
        output(publish="false")
        print(f"Zenodo already has v{pub} built from {pub_commit[:10]}. Nothing to do.")
        return

    label = f"v{target}" if vtuple(target) > vtuple(pub) else f"v{target} ({today})"
    print(f"Paper at v{current} ({head[:10]}); Zenodo has v{pub} ({pub_commit[:10] or 'unknown commit'}); "
          f"publishing {label} from {commit[:10]}")
    save_state(tex=tex, version=target, label=label, commit=commit, latest_id=latest_id)
    output(publish="true", version=label.replace(" ", "_").replace("(", "").replace(")", ""), commit=commit,
           texdir=str(BUILD / "src" / Path(tex).parent), pdf=PDF_NAME.format(ver=f"v{target}"))


# ---------------------------------------------------------------- prepare
def repo_is_public(url):
    """True if a GitHub repository link opens for anyone (private repositories answer 404)."""
    repo = url.split("github.com/", 1)[1].rstrip(".")
    try:
        with urllib.request.urlopen(f"https://api.github.com/repos/{repo}", timeout=30) as r:
            return r.status == 200
    except Exception:
        return False


def make_public(src, doi):
    s = src
    s, n1 = re.subn(r"(\\IEEEauthorblockA\{)[^\n]*?\\\\", lambda m: m.group(1) + AFFILIATION + "\\\\", s, count=1)
    s, n2 = re.subn(r"Draft\s+(v[\d.]+)\s*---\s*([^}\n]*?)\s*\}\}",
                    lambda m: f"Preprint, draft {m.group(1)} --- {UPDATED or m.group(2)} --- doi:{doi}}}}}", s, count=1)
    private = [u for u in set(re.findall(r"github\.com/HumourousTree/[A-Za-z0-9_.-]+", s)) if not repo_is_public(u)]
    a = s.find("\\section*{Artifact}") if private else -1
    b = s.find("\\begin{thebibliography}")
    if a != -1 and b > a:
        s = s[:a] + ARTIFACT_TEXT + s[b:]
    left = [u for u in private if u in s]
    if left:
        sys.exit(f"Links to private repositories remain outside the Artifact section: {left}")
    if not (n1 and n2):
        sys.exit("Could not find the author affiliation or the 'Draft vX --- date' line to rewrite")
    return s


def cmd_prepare():
    st = load_state()
    tex, commit, ver = st["tex"], st["commit"], st["version"]
    if DRY_RUN:
        draft_id, doi = "DRYRUN", "10.5281/zenodo.DRYRUN"
    else:
        mine = api("GET", f"/api/deposit/depositions?q=conceptrecid:{CONCEPT_ID}&all_versions=true&size=100")
        open_drafts = [d for d in (mine if isinstance(mine, list) else []) if d.get("state") == "unsubmitted"]
        if open_drafts:  # left over from a run that failed before publishing: reuse it
            draft = api("GET", f"/api/deposit/depositions/{open_drafts[0]['id']}")
        else:
            dep = api("POST", f"/api/deposit/depositions/{st['latest_id']}/actions/newversion")
            draft = api("GET", dep["links"]["latest_draft"])
        draft_id = draft["id"]
        md = draft.get("metadata", {})
        doi = (md.get("prereserve_doi") or {}).get("doi") or draft.get("doi") or md.get("doi")
        if not doi:
            sys.exit("Zenodo did not reserve a DOI for the draft")
    print(f"Draft {draft_id}, reserved DOI {doi}")

    # export the paper directory exactly as it was at that commit
    src = BUILD / "src"
    shutil.rmtree(src, ignore_errors=True)
    src.mkdir(parents=True)
    texdir = str(Path(tex).parent)
    archive = subprocess.run(["git", "archive", commit, texdir], check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(src)], input=archive, check=True)
    p = src / tex
    p.write_text(make_public(p.read_text(), doi))
    # no other source file in the build may carry private links either
    for f in (src / texdir).rglob("*.tex"):
        txt = f.read_text(errors="ignore")
        for pat in FORBIDDEN:
            if re.search(pat, txt, re.I):
                sys.exit(f"{f} contains '{pat}', refusing to publish")
    save_state(draft_id=draft_id, doi=doi)


# ---------------------------------------------------------------- check
def pdf_text(pdf, *opts):
    return sh("pdftotext", *opts, str(pdf), "-")


def cmd_check(pdf):
    txt = pdf_text(pdf)
    bad = [p for p in FORBIDDEN if re.search(p, txt, re.I)]
    if bad:
        sys.exit(f"Public PDF still contains {bad}; not publishing")
    st = load_state()
    if st["doi"] not in txt.replace("\n", ""):
        sys.exit("DOI is missing from the PDF")
    print("Public PDF passed the privacy check")


# ---------------------------------------------------------------- publish
def latex_title(src):
    i = src.find("\\title{")
    if i < 0:
        return None
    j, depth = i + len("\\title{"), 1
    k = j
    while depth and k < len(src):
        depth += {"{": 1, "}": -1}.get(src[k], 0)
        k += 1
    t = src[j:k - 1]
    t = re.sub(r"\\\\\s*", " \u2014 ", t)
    t = re.sub(r"\\(large|Large|small|normalsize|bfseries|itshape)\b", "", t)
    t = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", t)
    t = t.replace("~", " ").replace("{", "").replace("}", "").replace("--", "\u2013")
    return re.sub(r"\s+", " ", t).strip()


def pdf_abstract(pdf):
    first = pdf_text(pdf, "-raw", "-f", "1", "-l", "1")
    whole = set(re.findall(r"[A-Za-z]+", pdf_text(pdf, "-raw")))
    m = re.search(r"Abstract\s*[\u2014-]+\s*(.*?)\s*Index Terms", first, re.S)
    if not m:
        return None
    a = m.group(1)

    def join(mt):  # keep real hyphens, drop line-break hyphenation
        left, right = mt.group(1), mt.group(2)
        return left + right if (left + right) in whole else left + "-" + right
    a = re.sub(r"([A-Za-z]+)-\n([A-Za-z]+)", join, a)
    a = re.sub(r"(\d)-\n(\d)", r"\1-\2", a)
    return re.sub(r"\s*\n\s*", " ", a).strip()


def cmd_publish(pdf):
    st = load_state()
    pdf = Path(pdf)
    src = (BUILD / "src" / st["tex"]).read_text()
    title, abstract = latex_title(src), pdf_abstract(pdf)
    print("Title:", title)
    print("Abstract:", (abstract or "")[:200], "...")
    if DRY_RUN:
        print("Dry run (no ZENODO_TOKEN secret or dry_run=true): nothing sent to Zenodo")
        return
    rid = st["draft_id"]
    draft = api("GET", f"/api/deposit/depositions/{rid}")
    md = {k: v for k, v in draft["metadata"].items() if k not in ("doi", "relations", "prereserve_doi")}
    if isinstance(md.get("license"), dict):
        md["license"] = md["license"].get("id")
    md["version"] = st.get("label", f"v{st['version']}")
    md["notes"] = f"Built from commit {st['commit']} of the author's paper repository."
    md["publication_date"] = datetime.now(SYD).strftime("%Y-%m-%d")
    if title:
        md["title"] = title
    if abstract:
        md["description"] = f"<p>{abstract}</p>"
    api("PUT", f"/api/deposit/depositions/{rid}", {"metadata": md})

    # replace the file carried over from the previous version with the new PDF
    for f in draft.get("files", []):
        api("DELETE", f"/api/deposit/depositions/{rid}/files/{f['id']}")
    api("PUT", f"{draft['links']['bucket']}/{pdf.name}", raw=pdf.read_bytes(), ctype="application/octet-stream")
    rec = api("POST", f"/api/deposit/depositions/{rid}/actions/publish")
    print(f"Published v{st['version']}: https://doi.org/{st['doi']} "
          f"(always-latest link: {ZENODO}/records/{CONCEPT_ID}/latest)")
    s = os.environ.get("GITHUB_STEP_SUMMARY")
    if s:
        with open(s, "a") as f:
            f.write(f"Published **v{st['version']}** of the public preprint: https://doi.org/{st['doi']}\n")
    return rec


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:] or ["select"]
    {"select": cmd_select, "prepare": cmd_prepare,
     "check": lambda: cmd_check(rest[0]), "publish": lambda: cmd_publish(rest[0])}[cmd]()
