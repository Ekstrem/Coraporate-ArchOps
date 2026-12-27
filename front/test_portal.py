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
            "cis": "CIS-53" if id_ == "sfd" else None,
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

    landscape = entry("atb", "landscape")
    landscape["meta"]["title"] = "АТБ — пилот ArchOps"  # имя модели допустимо; родительского узла быть не должно
    domains = entry("domains-atb", "domains", "atb")
    domain_views = [
        {"id": "ProductPortfolio", "title": "BIAN · Product Portfolio · Портфель продуктов", "level": "L2"},
        {"id": "sales", "title": "Каталог предложений и Ordering (ADR-002)", "level": "L2"},
        {"id": "swift", "title": "SWIFT-перевод: офис и ДБО → МСП → АБС", "level": "L2"},
    ]
    domains["meta"]["views"] = domain_views
    domains["meta"]["increments"][0]["views"] = domain_views
    domains["svg"] = ["increment/01/ProductPortfolio", "increment/02/ProductPortfolioTobe"]
    domains["meta"]["increments"].append({
        "id": "INC-02", "title": "TOBE", "status": "draft", "directory": "increment/02",
        "views": [
            {"id": "ProductPortfolioTobe", "domain": "ProductPortfolio", "title": "TOBE · Портфель продуктов", "level": "L2"},
            {"id": "OtherDomain", "domain": "Other", "title": "TOBE · Другой домен", "level": "L2"},
        ],
    })
    files, _ = portal.build([
        landscape, entry("systems-sfd", "systems", "sfd"), domains,
    ], cfg)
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
    overview = files["overview.html"]
    sidebar = overview.split('<aside class="side"', 1)[1].split('</aside>', 1)[0]
    assert 'data-dom=' not in sidebar and 'class="domh"' not in sidebar and '<span class="domt">' not in sidebar
    labels = ['<span class="typt">Ландшафт</span>', '<span class="typt">Системы</span>',
              '<span class="typt">Домены</span>', '<span class="typt">Задачи</span>', '<span class="typt">Продукты</span>']
    positions = [sidebar.index(label) for label in labels]
    assert positions == sorted(positions)
    assert all(f'data-typ="typ:corporate:{name}"' in sidebar for name in portal.CORPORATE_TYPES)
    products = sidebar.split('data-typ="typ:corporate:products"', 1)[1].split('</div></div>', 1)[0]
    assert '<span class="cnt">0/0</span>' in products
    assert sidebar.count("data-task-view=") == 2
    assert 'href="tasks/index.html#sales"' in sidebar and 'href="tasks/index.html#swift"' in sidebar
    assert 'href="tasks/index.html#designer"' in sidebar
    assert 'id="designer-modal" hidden' in files["tasks/index.html"]
    assert 'data-close-designer' in files["tasks/index.html"]
    assert "tasks/index.html" in files and "tasks/designer.html" in files and "tasks/designer.js" in files
    assert "../domains-atb/increment/01/svg/sales.svg" in files["tasks/index.html"]
    assert "../domains-atb/increment/01/svg/swift.svg" in files["tasks/index.html"]
    system_idx = next(p for p in idx["products"] if p["product"] == "systems-sfd")
    assert system_idx["title"] == "systems-sfd" and system_idx["cis"] == "CIS-53"
    assert 'href="domains/ProductPortfolio/index.html"' in sidebar
    assert 'data-domain-view="v-ProductPortfolio"' in sidebar
    assert "Product Portfolio · Портфель продуктов" in sidebar
    assert 'v.open=true' in files["domains-atb/index.html"]
    domain_page = files["domains/ProductPortfolio/index.html"]
    assert 'src="../../domains-atb/increment/01/svg/ProductPortfolio.svg"' in domain_page
    assert "ProductPortfolioTobe" in domain_page and "OtherDomain" not in domain_page
    assert 'class="prod compact domain-view active" data-domain-view="v-ProductPortfolio"' in domain_page
    assert 'class="typ root on" data-typ="typ:corporate:systems"' in files["systems-sfd/index.html"]
    stale = portal.stale_portal_paths([
        "front/_render/atb/index.html", "front/_render/old/index.html", "other/old/index.html",
    ], "front/_render", {"front/_render/atb/index.html"})
    assert stale == ["front/_render/old/index.html"]

    with tempfile.TemporaryDirectory() as tmp:
        count = portal.write(files, pathlib.Path(tmp))
        assert pathlib.Path(tmp, "atb", "index.html").is_file()
        assert pathlib.Path(tmp, "systems-sfd", "index.html").is_file()
    print(f"Corporate front selftest: OK · {count} файлов · 3 записи ATB · ExInfra отсутствует")


if __name__ == "__main__":
    main()
