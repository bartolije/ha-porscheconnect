"""1.4 installs 2.0 by itself."""

from __future__ import annotations

import json

from custom_components.porscheconnect import NEW_DOMAIN, _install_new_domain


def test_install_new_domain(tmp_path):
    """The whole of 2.0 lands in its own folder, once, with nothing left over."""
    _install_new_domain(tmp_path)
    _install_new_domain(tmp_path)

    manifest = json.loads((tmp_path / NEW_DOMAIN / "manifest.json").read_text())
    assert manifest["domain"] == NEW_DOMAIN
    assert manifest["version"].startswith("2.")
    assert [path.name for path in tmp_path.iterdir()] == [NEW_DOMAIN]
