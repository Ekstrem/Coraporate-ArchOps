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

    assert d["portal_title"] == "Corporate ArchOps"
    assert d["portal"] == "v.lim-rel.ru/corparch"
    assert set(d["domains"]) == {"atb"}
    assert all(p["domain"] == "atb" for p in products)
    assert all(p["model"] == "present" for p in products)
    assert len(systems) == 44, f"Ожидалось 44 системы ATB, получено {len(systems)}"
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
