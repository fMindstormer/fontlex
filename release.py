#!/usr/bin/env python3
"""Gather a release's files, check them, and draft its notes.

    python release.py 0.5.5                 # build/release-0.5.5/ and its notes
    python release.py 0.5.5 --draft         # then the draft release on GitHub

1. Packs the Relaxed Math demo (math/package_demo.py), copies it, the fonts
   in build/ and the licenses into build/release-<version>/, and writes
   SHA256SUMS.txt there. If no release has the Reading Hints extension's
   version (extension/manifest.json) yet, it packs the extension too
   (extension/package.py) and adds its two zips.
2. Checks that the fonts and pages are the commit's, that the zip's page and
   fonts are the repository's and that its README names the version and the
   commit.
3. Compares every file with the previous release's (the digests GitHub keeps
   for its assets) and each changed font with the previous tag's build/:
   glyphs, lookups and sizes.
4. Writes build/release-<version>/notes.md, unless it is there already: the
   parts that follow from the files (the changed fonts' numbers, what is
   unchanged, the file table, the commit and its CI runs), and TODO lines
   for what a person has to write.
5. With --draft, after the notes have no TODO left and every CI run of the
   commit succeeded: creates the draft release, tagged v<version> at the
   commit, with the files and the notes, and checks the uploaded files'
   digests and the notes. If the version's draft is there already, it checks
   that draft instead of making another. Publishing stays a person's step:
   gh release edit v<version> --draft=false
"""

import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LICENSES = {"LICENSE.txt": "LICENSE", "OFL-JetBrainsMono.txt": "fonts/OFL.txt",
            "OFL-NotoSans.txt": "fonts/OFL-NotoSans.txt",
            "CMUDICT-LICENSE.txt": "english/lexicon/CMUDICT-LICENSE.txt"}
DEMO = "fontlex-relaxed-math-demo"
EXTENSION = "fontlex-reading-hints"
# The file table's rows, in this order; a font not listed gets a TODO row.
GROUPS = [
    (["Fontlex-RelaxedMath"], "math as typed in plain text"),
    (["Fontlex-Math"], "a small LaTeX subset"),
    ([DEMO], "the Relaxed Math demo, to open from disk"),
    (["Fontlex-English", "Fontlex-French", "Fontlex-English-Syllables"],
     "pronunciation hints and syllables for learners"),
    (["Fontlex-Markdown", "Fontlex-MarkdownSans"],
     "GitHub Flavored Markdown, line by line, monospaced and proportional"),
    (["Fontlex-Python", "Fontlex-JavaScript"], "syntax highlighting"),
    (["Fontlex-German", "Fontlex-French-Genders", "Fontlex-German-Syllables"],
     "German and French noun genders, and German syllables for learning to read"),
]
CI = ("Checks", "Browsers", "DirectWrite")


def run(*args, check=True):
    return subprocess.run(args, cwd=ROOT, check=check, capture_output=True, text=True).stdout.strip()


def gh_json(*args):
    return json.loads(run("gh", *args))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def stem(name):
    """The font or zip a file belongs to: Fontlex-Math.ttf -> Fontlex-Math."""
    if name.startswith(DEMO):
        return DEMO
    return name.rsplit(".", 1)[0]


def display(font):
    """Fontlex-RelaxedMath -> Relaxed Math, Fontlex-English-Syllables -> English Syllables."""
    import re as _re
    return _re.sub(r"(?<=[a-z])(?=[A-Z])", " ", font.removeprefix("Fontlex-")).replace("-", " ").replace("Java Script", "JavaScript")


def font_numbers(data):
    from fontTools.ttLib import TTFont
    f = TTFont(io.BytesIO(data), lazy=True)
    count = lambda tag: f[tag].table.LookupList.LookupCount if tag in f else 0
    return {"glyphs": len(f.getGlyphOrder()), "GSUB": count("GSUB"), "GPOS": count("GPOS")}


def extension_zips(version):
    """The Reading Hints extension's zips: for Chromium browsers, for Firefox."""
    return [f"{EXTENSION}-{version}.zip", f"{EXTENSION}-{version}-firefox.zip"]


def extension_release(repo):
    """The extension's version, and the first published release that has
    its zip (None if none has)."""
    version = json.loads((ROOT / "extension" / "manifest.json").read_text())["version"]
    tags = [r["tag_name"] for r in gh_json("api", f"repos/{repo}/releases?per_page=100")      # newest first
            if not r["draft"] and any(a["name"] == extension_zips(version)[0] for a in r["assets"])]
    return version, (tags[-1] if tags else None)


def gather(version, out, extension=None):
    """Pack the demo, and the extension if given its version, copy
    everything into out, return {name: bytes}."""
    if run("git", "status", "--porcelain", "--", "build", "math/relaxed.html", "math/demo.html"):
        sys.exit("build/ or a demo page differs from the commit: commit them first")
    subprocess.run([sys.executable, "math/package_demo.py", version], cwd=ROOT, check=True)
    if extension:
        subprocess.run([sys.executable, "extension/package.py"], cwd=ROOT, check=True)
    if out.exists():
        for p in out.iterdir():
            if p.name not in ("notes.md", "notes.body.md"):
                p.unlink()
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for p in sorted((ROOT / "build").glob("Fontlex-*.ttf")) + sorted((ROOT / "build").glob("Fontlex-*.woff2")):
        files[p.name] = p.read_bytes()
    files[f"{DEMO}-{version}.zip"] = (ROOT / "build" / f"{DEMO}-{version}.zip").read_bytes()
    for name in extension_zips(extension) if extension else []:
        files[name] = (ROOT / "build" / name).read_bytes()
    for name, src in LICENSES.items():
        files[name] = (ROOT / src).read_bytes()
    for name, data in files.items():
        (out / name).write_bytes(data)
    sums = "".join(f"{sha256(files[n])}  {n}\n" for n in sorted(files))
    (out / "SHA256SUMS.txt").write_text(sums)
    files["SHA256SUMS.txt"] = sums.encode()
    return files


def check_zip(version, commit, data):
    """Problems with the demo zip: its page and fonts must be the repository's."""
    problems = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        inside = {n.split("/", 1)[1]: z.read(n) for n in z.namelist()}
    for name, src in (("index.html", "math/relaxed.html"), ("Fontlex-RelaxedMath.ttf", "build/Fontlex-RelaxedMath.ttf"),
                      ("Fontlex-RelaxedMath.woff2", "build/Fontlex-RelaxedMath.woff2")):
        if inside.get(name) != (ROOT / src).read_bytes():
            problems.append(f"the zip's {name} isn't {src}")
    readme = inside.get("README.txt", b"").decode()
    if f"Relaxed Math {version}\n" not in readme or commit not in readme:
        problems.append("the zip's README doesn't name the version and the commit")
    return problems


def compare(files, repo, previous):
    """{name: 'same' | 'changed' | 'new'} against the previous release's assets,
    and the names it had that this one hasn't."""
    old = {a["name"]: a["digest"].split(":", 1)[1]
           for a in gh_json("api", f"repos/{repo}/releases/tags/{previous}")["assets"]}
    status = {}
    for name, data in files.items():
        if name == "SHA256SUMS.txt" or name.startswith(DEMO):
            status[name] = "changed" if name.startswith(DEMO) else "same"
            continue
        status[name] = "new" if name not in old else ("same" if old[name] == sha256(data) else "changed")
    gone = [n for n in old if n not in files and not n.startswith(DEMO)]
    return status, gone


def numbers_table(fonts, files, previous):
    """Markdown rows for each changed font: before (the previous tag's build/) and after."""
    rows = ["| | " + " | ".join(f"Fontlex {display(f)}" for f in fonts) + " |",
            "|---|" + "---|" * len(fonts)]
    cells = {k: [] for k in ("Glyphs", "GSUB lookups", "GPOS lookups", "TTF", "WOFF2")}
    for f in fonts:
        new = font_numbers(files[f + ".ttf"])
        try:
            old_ttf = subprocess.run(["git", "show", f"{previous}:build/{f}.ttf"], cwd=ROOT, check=True,
                                     capture_output=True).stdout
            old_woff2 = int(run("git", "cat-file", "-s", f"{previous}:build/{f}.woff2"))
            old = font_numbers(old_ttf)
        except subprocess.CalledProcessError:
            old_ttf, old_woff2, old = None, None, None
        def arrow(a, b, mb=False):
            fmt = (lambda v: f"{v / 1e6:.2f} MB") if mb else (lambda v: f"{v:,}")
            return fmt(b) if a is None else f"{fmt(a)} → {fmt(b)}"
        cells["Glyphs"].append(arrow(old and old["glyphs"], new["glyphs"]))
        cells["GSUB lookups"].append(arrow(old and old["GSUB"], new["GSUB"]))
        cells["GPOS lookups"].append(arrow(old and old["GPOS"], new["GPOS"]))
        cells["TTF"].append(arrow(old_ttf and len(old_ttf), len(files[f + ".ttf"]), True))
        cells["WOFF2"].append(arrow(old_woff2, len(files[f + ".woff2"]), True))
    return rows + [f"| {k} | " + " | ".join(v) + " |" for k, v in cells.items()]


def ci_runs(repo, commit):
    runs = gh_json("run", "list", "--repo", repo, "--branch", "main", "--commit", commit, "--limit", "20",
                   "--json", "databaseId,workflowName,status,conclusion")
    latest = {}
    for r in runs:                      # newest first
        latest.setdefault(r["workflowName"], r)
    return latest


def notes(version, commit, repo, files, status, previous, runs, extension):
    fonts = sorted({stem(n) for n in files if n.endswith(".ttf")})
    changed = [f for f in fonts if status[f + ".ttf"] != "same" or status[f + ".woff2"] != "same"]
    unchanged = [f for f in fonts if f not in changed]
    licenses_same = all(status[n] == "same" for n in LICENSES)
    zipname = f"{DEMO}-{version}.zip"
    lines = ["TODO: one or two sentences on what this release brings.", ""]
    if changed:
        lines += ["### Changed fonts", "",
                  f"Before ({previous}) and after, from each font's tables:", ""]
        lines += numbers_table(changed, files, previous)
        lines += ["", "TODO: a section for each changed font: what changed, and why; HarfBuzz ms per "
                  "character if shaping changed.", ""]
    lines += ["### Tested", "", "TODO: what was checked, in which engines and browsers, with counts.", "",
              f"### Try it: `{zipname}`", "",
              "Unzip it and open `index.html` in Chrome, Edge, Firefox or Safari, and type into the box. "
              "The page carries the font inside, so it opens from disk with no server. The zip also has:",
              "- the font as TTF and WOFF2;",
              "- a stylesheet for using it on your own site (with `word-break: keep-all`, which Safari needs);",
              "- a README and the licenses.", "",
              "Or try it online: [Relaxed Math](https://fmindstormer.github.io/fontlex/relaxed-math.html#try).", "",
              "### Unchanged", "", f"Every other file is byte for byte {previous.lstrip('v')}'s:"]
    names = ", ".join(display(f) for f in unchanged)
    lines += [f"- Fontlex {names}" + (";" if licenses_same else "") if unchanged else "- TODO: no font is unchanged"]
    if licenses_same:
        lines += ["- the licenses."]
    ext_version, ext_tag = extension
    if ext_tag:
        lines += ["", "The Reading Hints browser extension is unchanged: get it from "
                  f"[{ext_version}](https://github.com/{repo}/releases/tag/{ext_tag})."]
    else:
        lines += ["", f"TODO: what the Reading Hints browser extension {ext_version} brings."]
    lines += ["", "### Files", "", "Each font comes as TTF and WOFF2.",
              "- **Desktop apps:** install the `.ttf` (open it and choose Install, on Windows or macOS) and pick "
              f"it in the app's font menu. If you have {previous.lstrip('v')}'s installed, replace it.",
              "- **Web pages:** load the `.woff2` with `@font-face`.", "",
              "| File | What it is |", "|---|---|"]
    listed = {DEMO}
    rows_changed, rows_same = [], []
    for members, what in GROUPS:
        listed |= set(members)
        for part, rows in (([m for m in members if m in changed or m == DEMO], rows_changed),
                           ([m for m in members if m in unchanged], rows_same)):
            if not part:
                continue
            label = ", ".join(f"`{zipname}`" if m == DEMO else f"`{m}`" for m in part)
            note = "changed: TODO" if rows is rows_changed else "unchanged"
            rows.append(f"| {label} | {what} ({note}) |")
    rows_changed += [f"| `{f}` | TODO: what it is (new) |" for f in fonts if f not in listed]
    if not ext_tag:
        rows_changed.append("| " + ", ".join(f"`{n}`" for n in extension_zips(ext_version))
                            + f" | the Reading Hints browser extension {ext_version}, for Chromium browsers and "
                            "for Firefox (new: TODO) |")
    lines += rows_changed + rows_same
    lines += ["| `OFL-JetBrainsMono.txt`, `OFL-NotoSans.txt`, `CMUDICT-LICENSE.txt`, `LICENSE.txt` | licenses: "
              "the fonts are modified JetBrains Mono and Noto Sans under the SIL Open Font License 1.1; the code "
              "is MIT |",
              "| `SHA256SUMS.txt` | checksums of every file here: `shasum -a 256 -c SHA256SUMS.txt` |", "",
              "### Built and tested", "",
              f"Every file comes from commit [`{commit[:7]}`](https://github.com/{repo}/commit/{commit}). "
              "At that commit, CI:", ""]
    what = {"Checks": "rebuilt every font and page from source", "Browsers":
            "checked both math fonts in Chromium and Firefox on Linux and Windows",
            "DirectWrite": "shaped every font in DirectWrite on Windows"}
    ran = [n for n in CI if n in runs]
    for i, name in enumerate(ran):
        end = "." if i == len(ran) - 1 else ";"
        tail = ", byte for byte, and ran the checks above in HarfBuzz" if name == "Checks" else ""
        lines.append(f"- [{what[name]}](https://github.com/{repo}/actions/runs/{runs[name]['databaseId']}){tail}{end}")
    lines += ["", "TODO: what was checked by hand, and where (Core Text, Chrome, WebKit: macOS version).",
              "The demo zip's page and fonts are the commit's, byte for byte."]
    return "\n".join(lines) + "\n"


def release_view(version, repo):
    """The release v<version>, a draft or not, or None. gh release view finds a draft by its
    tag's name even before the tag exists, where the API's list of releases can take minutes
    to show a new draft."""
    r = subprocess.run(["gh", "release", "view", f"v{version}", "--repo", repo, "--json",
                        "isDraft,url,name,assets,body,targetCommitish"], cwd=ROOT, capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else None


def check_draft(version, commit, repo, names, files, title, body):
    r = release_view(version, repo)
    if not r:
        sys.exit(f"the draft of v{version} isn't there")
    if r["targetCommitish"] != commit:
        sys.exit(f"the draft of v{version} is at {r['targetCommitish'][:7]}, not {commit[:7]}")
    up = {a["name"]: a["digest"].split(":", 1)[1] for a in r["assets"]}
    bad = [n for n in names if up.get(n) != sha256(files[n])]
    if bad or len(up) != len(names):
        sys.exit(f"uploaded files differ: {bad or sorted(set(up) ^ set(names))}")
    if r["name"] != title or r["body"].strip() != body.strip():
        sys.exit(f"the draft's title or notes differ from notes.md: gh release edit v{version} --repo {repo} "
                 "--title ... --notes-file notes.body.md")
    print(f"draft {r['url']}, at {r['targetCommitish'][:7]}: {len(names)} files and the notes, all as uploaded. "
          f"To publish:\n    gh release edit v{version} --repo {repo} --draft=false")


def draft(version, commit, repo, out, files):
    text = (out / "notes.md").read_text()
    if "TODO" in text:
        sys.exit(f"{out / 'notes.md'} still has TODO lines: finish the notes first")
    title = re.search(r"^<!-- title: (.+) -->$", text, re.M)
    if not title:
        sys.exit(f"put the release's title in {out / 'notes.md'}'s first line: <!-- title: Fontlex {version}: ... -->")
    body = text[title.end():].lstrip("\n")
    body_file = out / "notes.body.md"
    body_file.write_text(body)
    names = sorted(files)
    found = release_view(version, repo)
    if found and not found["isDraft"]:
        sys.exit(f"v{version} is published already")
    if found:
        print(f"the draft of v{version} is there already ({found['url']}): checking it, not making another")
    else:
        if run("git", "ls-remote", "--tags", "origin", f"v{version}"):
            sys.exit(f"the tag v{version} exists already")
        subprocess.run(["gh", "release", "create", f"v{version}", "--repo", repo, "--draft", "--target", commit,
                        "--title", title.group(1), "--notes-file", str(body_file), *names], cwd=out, check=True)
    check_draft(version, commit, repo, names, files, title.group(1), body)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("version", help="like 0.5.5")
    p.add_argument("--previous", help="the release to compare with (default: the latest)")
    p.add_argument("--draft", action="store_true", help="create the draft release on GitHub")
    args = p.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
        sys.exit("the version is like 0.5.5")
    commit = run("git", "rev-parse", "HEAD")
    repo = re.sub(r"(\.git)?$", "", re.sub(r"^.*github\.com[:/]", "", run("git", "remote", "get-url", "origin")))
    previous = args.previous or gh_json("api", f"repos/{repo}/releases/latest")["tag_name"]
    out = ROOT / "build" / f"release-{args.version}"
    extension = extension_release(repo)
    files = gather(args.version, out, None if extension[1] else extension[0])
    problems = check_zip(args.version, commit, files[f"{DEMO}-{args.version}.zip"])
    status, gone = compare(files, repo, previous)
    runs = ci_runs(repo, commit)
    on_main = commit == run("git", "rev-parse", "origin/main", check=False)
    if not on_main:
        problems.append("HEAD isn't origin/main (fetch, or push first)")
    for name in CI:
        r = runs.get(name)
        if r and (r["status"] != "completed" or r["conclusion"] != "success"):
            problems.append(f"CI {name}: {r['status']} {r['conclusion'] or ''}".rstrip())
    if "Checks" not in runs:
        problems.append("no Checks run for this commit")
    if not (out / "notes.md").exists():
        (out / "notes.md").write_text(f"<!-- title: Fontlex {args.version}: TODO -->\n\n"
                                      + notes(args.version, commit, repo, files, status, previous, runs, extension))
        print(f"wrote {(out / 'notes.md').relative_to(ROOT)}")
    else:
        print(f"kept {(out / 'notes.md').relative_to(ROOT)}")
    print(f"{len(files)} files in {out.relative_to(ROOT)}, from {commit[:7]}, compared with {previous}:")
    for kind in ("changed", "new"):
        names = [n for n in sorted(status) if status[n] == kind and n != "SHA256SUMS.txt"]
        if names:
            print(f"  {kind}: {', '.join(names)}")
    print(f"  the same: {sum(s == 'same' for n, s in status.items() if n != 'SHA256SUMS.txt')} files")
    if gone:
        print(f"  in {previous}, not here: {', '.join(gone)}")
    for line in problems:
        print(f"PROBLEM: {line}")
    if args.draft:
        if problems:
            sys.exit("not creating the draft")
        draft(args.version, commit, repo, out, files)


if __name__ == "__main__":
    main()
