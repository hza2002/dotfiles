"""Homebrew operations for fixed CC Switch pairs on macOS."""

import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile

from ccswitch_pair import prepare


RECIPES = {
    "cli": ("--formula", "Formula", "cc-switch-cli"),
    "gui": ("--cask", "Casks", "cc-switch"),
}
GUI_PLIST = Path("/Applications/CC Switch.app/Contents/Info.plist")
BREW_ENV = {
    "HOMEBREW_NO_AUTO_UPDATE": "1",
    "HOMEBREW_NO_INSTALL_CLEANUP": "1",
    "HOMEBREW_NO_INSTALL_UPGRADE": "1",
    "HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK": "1",
    "HOMEBREW_NO_AUTOREMOVE": "1",
    "NONINTERACTIVE": "1",
}


def brew(*args):
    executable = shutil.which("brew")
    if not executable:
        raise RuntimeError("Homebrew is required")
    completed = subprocess.run(
        [executable, *args],
        env={**os.environ, **BREW_ENV},
        capture_output=True,
        text=True,
    )
    if completed.returncode:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(f"brew {' '.join(args)} failed: {detail}")
    return completed.stdout.strip()


def pinned(role):
    flag, _, _ = RECIPES[role]
    return dict(line.split() for line in brew("list", "--pinned", flag, "--versions").splitlines())


def installed_version(role, pattern):
    flag, _, _ = RECIPES[role]
    lines = brew("list", "--versions", flag).splitlines()
    matches = [values for line in lines if (values := line.split()) and re.fullmatch(pattern, values[0])]
    if not matches:
        return None
    if len(matches) != 1 or len(matches[0]) != 2:
        raise RuntimeError(f"Expected exactly one installed CC Switch {role} version")
    return matches[0]


def installed():
    formula = installed_version("cli", "cc-switch-cli")
    caskroom = Path(brew("--caskroom"))
    cask = installed_version("gui", r"cc-switch(?:@[0-9][0-9.]*)?") if caskroom.is_dir() else None
    cli = None
    executable = shutil.which("cc-switch")
    if formula:
        name, keg_version = formula
        cellar = Path(brew("--cellar"))
        prefix = Path(brew("--prefix"))
        keg = cellar / name / keg_version
        expected_bin = keg / "bin" / "cc-switch"
        if (
            not executable
            or (prefix / "bin" / "cc-switch").resolve() != expected_bin.resolve()
            or Path(executable).resolve() != expected_bin.resolve()
        ):
            raise RuntimeError("PATH does not resolve to the installed Homebrew CC Switch CLI")
        receipt = json.loads((keg / "INSTALL_RECEIPT.json").read_text())
        source = receipt["source"]
        version = source["versions"]["stable"]
        token = f"{source['tap']}/{name}"
        actual_version = subprocess.run(
            [executable, "--version"], check=True, capture_output=True, text=True
        ).stdout.strip()
        if actual_version != f"cc-switch {version}":
            raise RuntimeError("CC Switch CLI version differs from its Homebrew receipt")
        cli = {"token": token, "version": version, "pinned": pinned("cli").get(name) == keg_version}
    elif executable:
        raise RuntimeError("CC Switch CLI on PATH is not managed by Homebrew")

    gui = None
    if cask:
        name, version = cask
        installed_cask = caskroom / name
        receipt_app = installed_cask / version / GUI_PLIST.parents[1].name
        if not receipt_app.is_symlink() or receipt_app.resolve() != GUI_PLIST.parents[1].resolve():
            raise RuntimeError("CC Switch app does not match its Homebrew installation record")
        receipt = json.loads((installed_cask / ".metadata" / "INSTALL_RECEIPT.json").read_text())
        source = receipt["source"]
        with GUI_PLIST.open("rb") as file:
            bundle_version = plistlib.load(file)["CFBundleShortVersionString"]
        if bundle_version != version or source["version"] != version:
            raise RuntimeError("CC Switch app version differs from its Homebrew receipt")
        gui = {
            "token": f"{source['tap']}/{name}",
            "version": version,
            "pinned": pinned("gui").get(name) == version,
        }
    elif GUI_PLIST.parent.parent.exists():
        raise RuntimeError("CC Switch desktop app is not managed by Homebrew")

    return {"cli": cli, "gui": gui}


def _tap_version(artifact):
    if artifact is None:
        return "none"
    version = artifact["version"]
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version):
        raise RuntimeError(f"Invalid CC Switch version: {version}")
    return version.replace(".", "-")


def stage(target, roles):
    roles = tuple(roles)
    if not roles:
        return {}
    tap_name = f"ccswitch-{_tap_version(target['cli'])}--{_tap_version(target['gui'])}"
    tap = f"ghot/{tap_name}"
    root = Path(brew("--repository")) / "Library" / "Taps" / "ghot" / f"homebrew-{tap_name}"
    if root.is_symlink() or (root / ".git").exists():
        raise RuntimeError(f"Unexpected Git repository or symlink at {root}")

    specs = {}
    with tempfile.TemporaryDirectory(prefix="ccswitch-recipes-") as directory:
        source = Path(directory)
        prepare({role: target[role] if role in roles else None for role in RECIPES}, source)
        for role in roles:
            flag, subdirectory, token = RECIPES[role]
            spec = f"{tap}/{token}"
            relative = Path(subdirectory) / f"{token}.rb"
            recipe = (source / relative).read_bytes()
            destination = root / relative
            if destination.parent.is_symlink() or destination.is_symlink():
                raise RuntimeError(f"Unexpected symlink at {destination}")
            destination.parent.mkdir(parents=True, exist_ok=True)
            _stage_recipe(destination, recipe)
            ensure_trusted(role, spec)
            brew("fetch", flag, spec)
            specs[role] = spec
    return specs


def _stage_recipe(destination, recipe):
    # Publish complete recipes atomically without ever replacing an existing one.
    with tempfile.TemporaryDirectory(prefix=".ccswitch-", dir=destination.parent) as directory:
        temporary = Path(directory) / destination.name
        temporary.write_bytes(recipe)
        try:
            os.link(temporary, destination)
        except FileExistsError:
            if not destination.is_file() or destination.read_bytes() != recipe:
                raise RuntimeError(f"Refusing to overwrite fixed Homebrew recipe {destination}")


def ensure_trusted(role, spec):
    # Trust only the reviewed recipe. A recipe in this tap is never replaced.
    flag, _, _ = RECIPES[role]
    category = {"cli": "formulae", "gui": "casks"}[role]
    if spec not in json.loads(brew("trust", "--json=v1"))[category]:
        brew("trust", flag, spec)


def remove(role, token):
    flag, _, _ = RECIPES[role]
    was_pinned = token.rsplit("/", 1)[-1] in pinned(role)
    if was_pinned:
        brew("unpin", flag, token)
    try:
        brew("uninstall", flag, token)
    except RuntimeError as original_error:
        if was_pinned:
            try:
                pin(role, token)
            except RuntimeError as pin_error:
                raise RuntimeError(f"{original_error}; restoring pin failed: {pin_error}") from original_error
        raise


def install(role, spec):
    flag, _, _ = RECIPES[role]
    options = (f"--appdir={GUI_PLIST.parents[2]}",) if role == "gui" else ()
    # Homebrew may have cleared the recipe's trust when it removed a prior keg.
    ensure_trusted(role, spec)
    brew("install", flag, *options, spec)


def pin(role, token):
    flag, _, _ = RECIPES[role]
    name = token.rsplit("/", 1)[-1]
    package = installed_version(role, re.escape(name))
    if not package:
        raise RuntimeError(f"Cannot pin {token}: not installed")
    _, version = package
    pin_version = pinned(role).get(name)
    if pin_version == version:
        return
    if pin_version is not None:
        brew("unpin", flag, token)
    brew("pin", flag, token)
    if pinned(role).get(name) != version:
        raise RuntimeError(f"Homebrew did not pin {token} {version}")
