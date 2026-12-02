#!/usr/bin/env python3
"""Resolve stable CC Switch releases and render checksum-pinned Homebrew recipes."""

from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import islice
import json
from pathlib import Path
import re
import subprocess


CLI = "SaladDay/cc-switch-cli"
GUI = "farion1231/cc-switch"
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
DIGEST = re.compile(r"[0-9a-f]{64}")
QUERY_WORKERS = 6


def version_key(version):
    if not VERSION.fullmatch(version):
        raise ValueError(f"Unsupported release version: {version!r}")
    return tuple(map(int, version.split(".")))


def stable_releases(repo):
    output = subprocess.check_output(
        [
            "gh", "api", "--paginate", "--slurp",
            "--hostname", "github.com", f"repos/{repo}/releases?per_page=100",
        ],
        timeout=45,
    )
    releases = [
        (release["tag_name"][1:], release["assets"])
        for page in json.loads(output)
        for release in page
        if not release["draft"]
        and not release["prerelease"]
        and release["tag_name"].startswith("v")
        and VERSION.fullmatch(release["tag_name"][1:])
    ]
    return sorted(releases, key=lambda release: version_key(release[0]), reverse=True)


@lru_cache(maxsize=None)
def schema_for(repo, version):
    if not version:
        return None
    version_key(version)
    source = subprocess.check_output(
        [
            # Release tags can move. Never reuse schema data across runs.
            "gh", "api", "--hostname", "github.com",
            "-H", "Accept: application/vnd.github.raw+json",
            f"repos/{repo}/contents/src-tauri/src/database/mod.rs?ref=v{version}",
        ],
        timeout=12,
    )
    match = re.search(rb"\bconst SCHEMA_VERSION\s*:\s*i32\s*=\s*(\d+)\s*;", source)
    if not match:
        raise ValueError(f"Cannot verify the database schema for {repo} v{version}")
    return int(match[1])


def asset_names(repo, version):
    if repo == CLI:
        return (
            f"cc-switch-cli-v{version}-darwin-universal.tar.gz",
            "cc-switch-cli-darwin-universal.tar.gz",
        )
    return (f"CC-Switch-v{version}-macOS.dmg",)


def asset_url(repo, version, name):
    return f"https://github.com/{repo}/releases/download/v{version}/{name}"


def release_details(repo, release):
    version, assets = release
    details = {"version": version, "schema": schema_for(repo, version)}
    for name in asset_names(repo, version):
        for asset in assets:
            digest = asset.get("digest") or ""
            expected_url = asset_url(repo, version, name)
            if (
                asset["name"] == name
                and asset["browser_download_url"] == expected_url
                and digest.startswith("sha256:")
                and DIGEST.fullmatch(digest[7:])
            ):
                return {**details, "url": expected_url, "sha256": digest[7:]}
    return {**details, "url": None, "sha256": None}


def eligible(releases, installed):
    minimum = version_key(installed) if installed else ()
    return (release for release in releases if version_key(release[0]) >= minimum)


def details_in_order(pool, repo, releases):
    while batch := list(islice(releases, QUERY_WORKERS)):
        pending = [pool.submit(release_details, repo, release) for release in batch]
        for result in pending:
            yield result.result()


def matching_pair(cli_releases, gui_releases, floor):
    # Preserve CLI-first version ordering, and keep the newest GUI per schema.
    gui_by_schema = {}
    for cli in cli_releases:
        schema = cli["schema"]
        if schema < floor:
            continue
        if schema not in gui_by_schema:
            for gui in gui_releases:
                if gui["schema"] < floor:
                    continue
                gui_by_schema.setdefault(gui["schema"], gui)
                if gui["schema"] == schema:
                    break
        if schema in gui_by_schema:
            return {"cli": cli, "gui": gui_by_schema[schema], "schema": schema}
    return None


def installed_release(repo, releases, version):
    if not version:
        return None
    for release in releases:
        if release[0] == version:
            return release_details(repo, release)
    return {"version": version, "schema": schema_for(repo, version), "url": None, "sha256": None}


def discover(db: int, cli: str, gui: str) -> dict:
    with ThreadPoolExecutor(max_workers=QUERY_WORKERS) as pool:
        cli_listing = pool.submit(stable_releases, CLI)
        gui_listing = pool.submit(stable_releases, GUI)
        cli_source = pool.submit(schema_for, CLI, cli)
        gui_source = pool.submit(schema_for, GUI, gui)
        cli_releases, gui_releases = cli_listing.result(), gui_listing.result()
        cli_schema, gui_schema = cli_source.result(), gui_source.result()
        target = matching_pair(
            details_in_order(pool, CLI, eligible(cli_releases, cli)),
            details_in_order(pool, GUI, eligible(gui_releases, gui)),
            max(db, cli_schema or 0, gui_schema or 0),
        )
    return {
        "latest_cli": release_details(CLI, cli_releases[0]) if cli_releases else None,
        "latest_gui": release_details(GUI, gui_releases[0]) if gui_releases else None,
        "target": target,
        "installed": {
            "cli": installed_release(CLI, cli_releases, cli),
            "gui": installed_release(GUI, gui_releases, gui),
            "schema": cli_schema if cli_schema == gui_schema else None,
        },
    }


def verify_artifact(repo, release):
    version, url, sha256 = (release[key] for key in ("version", "url", "sha256"))
    version_key(version)
    if (
        release["schema"] is None
        or url not in {asset_url(repo, version, name) for name in asset_names(repo, version)}
        or not sha256
        or not DIGEST.fullmatch(sha256)
    ):
        raise ValueError(f"No verified macOS installation material for {repo} v{version}")
    return version, url, sha256


def prepare(target: dict, directory: Path):
    if not target or not (target["cli"] or target["gui"]):
        raise ValueError("No installable pair in the upgrade plan")
    cli = verify_artifact(CLI, target["cli"]) if target["cli"] else None
    gui = verify_artifact(GUI, target["gui"]) if target["gui"] else None
    if cli:
        write_formula(directory, *cli)
    if gui:
        write_cask(directory, *gui)


def write_formula(directory, cli_version, cli_url, cli_sha):
    formula = directory / "Formula" / "cc-switch-cli.rb"
    formula.parent.mkdir(parents=True, exist_ok=True)
    formula.write_text(f"""class CcSwitchCli < Formula
  desc "CC Switch command-line client"
  homepage "https://github.com/{CLI}"
  version "{cli_version}"
  url "{cli_url}"
  sha256 "{cli_sha}"
  license "MIT"
  depends_on :macos

  def install
    bin.install "cc-switch"
    (bin/"cc-switch").chmod(0755)
    generate_completions_from_executable(bin/"cc-switch", "completions")
  end
end
""")


def write_cask(directory, gui_version, gui_url, gui_sha):
    cask = directory / "Casks" / "cc-switch.rb"
    cask.parent.mkdir(parents=True, exist_ok=True)
    cask.write_text(f"""cask "cc-switch" do
  version "{gui_version}"
  sha256 "{gui_sha}"

  url "{gui_url}"
  name "CC Switch"
  desc "Configuration manager for AI coding agents"
  homepage "https://github.com/{GUI}"

  auto_updates true
  depends_on macos: :monterey
  app "CC Switch.app"
end
""")
