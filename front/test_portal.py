#!/usr/bin/env python3
"""Автономная проверка Corporate-фронта без сети и секретов."""
import importlib.util
import json
import pathlib
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("corporate_arch_portal", ROOT / "front" / "arch-portal.py")
portal = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(portal)


def entry(product, type_, id_=None):
    return {
        "product": product,
        "repo": "atb/atb-architecture",
        "source": "gitlab",
        "domain": "atb",
        "self": False,
        "type": type_,
        "id": id_,
        "root": "docs/arch/" + type_ + (f"/{id_}" if id_ else ""),
        "model": "present",
        "sha": "1234567",
        "meta": {
            "title": product,
            "domain": "atb",
            "maturity": "A1",
            "current": "INC-01",
            "increments": [{
                "id": "INC-01", "title": "As-is", "status": "closed", "directory": "increment/01",
                "views": [{"id": "index", "title": "Обзор", "level": "L1"}],
            }],
            "adrs": [],
            "views": [{"id": "index", "title": "Обзор", "level": "L1"}],
        },
        "svg": [],
    }


def main():
    cfg = portal.load_portal_config(ROOT / "front" / "archops.yaml")
    assert cfg["title"] == "Corporate ArchOps"
    assert cfg["base_url"] == "https://v.lim-rel.ru/corparch"
    assert cfg["output"] == "front/_render"
    assert cfg["include_self"] is False
    assert [p["product"] for p in cfg["sources"]] == ["atb", "atb-adr"]

    files, _ = portal.build([entry("atb", "landscape"), entry("systems-sfd", "systems", "sfd")], cfg)
    idx = json.loads(files["index.json"])
    assert idx["portal"] == "v.lim-rel.ru/corparch"
    assert idx["portal_title"] == "Corporate ArchOps"
    assert set(idx["domains"]) == {"atb"}
    assert "exinfra/index.html" not in files
    assert "url=atb/index.html" in files["index.html"]
    assert all(x in files["systems-sfd/index.html"] for x in (
        'data-tab="current"', 'data-tab="increments"', 'data-tab="adr"', 'data-tab="validation"'))
    assert "https://v.lim-rel.ru/corparch/index.json" in files["prompt.html"]
    assert "Corporate ArchOps" in files["overview.html"]
    stale = portal.stale_portal_paths([
        "front/_render/atb/index.html", "front/_render/old/index.html", "other/old/index.html",
    ], "front/_render", {"front/_render/atb/index.html"})
    assert stale == ["front/_render/old/index.html"]

    with tempfile.TemporaryDirectory() as tmp:
        count = portal.write(files, pathlib.Path(tmp))
        assert pathlib.Path(tmp, "atb", "index.html").is_file()
        assert pathlib.Path(tmp, "systems-sfd", "index.html").is_file()
    print(f"Corporate front selftest: OK · {count} файлов · 2 корня ATB · ExInfra отсутствует")


if __name__ == "__main__":
    main()
