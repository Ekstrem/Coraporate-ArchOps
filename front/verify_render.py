#!/usr/bin/env python3
"""Гейт реальной сборки Corporate ArchOps перед публикацией на nl-vps."""
import argparse
import json
import pathlib


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="front/_render")
    args = ap.parse_args()
    out = pathlib.Path(args.root)
    d = json.loads((out / "index.json").read_text(encoding="utf-8"))
    products = d["products"]
    systems = [p for p in products if p.get("type") == "systems"]
    domain_root = next(p for p in products if p["product"] == "domains-atb")
    current_inc = next(i for i in domain_root["increments"] if i["id"] == domain_root["current"])
    domain_views = [v for v in current_inc["views"] if v not in {"systems", "swift", "antifraud", "sales"}]

    assert d["portal_title"] == "Corporate ArchOps"
    assert d["portal"] == "v.lim-rel.ru/corparch"
    assert set(d["domains"]) == {"atb"}
    assert all(p["domain"] == "atb" for p in products)
    assert all(p["model"] == "present" for p in products)
    assert len(systems) == 44, f"Ожидалось 44 системы ATB, получено {len(systems)}"
    assert domain_root["current"] == "INC-03"
    assert len(domain_views) == 89, f"Ожидалось 89 доменов Obsidian, получено {len(domain_views)}"
    assert "ProductPortfolio" in current_inc["views"]
    assert (out / "domains-atb" / "increment" / "03" / "svg" / "ProductPortfolio.svg").is_file()
    overview = (out / "overview.html").read_text(encoding="utf-8")
    assert overview.count("data-domain-view=") == 89
    assert 'href="domains/ProductPortfolio/index.html"' in overview
    assert len(list(out.glob("domains/*/index.html"))) == 89
    domain_page = (out / "domains" / "ProductPortfolio" / "index.html").read_text(encoding="utf-8")
    assert 'src="../../domains-atb/increment/03/svg/ProductPortfolio.svg"' in domain_page
    assert "sales" not in domain_page.split('id="tab-current"', 1)[1].split('id="tab-increments"', 1)[0]
    assert overview.count("data-task-view=") == 2
    assert all(p.get("title") for p in systems)
    assert (out / "tasks" / "index.html").is_file()
    assert (out / "tasks" / "designer.html").is_file()
    tasks = (out / "tasks" / "index.html").read_text(encoding="utf-8")
    assert "../domains-atb/increment/03/svg/sales.svg" in tasks
    assert "../domains-atb/increment/03/svg/swift.svg" in tasks
    designer = (out / "tasks" / "designer.html").read_text(encoding="utf-8")
    assert 'id="designer-systems"' in designer and 'id="designer-canvas"' in designer
    assert 'id="designer-modal" hidden' in tasks
    assert 'data-open-designer' in tasks
    designer_js = (out / "tasks" / "designer.js").read_text(encoding="utf-8")
    assert "../index.json" in designer_js and "fetch(" in designer_js
    assert not (out / "exinfra" / "index.html").exists()
    assert all((out / p["product"] / "index.html").is_file() for p in products)

    summary = {
        "portal": d["portal_title"],
        "entries": len(products),
        "systems_present": len(systems),
        "html_pages": len(list(out.glob("**/*.html"))),
        "svg_files": len(list(out.glob("*/**/svg/*.svg"))),
        "sources": sorted({f'{p["repo"]}@{p["sha"]}' for p in products if p.get("repo")}),
    }
    print(json.dumps(summary, ensure_ascii=False))
    print("Corporate render gate: OK")


if __name__ == "__main__":
    main()
