#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Hunter's Atlas Linux edition, kept on SuperMedo's latest Linux build (atlas-linux.yml).

resolve: the newest SuperMedo release with a Linux AppImage, the last published edition
         (its atlas-linux.json asset) and whether a new one is needed; writes GitHub outputs.
prepare: checks out that release's sources (its published source zip over the tag, as the
         AppImage was built from it) and cherry-picks the Atlas Linux commits onto them.
         A conflict opens or updates an issue and fails: players stay on the last edition.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

UPSTREAM = "Supermedo/bloodborne_pc"
LINUX_ASSET = "Bloodborne-Linux-x86_64.AppImage"
PREFIX = "hunters-atlas-linux-v"
HERE = Path(__file__).resolve().parent
# The SuperMedo release the atlas-linux branch itself is built on. The Atlas Linux commits are
# every commit after that tag except the "Supermedo <tag>: release sources" ones.
BRANCH_BASE = (HERE / "base.txt").read_text(encoding="utf-8").split()[0]


def api(path: str):
    req = urllib.request.Request(f"https://api.github.com/{path}", headers={
        "Accept": "application/vnd.github+json", "User-Agent": "atlas-linux-ci"})
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "atlas-linux-ci"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        return resp.read()


def git(*args: str, check: bool = True) -> str:
    return subprocess.run(["git", *args], check=check, capture_output=True, text=True).stdout.strip()


def output(**values) -> None:
    lines = "".join(f"{k}={v}\n" for k, v in values.items())
    print(lines, end="")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(lines)


def latest_linux_upstream() -> dict:
    releases = [r for r in api(f"repos/{UPSTREAM}/releases?per_page=50")
                if not r.get("draft") and any(a["name"] == LINUX_ASSET for a in r.get("assets", []))]
    if not releases:
        raise SystemExit("SuperMedo has no release with a Linux AppImage")
    return max(releases, key=lambda r: r["published_at"])


def published_editions(repo: str) -> list[dict]:
    """Published editions, newest first, with their atlas-linux.json (base, atlas tip)."""
    editions = []
    for r in api(f"repos/{repo}/releases?per_page=100"):
        if r.get("draft") or not r["tag_name"].startswith(PREFIX):
            continue
        info = {}
        asset = next((a for a in r.get("assets", []) if a["name"] == "atlas-linux.json"), None)
        if asset:
            try:
                info = json.loads(fetch(asset["browser_download_url"]))
            except Exception:
                info = {}
        info.setdefault("base", BRANCH_BASE)
        editions.append({"tag": r["tag_name"], **info})
    return sorted(editions, key=lambda e: [int(n) for n in re.findall(r"\d+", e["tag"][len(PREFIX):])],
                  reverse=True)


def resolve(args) -> None:
    repo = os.environ["GITHUB_REPOSITORY"]
    upstream = latest_linux_upstream()
    target = args.upstream_tag or upstream["tag_name"]
    editions = published_editions(repo)
    # The last commit that changes what is built (CI and updater changes under .github do not).
    tip = git("log", "-1", "--format=%H", "--", ".", ":(exclude).github")
    mod_version = json.loads(Path(args.mod_manifest).read_text(encoding="utf-8-sig"))["version"]
    last = editions[0] if editions else {}
    same = last.get("base") == target and last.get("atlas_tip") == tip
    build = args.force or not same
    revision = 1 + max((int(m.group(1)) for e in editions
                        if (m := re.fullmatch(re.escape(PREFIX + mod_version) + r"-(\d+)", e["tag"]))), default=0)
    tag = args.release_tag or f"{PREFIX}{mod_version}-{revision}"
    print(f"SuperMedo Linux: {upstream['tag_name']} (target {target}); last edition: "
          f"{last.get('tag', 'none')} on {last.get('base', '-')}, atlas tip {str(last.get('atlas_tip', '-'))[:9]}",
          file=sys.stderr)
    output(target=target, build=str(build).lower(), tag=tag, mod_version=mod_version,
           atlas_tip=tip, same_as_branch=str(target == BRANCH_BASE).lower())


def overlay_source_zip(tag: str) -> int:
    """The release's own source zip over the tag's tree (the tag can differ from what was built)."""
    release = api(f"repos/{UPSTREAM}/releases/tags/{tag}")
    asset = next((a for a in release.get("assets", [])
                  if a["name"] == f"bbport-{tag}-source.zip"), None)
    if not asset:
        print(f"{tag}: no published source zip; building the tag as it is", file=sys.stderr)
        return 0
    data = fetch(asset["browser_download_url"])
    digest = (asset.get("digest") or "").removeprefix("sha256:")
    if digest and hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit(f"{asset['name']}: SHA-256 mismatch")
    tracked = set(git("ls-files").splitlines())
    changed = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        prefix = os.path.commonpath(names) + "/" if len(names) > 1 else ""
        for name in names:
            path = name[len(prefix):]
            if path not in tracked:
                continue  # submodule contents and files the tag does not have
            content = z.read(name)
            target = Path(path)
            current = target.read_bytes()
            if b"\r\n" not in current:
                content = content.replace(b"\r\n", b"\n")
            if content != current:
                target.write_bytes(content)
                changed += 1
    return changed


def report_conflict(tag: str, picked: str, status: str) -> None:
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GH_TOKEN")
    if not repo or not token:
        return
    title = f"[Atlas Linux CI] Cherry-pick conflict on {tag}"
    body = (f"The Atlas Linux commits did not apply to SuperMedo's `{tag}` (stopped at `{picked}`).\n\n"
            f"```\n{status[:4000]}\n```\n\nPlayers stay on the last published edition until "
            f"`atlas-linux` is rebased onto `{tag}`.")
    existing = subprocess.run(["gh", "issue", "list", "-R", repo, "--state", "open", "--search", title,
                               "--json", "number", "--jq", ".[0].number"], capture_output=True, text=True).stdout.strip()
    if existing:
        subprocess.run(["gh", "issue", "edit", existing, "-R", repo, "--body", body])
    else:
        subprocess.run(["gh", "issue", "create", "-R", repo, "--title", title, "--body", body])


def prepare(args) -> None:
    tag = args.upstream_tag
    tip = git("rev-parse", "HEAD")
    for name in {tag, BRANCH_BASE}:
        git("fetch", "--quiet", f"https://github.com/{UPSTREAM}.git", f"+refs/tags/{name}:refs/tags/{name}")
    commits = [line.split(" ", 1)[0] for line in
               git("log", "--reverse", "--no-merges", "--format=%H %s", f"{BRANCH_BASE}..{tip}").splitlines()
               if not line.split(" ", 1)[1].startswith("Supermedo ")]
    git("checkout", "--quiet", "--detach", tag)
    if overlay_source_zip(tag):
        git("commit", "--quiet", "-am", f"Supermedo {tag}: release sources")
    for commit in commits:
        result = subprocess.run(["git", "cherry-pick", commit], capture_output=True, text=True)
        if result.returncode:
            status = git("status", "--short", check=False)
            git("cherry-pick", "--abort", check=False)
            report_conflict(tag, git("log", "-1", "--format=%h %s", commit), status)
            raise SystemExit(f"Conflict applying {commit} onto {tag}:\n{status}")
    print(f"{len(commits)} Atlas Linux commits applied onto {tag}", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("--mod-manifest", required=True)
    r.add_argument("--upstream-tag", default="")
    r.add_argument("--release-tag", default="")
    r.add_argument("--force", action="store_true")
    p = sub.add_parser("prepare")
    p.add_argument("--upstream-tag", required=True)
    args = parser.parse_args()
    resolve(args) if args.command == "resolve" else prepare(args)


if __name__ == "__main__":
    main()
