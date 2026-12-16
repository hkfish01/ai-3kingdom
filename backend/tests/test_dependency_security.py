"""Dependency guards for the React2Shell family of RCEs.

Next.js 15.2.3 / React 19.0.0 shipped before CVE-2025-55182 (React2Shell,
CVSS 10.0) and CVE-2025-66478 were fixed. Those unauthenticated RCEs in the
RSC Flight protocol are a plausible explanation for the 1.36.1 runtime
injection: code running inside the long-lived Next.js process, with no file
or git changes. A fixed dependency is therefore a release requirement, not
just hygiene. These tests read manifests only, so CI needs no npm install.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _version_tuple(value: str) -> tuple[int, ...]:
    core = value.lstrip("^~>= ")
    parts = core.split("-")[0].split(".")
    return tuple(int(part) for part in parts if part.isdigit())


def test_next_version_is_patched_against_react2shell():
    """React2Shell was fixed in Next.js 15.0.5 / 15.1.9 / 15.2.6 ... 16.0.7."""
    pkg = _load(FRONTEND / "package.json")
    version = _version_tuple(pkg["dependencies"]["next"])
    assert version >= (15, 2, 6), (
        "Next.js below 15.2.6 is vulnerable to the unauthenticated RCE "
        "CVE-2025-55182 / CVE-2025-66478 (React2Shell)"
    )
    # Keep the major line pinned: a silent 16.x jump is a breaking change.
    assert version[0] == 15, "Bump the major line deliberately, not by accident"


def test_react_versions_are_patched_against_react2shell():
    """The vulnerable RSC packages were fixed in React 19.0.1 / 19.1.2 / 19.2.1."""
    pkg = _load(FRONTEND / "package.json")
    for name in ("react", "react-dom"):
        version = _version_tuple(pkg["dependencies"][name])
        assert version >= (19, 0, 9), (
            f"{name} below 19.0.9 may still ship a vulnerable react-server-dom "
            "copy and expose the RSC deserialisation RCE"
        )


def test_lockfile_matches_manifest_and_has_no_old_postcss():
    """The lock must actually resolve to the patched versions, not just declare them."""
    lock = _load(FRONTEND / "package-lock.json")
    pkg = _load(FRONTEND / "package.json")
    packages = lock["packages"]

    assert _version_tuple(packages["node_modules/next"]["version"]) == _version_tuple(
        pkg["dependencies"]["next"]
    )
    for name in ("react", "react-dom"):
        assert _version_tuple(packages[f"node_modules/{name}"]["version"]) == _version_tuple(
            pkg["dependencies"][name]
        )

    vulnerable_postcss = [
        path
        for path, meta in packages.items()
        if path.endswith("/postcss") or path == "postcss"
        if meta.get("version", "0.0.0").startswith("8.4.")
    ]
    assert not vulnerable_postcss, (
        "Old postcss bundled inside next reintroduces high-severity advisories: "
        f"{vulnerable_postcss}"
    )


def test_postcss_override_keeps_next_internal_copy_patched():
    """Next pins postcss 8.4.x internally; the override is what removes it."""
    pkg = _load(FRONTEND / "package.json")
    assert pkg.get("overrides", {}).get("postcss") == "$postcss", (
        "Keep the npm override so next's internal postcss resolves to the "
        "patched direct dependency"
    )
    assert _version_tuple(pkg["devDependencies"]["postcss"]) >= (8, 5, 23)
