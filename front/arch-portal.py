#!/usr/bin/env python3
"""arch-portal — статический агрегатор архитектуры (ADR-0013, этап 2, вариант B).

Собирает модели `docs/arch/` продуктов из `k8s/_platform/products.yaml` + ExInfra (self) в статический
сайт и `index.json` (для агентов/Grafana). Портал читает **только** `docs/arch/`, не код продуктов (ADR-0013 R-критерии).

  python3 tools/arch-portal.py              # dry-run: собрать docs/arch/_render/arch/ (rc=0; «модель не найдена» — не ошибка)
  python3 tools/arch-portal.py --check      # дрейф-гейт: rc=1, если _render/arch/ расходится с построенным
  python3 tools/arch-portal.py --selftest   # фикстуры tools/selftest/arch-portal (без GitHub/сети)
  python3 tools/arch-portal.py --self-only  # только ExInfra (self), без GitHub — для локальной проверки
  python3 tools/arch-portal.py --apply      # собрать и закоммитить _render/arch в локальный GitLab (бот exinfra-bot)

Статус продукта:
  present     — есть docs/arch/arch.yaml → страница со views (из arch.yaml) и ссылками на рендеры
  missing     — 404 на docs/arch/arch.yaml  → страница «модель не найдена» (ожидаемо до ADR-0012), rc=0
  unreachable — HTTP≠404 / нет токена        → ошибка, rc=1 («тишина не подтверждение», ADR-0013 §Комплаенс)

Токены: GITHUB_READ_TOKEN (SOPS, как conveyor) — для продуктов; коммит — GitLab-бот exinfra-bot
(Secret platform/gitlab-bot-token, `GITLAB_URL`/`GITLAB_PROJECT`, как conveyor/promote). ExInfra (self) — локальный checkout,
для него GitHub не нужен.
"""
import argparse
import html as _html
import re
import base64
import datetime
import json
import os
import pathlib
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

import yaml

ROOT = pathlib.Path(os.environ.get("ARCHOPS_ROOT") or os.environ.get("EXINFRA_ROOT") or pathlib.Path(__file__).resolve().parent.parent)
SELF = ROOT / "docs" / "arch"                         # модель ExInfra (self)
PRODUCTS_YAML = ROOT / "k8s" / "_platform" / "products.yaml"
OUT = pathlib.Path(os.environ.get("ARCH_OUT") or ROOT / "docs" / "arch" / "_render" / "arch")
LIKE_C4_VERSION = "1.62.0"

# Портал — отдельная физическая сборка. Конфигурация меняет источники, имя, вход и каталог,
# но не раскладку docs/arch/{type}/{id}, инкременты, ADR, вкладки или навигацию моделей.
DEFAULT_PORTAL = {
    "id": "exinfra",
    "title": "ArchOps",
    "subtitle": "портал архитектуры",
    "domain": "exinfra",
    "home": "exinfra",
    "base_url": "https://v.lim-rel.ru/arch",
    "output": "docs/arch/_render/arch",
    "include_self": True,
}

CSS = """
:root{--ink:#132e49;--blue:#164f93;--green:#006754;--muted:#5b6b7c;--line:#d7e0ea;--bg:#f6f8fb;--side:#0f2238;--side2:#16324f;--side-ink:#dbe7f5}
*{box-sizing:border-box}
body{font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color:var(--ink);margin:0;background:var(--bg)}
a{color:var(--blue)}
.layout{display:grid;grid-template-columns:270px 1fr;min-height:100vh}
/* ---- sidebar ---- */
.side{background:var(--side);color:var(--side-ink);padding:18px 0;display:flex;flex-direction:column;gap:2px;position:sticky;top:0;height:100vh;overflow:auto}
.side .brand{padding:6px 18px 14px;border-bottom:1px solid rgba(255,255,255,.08);margin-bottom:10px}
.side .brand b{font-size:17px;color:#fff;letter-spacing:.2px}
.side .brand span{display:block;font-size:12px;color:#9fb3c8;margin-top:2px}
.side .sec{padding:10px 18px 4px;font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:#8aa0b8}
.side a{display:block;padding:7px 18px;color:var(--side-ink);text-decoration:none;font-size:14px;border-left:3px solid transparent}
.side a:hover{background:var(--side2);color:#fff}
.side a.active{background:var(--side2);color:#fff;border-left-color:#4ea1ff}
.side a .st{display:inline-block;width:7px;height:7px;border-radius:50%;margin-left:6px;vertical-align:middle}
.st.present{background:#3ecf8e}.st.missing{background:#f28b82}.st.unreachable{background:#fdd663}
.side .foot{margin-top:auto;padding:14px 18px;font-size:12px;color:#8aa0b8;border-top:1px solid rgba(255,255,255,.08)}
.side a.nav{display:block;padding:7px 18px;color:var(--side-ink);text-decoration:none;font-size:14px;border-left:3px solid transparent}
.side a.nav.active{background:var(--side2);color:#fff;border-left-color:#4ea1ff}
.side .dom{border-left:3px solid transparent}
.side .dom.on{border-left-color:#4ea1ff;background:rgba(78,161,255,.06)}
.side .domh{display:flex;align-items:center;gap:8px;width:100%;background:none;border:0;color:var(--side-ink);font:inherit;font-size:14px;font-weight:600;padding:8px 18px;cursor:pointer;text-align:left}
.side .domh:hover{background:var(--side2)}
.side .car{display:inline-block;width:12px;color:#8aa0b8;font-size:12px}
.side .domt{flex:1}
.side .cnt{font-size:11px;color:#8aa0b8;font-weight:500}
.side .dombody{display:none;padding:2px 0 6px}
.side .dom.on .dombody{display:block}
.side .domdesc{padding:2px 18px 6px 38px;font-size:12px;color:#8aa0b8;line-height:1.35}
.side a.prod{display:flex;align-items:center;gap:8px;padding:6px 18px 6px 38px;color:var(--side-ink);text-decoration:none;font-size:14px;border-left:0}
.side a.prod.active{color:#fff;background:var(--side2)}
.side a.prod:hover{background:var(--side2)}
.side .subs{display:flex;flex-wrap:wrap;gap:4px 10px;padding:0 18px 6px 52px}
.side a.sub{display:inline-block;padding:1px 7px;border-radius:4px;font-size:12px;color:#9fb3c8;text-decoration:none;border:1px solid rgba(255,255,255,.1)}
.side a.sub:hover{color:#fff;border-color:#4ea1ff}
.side .mut{color:#6f86a0;font-size:11px;margin-left:3px}
.side .typ{margin:2px 0 0 12px;border-left:1px solid rgba(255,255,255,.08)}
.side .typ.root{margin:2px 0 0;border-left:0}
.side .typ.root>.typh{padding-left:18px;font-size:14px;color:var(--side-ink)}
.side .typh{display:flex;align-items:center;gap:6px;width:100%;background:none;border:0;color:#a9bdd2;font:inherit;font-size:13px;font-weight:600;padding:5px 14px 5px 14px;cursor:pointer;text-align:left}
.side .typh:hover{background:var(--side2)}
.side .typt{flex:1}
.side .typbody{display:none}
.side .typ.on .typbody{display:block}
.side .typ .prod{padding-left:26px;font-size:13px}
.side .typ .subs{padding-left:38px}
.side .sidefilter{margin:4px 14px 4px 26px;width:calc(100% - 40px);font:inherit;font-size:12px;padding:4px 8px;border:1px solid rgba(255,255,255,.15);border-radius:5px;background:rgba(255,255,255,.06);color:var(--side-ink)}
.side a.prod.compact{padding:3px 14px 3px 26px;font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:block}
.side a.prod.compact .st{float:right;margin-top:3px}
/* ---- content ---- */
.main{padding:26px 36px;max-width:1200px}
.main h1{font-size:24px;margin:0 0 4px;color:var(--blue)}
.main .lead{color:var(--muted);margin:0 0 18px;font-size:14px}
.crumb{font-size:12px;color:var(--muted);margin-bottom:6px}
.crumb a{color:var(--muted)}
.tabs{display:flex;gap:2px;border-bottom:2px solid var(--line);margin:14px 0 20px}
.tabs button{background:none;border:none;padding:10px 16px;font:inherit;font-weight:600;color:var(--muted);cursor:pointer;border-bottom:2px solid transparent;margin-bottom:-2px}
.tabs button:hover{color:var(--ink)}
.tabs button.on{color:var(--blue);border-bottom-color:var(--blue)}
.tabpane{display:none}.tabpane.on{display:block}
table{border-collapse:collapse;width:100%;background:#fff}
th,td{border:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
th{background:#edf3fa;font-size:13px}
.badge{display:inline-block;padding:2px 10px;border-radius:11px;font-size:13px;font-weight:700}
.present{background:#dff6ee;color:var(--green)}.missing{background:#fdeaea;color:#b42318}.unreachable{background:#fff4d6;color:#8a5a00}
.muted{color:var(--muted)}.maturity{color:var(--muted);font-size:13px}
.placeholder{background:#fdeaea;border:1px solid #f2b8b5;border-radius:8px;padding:16px 20px;margin:16px 0}
.placeholder b{color:#b42318}
.meta{color:var(--muted);font-size:14px}
.domain{margin-top:28px}
.domain h2{border-bottom:none;margin:0 0 4px;font-size:18px}
.domain .desc{margin:0 0 10px;color:var(--muted);font-size:14px}
.views li{margin:4px 0}
.diagram{width:100%;border:1px solid var(--line);border-radius:8px;background:#fff;margin:8px 0}
/* ---- копируемый промпт ---- */
.prompt{background:#0f2238;color:#e6eef8;border-radius:10px;padding:14px 16px;margin:14px 0;font-family:Consolas,"SF Mono",Menlo,monospace;font-size:13px;line-height:1.55;white-space:pre-wrap;position:relative}
.prompt .cp{position:absolute;top:10px;right:10px;background:#2d5b96;color:#fff;border:none;border-radius:6px;padding:5px 10px;font:inherit;font-size:12px;cursor:pointer}
.prompt .cp:hover{background:#3f74bd}
.hint{font-size:13px;color:var(--muted)}
/* ---- tabs для ADR / validation ---- */
.adr{background:#fff;border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:8px 0}
.adr b{color:var(--blue)}
.vok{color:var(--green);font-weight:700}.vbad{color:#b42318;font-weight:700}
@media (max-width:900px){.layout{grid-template-columns:1fr}.side{position:static;height:auto}}
"""

DOMAINS = {
    # key → (заголовок, описание). Домен берётся из arch.yaml продукта (domain:) или products.yaml.
    "exinfra": ("ExInfra — мои проекты", "Платформа и продукты, которые живут на ней (XDiary, Chat, DTF)."),
    "atb": ("АТБ — пилот ArchOps", "Рабочий пилот: архитектура как код для систем банка (реестр CIS). Только обезличенные данные."),
}


def domain_info(key):
    return DOMAINS.get(key, (key, ""))


def load_portal_config(path):
    """Конфигурация одного физического портала + его источники (без deployment-реестра products.yaml)."""
    d = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    p = d.get("portal") or {}
    if not p.get("id") or not p.get("home"):
        raise ValueError(f"{path}: portal.id и portal.home обязательны")
    out = dict(DEFAULT_PORTAL)
    out.update(p)
    out["base_url"] = str(out["base_url"]).rstrip("/")
    out["sources"] = d.get("sources") or []
    if not isinstance(out["sources"], list):
        raise ValueError(f"{path}: sources должен быть списком")
    return out


# ---------- Типы моделей (26.12): docs/arch/{type}/{id}/ — landscape (без id) | products | domains | systems ----------
# Внутри каждого корня — прежняя механика: arch.yaml (current/increments/adrs), increment/{NN}/, adr/{NNNN}/.
# Два режима определяются по факту: в docs/arch/ есть arch.yaml → плоский (legacy); есть каталоги-типы → типизированный.
TYPES = ("landscape", "products", "domains", "systems")
CORPORATE_TYPES = ("landscape", "systems", "domains", "tasks", "products")
TYPE_LABEL = {"landscape": "Ландшафт", "products": "Продукты", "domains": "Сервисные домены", "systems": "Системы"}
CORPORATE_TYPE_LABEL = dict(TYPE_LABEL, domains="Домены", tasks="Задачи")
TYPE_ORDER = {"landscape": 0, "products": 1, "domains": 2, "systems": 3}


def typed_root(type_, id_):
    """Путь корня модели относительно репозитория: docs/arch/landscape (без id) или docs/arch/products/<id>."""
    return "docs/arch/" + type_ + (f"/{id_}" if id_ else "")


def entry_key(type_, id_):
    """Уникальный ключ записи/страницы: landscape → 'landscape'; иначе '<type>/<id>' → 'type-id'."""
    return "landscape" if not id_ else f"{type_}-{id_}"


def self_roots(base):
    """Корни моделей в локальном дереве docs/arch/: [(type, id, root_path)].
    Плоский режим (arch.yaml в корне) → [('landscape', None, base)]. Типизированный: base/<type>/<id>/arch.yaml."""
    out = []
    if (base / "arch.yaml").exists():
        # плоский режим + legacy self-sub (docs/arch/<sub>/arch.yaml, не тип) → products/<sub>
        out.append(("landscape", None, base))
        for sub in sorted(base.iterdir()):
            if sub.is_dir() and sub.name not in TYPES and not sub.name.startswith("_") and (sub / "arch.yaml").exists():
                out.append(("products", sub.name, sub))
        return out
    for t in TYPES:
        d = base / t
        if not d.is_dir():
            continue
        if t == "landscape":
            if (d / "arch.yaml").exists():
                out.append((t, None, d))
            continue
        for sub in sorted(d.iterdir()):
            if sub.is_dir() and (sub / "arch.yaml").exists():
                out.append((t, sub.name, sub))
    return out


SELF_SUBS = ("dtf",)   # LEGACY (до 26.12): подмодели платформы docs/arch/<sub>/ без типа. Новая раскладка — products/<sub>/.


def self_entry_from_root(type_, id_, root, note=None):
    """Entry из локального корня модели (self). product = id или 'exinfra' для landscape (совместимость)."""
    arch = root / "arch.yaml"
    # ключ страницы: landscape → 'exinfra' (совместимость); products/<id> → <id> (как раньше);
    # domains/systems → '<type>-<id>' (чтобы не конфликтовать с продуктом с тем же именем)
    product = "exinfra" if not id_ else (id_ if type_ == "products" else entry_key(type_, id_))
    meta = arch_meta(arch) if arch.exists() else _meta_from({}, product)
    meta["product"] = product          # arch.yaml product может отличаться — ключ страницы определяет раскладка
    # домен: для domains/systems, если arch.yaml не задал явно (дефолт _meta_from = exinfra), домен = id
    dom = meta.get("domain")
    if type_ in ("domains", "systems") and (not dom or dom == "exinfra"):
        dom = id_ or dom or "exinfra"
    svg = self_svg(root)
    try:
        rel = root.resolve().relative_to(ROOT.resolve())
    except ValueError:
        rel = root
    return {
        "product": product, "repo": None, "self": True, "source": "local",
        "type": type_, "id": id_, "root": str(rel).replace("\\", "/"),
        "domain": dom or ("exinfra" if type_ in ("landscape", "products") else (id_ or "exinfra")),
        "model": "present" if arch.exists() else "missing",
        "sha": None, "meta": meta, "svg": svg, "note": note or f"локальная модель {rel}",
    }


def self_entry():
    """ExInfra (self): landscape-корень (первая модель в обоих режимах). Ключ страницы 'exinfra' — совместимость."""
    roots = self_roots(SELF)
    if not roots:
        return self_entry_from_root("landscape", None, SELF)
    t, i_, r = next((x for x in roots if x[0] == "landscape"), roots[0])
    return self_entry_from_root(t, i_, r)


def self_entries():
    """Все self-модели репозитория ExInfra: landscape + products/* (в т.ч. dtf) + domains/* + systems/*."""
    return [self_entry_from_root(t, i_, r) for t, i_, r in self_roots(SELF)]


def self_sub_entry(sub):
    """LEGACY: подмодель docs/arch/<sub>/ (до типизации). Новая раскладка — products/<sub>/ через self_entries()."""
    return self_entry_from_root("products", sub, SELF / sub, note=f"локальная подмодель docs/arch/{sub}/")


ARCH_PATH = "docs/arch/arch.yaml"


def arch_meta(arch_yaml):
    d = yaml.safe_load(arch_yaml.read_text(encoding="utf-8")) or {}
    return _meta_from(d, arch_yaml.parent.name)


def product_entries(p, tokens):
    """Продукт из products.yaml → [entry] по корням репозитория (landscape + products/* + domains/* + systems/*).
    Совместимость: callers ожидают одну entry — используйте product_entries()[0] (landscape или первый).
    Ключ страницы: products/<repo-name> → product (как раньше); остальные — '<type>-<id>'.
    """
    product, repo = p.get("product"), p.get("repo")
    source = (p.get("source") or "github").lower()
    domain = p.get("domain", "exinfra")
    base = {"repo": repo, "source": source, "domain": domain, "self": False, "meta": None, "svg": []}
    if not repo:
        return [{**base, "product": product, "type": "products", "id": product, "root": f"docs/arch/products/{product}",
                 "model": "missing", "note": "нет repo в products.yaml"}]
    if source == "gitlab":
        if not tokens.get("gitlab"):
            return [{**base, "product": product, "type": "products", "id": product, "root": None,
                     "model": "unreachable", "note": "нет GITLAB_TOKEN (бот exinfra-bot) — как conveyor/promote"}]
        status, roots, note = gitlab_roots(repo, tokens["gitlab"], tokens.get("gitlab_url") or GITLAB_URL_DEFAULT)
    else:
        status, roots, note = github_roots(repo, tokens.get("github"))
    repo_name = repo.split("/")[-1].lower()
    if status != "present" or not roots:
        return [{**base, "product": product, "type": "products", "id": product, "root": None,
                 "model": status if status in ("missing", "unreachable") else "missing", "note": note or None,
                 "_expected_root": typed_root("products", repo_name)}]
    out = []
    for r in roots:
        t, i_, root, meta = r["type"], r["id"], r["root"], r["meta"]
        # имя страницы: products/<repo-name> или landscape → product (как раньше, чтобы ссылки/индекс не менялись)
        key = product if (t == "products" and i_ == repo_name) or t == "landscape" else entry_key(t, i_)
        out.append({**base, "product": key, "type": t, "id": i_ if not (t == "products" and i_ == repo_name) else product,
                    "root": root, "model": "present" if meta else "missing", "sha": r.get("sha"),
                    "meta": meta, "domain": (meta or {}).get("domain") or domain})
    return out


def product_entry(p, tokens):
    """LEGACY: первая entry продукта (landscape или products/<repo>)."""
    es = product_entries(p, tokens)
    return next((e for e in es if e["type"] == "landscape"), es[0])


def _meta_from(d, default_product):
    """arch.yaml (dict) → meta портала. Единообразно для всех источников.

    Два формата arch.yaml:
      • инкрементный (CONVENTION §1, 25.12): current (указатель), increments[], adr[]; модели в increment/{NN}/, adr/{NN}/;
      • старый (до 25.12): плоский views[] со stage: current|target — приводится к инкрементному виду:
        views(stage=current) → INC-01, views(stage=target) → INC-02 (draft), чтобы портал работал с обеими раскладками.
    """
    d = d or {}

    def _inc(inc):
        inc = dict(inc or {})
        inc.setdefault("status", "closed" if inc.get("id") == d.get("current") else "draft")
        inc.setdefault("views", [])
        for v in inc["views"]:
            v.setdefault("stage", "current")
        return inc

    # инкрементный формат = в arch.yaml есть ключ `increments` (даже пустой: репозиторий только-ADR с current: null)
    # или ключ `current`; legacy (до 25.12) — только плоский views[]
    if "increments" in d or "current" in d:
        incs = [_inc(x) for x in d["increments"]]
        by_dir = {x.get("directory"): x for x in incs}
        return {
            "product": d.get("product", default_product),
            "domain": d.get("domain", "exinfra"),
            "title": d.get("title") or d.get("product", default_product),
            "owner": d.get("owner"),
            "cis": d.get("cis"),
            "maturity": d.get("maturity", "A0"),
            "engine": d.get("engine", "likec4"),
            "current": d.get("current"),
            "increments": incs,
            "adrs": [dict(a, directory=(a["directory"] if "directory" in a else f"adr/{str(a.get('id', '')).replace('ADR-', '').zfill(2)}"))
                     for a in (d.get("adrs") or []) if isinstance(a, dict)],
            "validation": d.get("validation") or {},
            "sources": d.get("sources") or {},
            "layout": "increment",
            # совместимость: views = views текущего инкремента
            "views": (by_dir.get(_dir_of(d, d.get("current"))) or {}).get("views") or [],
            "target": None,
        }

    # ---- старый плоский формат → инкрементный ----
    views = d.get("views") or []
    for v in views:
        v.setdefault("stage", "current")
    cur_views = [v for v in views if v.get("stage") == "current"]
    tgt_views = [v for v in views if v.get("stage") == "target"] + list(((d.get("target") or {}).get("views")) or [])
    incs = [{"id": "INC-01", "title": "Как есть", "status": "closed", "directory": "increment/01", "views": cur_views, "legacy_root": True}]
    if tgt_views:
        incs.append({"id": "INC-02", "title": "Как будет", "status": "draft", "directory": "increment/02", "views": tgt_views, "legacy_root": True})
    return {
        "product": d.get("product", default_product),
        "domain": d.get("domain", "exinfra"),
        "title": d.get("title") or d.get("product", default_product),
        "owner": d.get("owner"),
        "cis": d.get("cis"),
        "maturity": d.get("maturity", "A0"),
        "engine": d.get("engine", "likec4"),
        "current": "INC-01",
        "increments": incs,
        "adrs": [dict(a, directory=(a["directory"] if "directory" in a else f"adr/{str(a.get('id', '')).replace('ADR-', '').zfill(2)}"))
                 for a in (d.get("adrs") or []) if isinstance(a, dict)],
        "validation": d.get("validation") or {},
        "sources": d.get("sources") or {},
        "layout": "flat",
        "views": cur_views,
        "target": None,
    }


def _dir_of(d, inc_id):
    for x in d.get("increments") or []:
        if isinstance(x, dict) and x.get("id") == inc_id:
            return x.get("directory")
    return None


def _http_json(url, headers):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return json.load(r)



# ---------- Markdown → HTML (минимальный, без зависимостей: заголовки, параграфы, списки, таблицы, код, ссылки) ----------
def _md_inline(t):
    t = _html.escape(t, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<i>\1</i>", t)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', t)
    return t


def _md_images(html, img_base):
    """Ссылки на png/svg внутри ADR → <img> (если файл опубликован рядом), с подписью из alt. Ссылки на .md → на страницы ADR."""
    def rep(m):
        href = m.group(1)
        name = href.rsplit("/", 1)[-1]
        if re.search(r"\.(png|svg)$", href, re.I):
            return f'<figure><img class="diagram" src="{img_base}{name}" alt="{name}" width="100%"></figure>'
        return m.group(0)
    return re.sub(r'<a href="([^"]+)">[^<]*</a>', lambda m: rep(m) if re.search(r"\.(png|svg)$", m.group(1), re.I) else m.group(0), html)


def md_to_html(md):
    """Минимальный рендер Markdown для текстов ADR. Не претендует на полный CommonMark — только то, что есть в ADR."""
    out, i, lines = [], 0, md.splitlines()
    in_code, code_buf = False, []
    para = []

    def flush_para():
        if para:
            out.append("<p>" + _md_inline(" ".join(para)) + "</p>")
            para.clear()

    while i < len(lines):
        ln = lines[i]
        if ln.strip().startswith("```"):
            flush_para()
            if in_code:
                out.append("<pre><code>" + _html.escape("\n".join(code_buf), quote=False) + "</code></pre>")
                code_buf, in_code = [], False
            else:
                in_code = True
            i += 1
            continue
        if in_code:
            code_buf.append(ln)
            i += 1
            continue
        # frontmatter
        if i == 0 and ln.strip() == "---":
            j = i + 1
            while j < len(lines) and lines[j].strip() != "---":
                j += 1
            i = j + 1
            continue
        # таблица
        if ln.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
            flush_para()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not re.match(r"^\s*:?-{2,}", cells[0]):
                    rows.append(cells)
                i += 1
            if rows:
                th = "".join(f"<th>{_md_inline(c)}</th>" for c in rows[0])
                body = "".join("<tr>" + "".join(f"<td>{_md_inline(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
                out.append(f"<table><tr>{th}</tr>{body}</table>")
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if m:
            flush_para()
            if len(m.group(1)) == 1 and not out:
                pass   # H1 документа — заголовок страницы уже есть (adr_page), пропускаем
            else:
                lvl = min(len(m.group(1)), 6)       # уровень как в документе (## → h2): h1 документа пропускается, страница даёт свой
                out.append(f"<h{lvl}>{_md_inline(m.group(2))}</h{lvl}>")
            i += 1
            continue
        if re.match(r"^\s*[-*+]\s+", ln):
            flush_para()
            items = []
            while i < len(lines) and re.match(r"^\s*[-*+]\s+", lines[i]):
                items.append("<li>" + _md_inline(re.sub(r"^\s*[-*+]\s+", "", lines[i])) + "</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        if re.match(r"^\s*\d+\.\s+", ln):
            flush_para()
            items = []
            while i < len(lines) and re.match(r"^\s*\d+\.\s+", lines[i]):
                items.append("<li>" + _md_inline(re.sub(r"^\s*\d+\.\s+", "", lines[i])) + "</li>")
                i += 1
            out.append("<ol>" + "".join(items) + "</ol>")
            continue
        if re.match(r"^\s*>\s*", ln):
            flush_para()
            q = []
            while i < len(lines) and re.match(r"^\s*>\s*", lines[i]):
                q.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            out.append("<blockquote>" + _md_inline(" ".join(q)) + "</blockquote>")
            continue
        if ln.strip() == "":
            flush_para()
        else:
            para.append(ln.strip())
        i += 1
    flush_para()
    if in_code and code_buf:
        out.append("<pre><code>" + _html.escape("\n".join(code_buf), quote=False) + "</code></pre>")
    return "\n".join(out)


# ---------- Источники: каждый возвращает (status, meta|None, sha|None, note|None) ----------
# status: 'present' | 'missing' | 'unreachable'


ARCH_RE = re.compile(r"^docs/arch(?:/(landscape|products|domains|systems)(?:/([^/]+))?)?/arch\.yaml$")


def _roots_from_paths(paths):
    """Пути arch.yaml в репозитории → [(type, id, root)] (root без '/arch.yaml'). Плоский корень = landscape.
    paths — все пути репозитория (GitHub tree recursive / GitLab tree recursive)."""
    out = []
    for pth in paths:
        m = ARCH_RE.match(pth)
        if not m:
            continue
        t, i_ = m.group(1) or "landscape", m.group(2)
        out.append((t, i_, pth[:-len("/arch.yaml")]))
    # сортировка: landscape, products, domains, systems; внутри — по id
    out.sort(key=lambda x: (TYPE_ORDER.get(x[0], 9), x[1] or ""))
    return out


def github_tree_paths(repo, token):
    """Все пути main (blob) одним запросом: git/trees/main?recursive=1. Пусто при ошибке."""
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        d = _http_json(f"https://api.github.com/repos/{repo}/git/trees/main?recursive=1", headers)
        return [x["path"] for x in d.get("tree", []) if x.get("type") == "blob"], None
    except urllib.error.HTTPError as e:
        if e.code == 404:
            try:
                _http_json(f"https://api.github.com/repos/{repo}", headers)
                return [], "missing"          # репозиторий доступен, но trees/main нет (пустой репозиторий)
            except urllib.error.HTTPError as pe:
                why = "нет GITHUB_READ_TOKEN (репозиторий приватный)" if not token else f"токен не даёт доступа (GitHub HTTP {pe.code})"
                return [], f"unreachable:{why}"
        return [], f"unreachable:GitHub HTTP {e.code}"
    except (urllib.error.URLError, json.JSONDecodeError) as e:
        return [], f"unreachable:GitHub: {e}"


def github_arch(repo, token):
    """GitHub: все корни моделей в репозитории → (status, [(meta, sha, type, id, root)], note).
    Совместимость: callers ожидают один корень — используйте github_roots()."""
    roots = github_roots(repo, token)
    return roots


def github_roots(repo, token):
    """GitHub → (status, [dict(type,id,root,meta,sha)], note). status: present|missing|unreachable.
    Один tree-запрос на репозиторий; arch.yaml каждого корня читается отдельно (обычно 1–3 шт.)."""
    paths, err = github_tree_paths(repo, token)
    if err and not paths:
        if err.startswith("unreachable:"):
            return "unreachable", [], err[len("unreachable:"):]
        return "missing", [], None
    roots = _roots_from_paths(paths)
    if not roots:
        return "missing", [], None
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    out = []
    fallback_product = repo.split("/")[-1].lower()
    for t, i_, root in roots:
        try:
            raw = _http_json(f"https://api.github.com/repos/{repo}/contents/{root}/arch.yaml", headers)
            d = yaml.safe_load(base64.b64decode(raw["content"]).decode("utf-8")) or {}
            sha = raw.get("sha", "")[:7] or None
            out.append({"type": t, "id": i_, "root": root, "meta": _meta_from(d, i_ or fallback_product), "sha": sha})
        except Exception:  # noqa: BLE001 — один битый arch.yaml не должен ронять остальные
            out.append({"type": t, "id": i_, "root": root, "meta": None, "sha": None})
    return "present", out, None


def gitlab_tree_paths(project, token, base):
    """Все пути main (blobs) через repository/tree?recursive=true (постранично). → ([paths], note|None)."""
    b = base.rstrip("/")
    pid = urllib.parse.quote(str(project), safe="")
    headers = {"PRIVATE-TOKEN": token or ""}
    paths, page = [], 1
    try:
        while True:
            items = _http_json(f"{b}/api/v4/projects/{pid}/repository/tree?ref=main&recursive=true&per_page=100&page={page}", headers)
            if not isinstance(items, list) or not items:
                break
            paths += [x["path"] for x in items if x.get("type") == "blob"]
            if len(items) < 100:
                break
            page += 1
        return paths, None
    except urllib.error.HTTPError as e:
        if e.code == 404:
            try:
                _http_json(f"{b}/api/v4/projects/{pid}", headers)
                return [], "missing"
            except urllib.error.HTTPError as pe:
                return [], f"unreachable:GitLab: нет доступа к проекту (HTTP {pe.code})"
            except Exception:  # noqa: BLE001
                return [], "unreachable:GitLab: не удалось проверить доступ к проекту"
        return [], f"unreachable:GitLab HTTP {e.code}"
    except (urllib.error.URLError, json.JSONDecodeError) as e:
        return [], f"unreachable:GitLab: {e}"


def gitlab_roots(project, token, base):
    """GitLab → (status, [dict(type,id,root,meta,sha)], note)."""
    b = base.rstrip("/")
    pid = urllib.parse.quote(str(project), safe="")
    headers = {"PRIVATE-TOKEN": token or ""}
    paths, err = gitlab_tree_paths(project, token, b)
    if err and not paths:
        if err.startswith("unreachable:"):
            return "unreachable", [], err[len("unreachable:"):]
        return "missing", [], None
    roots = _roots_from_paths(paths)
    if not roots:
        return "missing", [], None
    sha = None
    try:
        c = _http_json(f"{b}/api/v4/projects/{pid}/repository/commits?ref_name=main&per_page=1", headers)
        sha = (c[0].get("id", "") or "")[:7] or None if c else None
    except Exception:  # noqa: BLE001
        pass
    fallback_product = str(project).split("/")[-1].lower()
    out = []
    for t, i_, root in roots:
        try:
            req = urllib.request.Request(f"{b}/api/v4/projects/{pid}/repository/files/{urllib.parse.quote(root + '/arch.yaml', safe='')}/raw?ref=main", headers=headers)
            with urllib.request.urlopen(req, timeout=30) as r:
                d = yaml.safe_load(r.read().decode("utf-8")) or {}
            out.append({"type": t, "id": i_, "root": root, "meta": _meta_from(d, i_ or fallback_product), "sha": sha})
        except Exception:  # noqa: BLE001
            out.append({"type": t, "id": i_, "root": root, "meta": None, "sha": sha})
    return "present", out, None


def gitlab_arch(project, token, base):
    """LEGACY-обёртка: первый корень (landscape) в старом формате (status, meta, sha, note)."""
    st, roots, note = gitlab_roots(project, token, base)
    if st != "present" or not roots:
        return st, None, None, note
    r = roots[0]
    return "present", r["meta"], r["sha"], None


def gitlab_tree(project, path, token, base):
    """Список файлов в каталоге репозитория (GitLab API) → [имена]."""
    pid = urllib.parse.quote(str(project), safe="")
    headers = {"PRIVATE-TOKEN": token or ""}
    try:
        items = _http_json(f"{base.rstrip('/')}/api/v4/projects/{pid}/repository/tree?ref=main&per_page=100&path={urllib.parse.quote(path, safe='')}", headers)
        return [i["name"] for i in items if i.get("type") == "blob"]
    except Exception:  # noqa: BLE001
        return []


def gitlab_raw(project, path, token, base):
    """Содержимое файла из репозитория (bytes) или None."""
    pid = urllib.parse.quote(str(project), safe="")
    headers = {"PRIVATE-TOKEN": token or ""}
    try:
        req = urllib.request.Request(
            f"{base.rstrip('/')}/api/v4/projects/{pid}/repository/files/{urllib.parse.quote(path, safe='')}/raw?ref=main", headers=headers)
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except Exception:  # noqa: BLE001
        return None


RENDER_MANIFEST = "_render/manifest.json"


def _fetch_manifest(base_get, product, token, base, root="docs/arch"):
    """manifest рендеров { 'increment/01': [view ids], 'adr/0013': [...] } или {}.
    base_get(product, path, token, base) -> bytes|None (path относительный корню репозитория)."""
    raw = base_get(product, f"{root}/{RENDER_MANIFEST}", token, base)
    if not raw:
        return {}
    try:
        m = json.loads(raw.decode("utf-8-sig"))   # utf-8-sig: устойчиво к BOM от PowerShell Set-Content -Encoding UTF8
        return m if isinstance(m, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def fetch_product_svg(entry, tokens):
    """SVG продуктов из GitLab по manifest → { 'increment/01/index': bytes, 'adr/0013/option1': bytes, ... }.

    Ключ — '<dir>/<view>' (без .svg); в портале ложится в <product>/<dir>/svg/<view>.svg.
    """
    if entry.get("source") != "gitlab" or entry["model"] != "present" or not tokens.get("gitlab"):
        return {}
    base = tokens.get("gitlab_url") or GITLAB_URL_DEFAULT
    root = entry.get("root") or entry.get("_root") or "docs/arch"   # типизированный корень docs/arch/{type}/{id}
    man = _fetch_manifest(gitlab_raw, entry["repo"], tokens["gitlab"], base, root)
    out = {}
    for d, views in man.items():
        for v in views or []:
            data = gitlab_raw(entry["repo"], f"{root}/_render/{d}/svg/{v}.svg", tokens["gitlab"], base)
            if data:
                out[f"{d}/{v}"] = data
    return out


def self_manifest(root):
    """manifest рендеров локальной модели (self) — из файла."""
    f = root / "_render" / "manifest.json"
    if not f.exists():
        return {}
    try:
        m = json.loads(f.read_text(encoding="utf-8-sig"))
        return m if isinstance(m, dict) else {}
    except ValueError:
        return {}


def self_svg(root):
    """SVG локальной модели по manifest → { '<dir>/<view>': bytes }."""
    out = {}
    for d, views in self_manifest(root).items():
        for v in views or []:
            f = root / "_render" / d / "svg" / f"{v}.svg"
            if f.exists():
                out[f"{d}/{v}"] = f.read_bytes()
    return out


def collect(args, portal=None):
    portal = portal or DEFAULT_PORTAL
    entries = self_entries() if portal.get("include_self", True) else []
    # продукты из products.yaml: у каждого может быть несколько корней (landscape + products/* + domains/* + systems/*)
    taken = {e["product"] for e in entries}
    if not args.self_only:
        tokens = {
            "github": os.environ.get("GITHUB_READ_TOKEN"),
            "gitlab": os.environ.get("GITLAB_TOKEN"),
            "gitlab_url": os.environ.get("GITLAB_URL", GITLAB_URL_DEFAULT),
        }
        products = portal.get("sources")
        if products is None:
            products = yaml.safe_load(PRODUCTS_YAML.read_text(encoding="utf-8"))["products"]
        products = [p for p in products if (p.get("arch") or "remote") != "local"]   # arch: local → self (добавлены выше)
        if args.products:
            products = [p for p in products if p.get("product") in args.products]
        for p in products:
            for e in product_entries(p, tokens):
                if e["model"] == "present" and e.get("source") == "gitlab":
                    svg = fetch_product_svg(e, tokens)
                    e["svg"] = sorted(svg)
                    e["_svg_data"] = svg
                if e["product"] in taken and e["model"] == "missing":
                    continue   # self-версия приоритетнее (arch: local)
                taken.add(e["product"])
                entries.append(e)
    # тексты ADR → HTML (+ картинки ADR из репозитория/checkout)
    tokens_all = {"gitlab": os.environ.get("GITLAB_TOKEN"), "github": os.environ.get("GITHUB_READ_TOKEN"),
                  "gitlab_url": os.environ.get("GITLAB_URL", GITLAB_URL_DEFAULT)}
    for e in entries:
        if e["model"] != "present":
            continue
        m = e["meta"] or {}
        texts = fetch_adr_texts(e, tokens_all, None)
        if not texts:
            continue
        imgs = {}
        htmls = {}
        for aid, md in texts.items():
            h = md_to_html(md)
            # картинки: ссылки вида ../arch/_render/png/x.png → <product>/adr/img/<name>; файл берём из self _render или API
            for href in set(re.findall(r'<a href="([^"]+\.(?:png|svg))">', h)):
                name = href.rsplit("/", 1)[-1]
                data = None
                if e.get("self"):
                    # self: ищем файл по всему docs/arch/_render/**/<name> (раскладка менялась: корень → increment/NN, adr/NN)
                    # и по относительному пути от каталога текста ADR (docs/adr/diagrams/0013/x.svg)
                    base_root = (SELF / e["sub"]) if e.get("sub") else (ROOT / "docs/arch")
                    a_file = next((x.get("file") for x in (m.get("adrs") or []) if x.get("id") == aid), None)
                    cands = []
                    if a_file:
                        cands.append((ROOT / a_file).parent / href)
                    cands += [base_root / "_render" / href.rsplit("/", 2)[-2] / name,
                              ROOT / "docs/arch/_render" / href.rsplit("/", 2)[-2] / name,
                              ROOT / href.lstrip("./")]
                    cands += sorted(base_root.glob(f"_render/**/{name}")) + sorted((ROOT / "docs/arch/_render").glob(f"**/{name}"))
                    for cand in cands:
                        if cand.exists() and cand.is_file():
                            data = cand.read_bytes()
                            break
                else:
                    src = e.get("source")
                    tok = tokens_all.get("gitlab") if src == "gitlab" else tokens_all.get("github")
                    rp = re.sub(r"^(\.\./|\./)+", "", href)
                    if not rp.startswith("docs/"):
                        rp = "docs/arch/" + rp
                    if src == "gitlab" and tok:
                        data = gitlab_raw(e["repo"], rp, tok, tokens_all["gitlab_url"])
                    elif src == "github" and tok:
                        try:
                            hdr = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {tok}"}
                            raw = _http_json(f"https://api.github.com/repos/{e['repo']}/contents/{urllib.parse.quote(rp, safe='/')}", hdr)
                            data = base64.b64decode(raw["content"])
                        except Exception:  # noqa: BLE001
                            data = None
                if data:
                    imgs[name] = data
            h = _md_images(h, "img/")
            htmls[aid] = h
        # второй проход: [ADR-0012](ADR-0012-*.md) → adr/ADR-0012.html, если такой ADR тоже опубликован у продукта
        published = set(htmls)
        def _adr_link(mm):
            label, href = mm.group(1), mm.group(2)
            found = re.search(r"(ADR-\d{3,4})", href) or re.search(r"(ADR-\d{3,4})", label)
            if found and found.group(1) in published:
                # label-имя файла («ADR-0012-architecture-as-code.md») → читаемое «ADR-0012»
                lbl = found.group(1) if re.search(r"ADR-\d{3,4}.*\.md$", label) else label
                return f'<a href="{found.group(1)}.html">{lbl}</a>'
            return mm.group(0)
        for aid in list(htmls):
            htmls[aid] = re.sub(r'<a href="([^"]+\.md)">([^<]+)</a>', _adr_link, htmls[aid])
        m["_adr_html"] = htmls
        m["_adr_img"] = imgs
    return entries


TOC_THRESHOLD = 12   # больше view — показываем оглавление с фильтром, схемы свёрнуты (страница не весит десятки МБ)


def _diagrams(views, svg, prefix):
    """Список представлений + SVG. svg — set ключей '<view>'; prefix — каталог с SVG.
    Много view (>TOC_THRESHOLD): оглавление (поиск по подстроке) + каждая схема в <details> — открытие по клику."""
    items = []
    for v in views or []:
        vid = v.get("id")
        title = v.get("title", "")
        if vid in svg:
            link = f"<a href=\"{prefix}{vid}.svg\" target=\"_blank\">{vid}</a>"
            img = f"<img class=\"diagram\" src=\"{prefix}{vid}.svg\" alt=\"{_html.escape(title)}\" loading=\"lazy\">"
        else:
            link, img = vid, "<p class=\"muted\">SVG не опубликован</p>"
        items.append((vid, title, v.get("level", "?"), link, img))
    if not items:
        return "<p class=\"muted\">Представлений нет.</p>"
    if len(items) <= TOC_THRESHOLD:
        return "<ul class=\"views\">" + "".join(
            f"<li>{l} — {_html.escape(t)} <span class=\"maturity\">({lv})</span></li>{im}" for _, t, lv, l, im in items) + "</ul>"
    # много: оглавление + details
    toc = "".join(f"<li data-toc><a href=\"#v-{_html.escape(vid)}\">{_html.escape(vid)}</a> <span class=\"muted\">— {_html.escape(t)}</span></li>"
                  for vid, t, _, _, _ in items)
    blocks = "".join(
        f"<details class=\"vblock\" id=\"v-{_html.escape(vid)}\" data-title=\"{_html.escape(vid + ' ' + t, quote=True)}\">"
        f"<summary>{_html.escape(vid)} <span class=\"muted\">— {_html.escape(t)} ({lv})</span></summary>"
        f"<p class=\"meta\">{l} <span class=\"maturity\">открыть SVG в новой вкладке</span></p>{im}</details>"
        for vid, t, lv, l, im in items)
    return (f"<div class=\"toc\"><input class=\"tocfilter\" type=\"search\" placeholder=\"Фильтр по имени/описанию ({len(items)})…\" oninput=\"tocFilter(this)\">"
            f"<ul class=\"toclist\">{toc}</ul></div>{blocks}")


def _inc_pane(entry, inc, svg_by_dir, active_tab, is_current):
    """Панель инкремента: статус, QG, представления (+ SVG). svg_by_dir: {'increment/01': {'index', ...}}."""
    d = inc.get("directory") or ""
    svg = svg_by_dir.get(d, set())
    qg = inc.get("qg") or {}
    status = {"closed": "закрыт (QG пройден)", "in-progress": "в работе", "draft": "черновик"}.get(inc.get("status"), inc.get("status"))
    head = (f"<p class=\"meta\"><b>{inc.get('id')}</b> · {inc.get('title', '')} · <span class=\"badge {'present' if is_current else 'unreachable'}\">"
            f"{'current' if is_current else status}</span>"
            + (f" · закрыт {qg.get('closed')}" if qg.get("closed") else "") + "</p>")
    return head + _diagrams(inc.get("views"), svg, entry.get("assets_base", "") + f"{d}/svg/")


def _adr_text_path(a):
    """Путь к тексту ADR (markdown) относительно корня репозитория: a['file'] или docs/adr/<id-slug> (поиск)."""
    f = a.get("file")
    return f


def fetch_adr_texts(entry, tokens, listing):
    """Тексты ADR продукта → {adr_id: markdown}. listing(product, path, token, base) → [имена].
    self: из файла; remote: через API по listing каталога docs/adr."""
    out = {}
    for a in (entry["meta"] or {}).get("adrs") or []:
        if not isinstance(a, dict):
            continue
        aid = a.get("id")
        f = a.get("file")
        if not aid or not f:
            continue
        if entry.get("self") or entry.get("_adr_local"):
            # self (и фикстуры selftest): путь 'file' всегда относительно корня репозитория
            pth = ROOT / f
            if not pth.exists() and entry.get("root"):
                pth = ROOT / entry["root"] / f          # file может быть задан относительно корня модели
            if not pth.exists() and entry.get("sub"):
                pth = SELF / entry["sub"] / f             # legacy self-sub
            if pth.exists():
                out[aid] = pth.read_text(encoding="utf-8")
        else:
            src = entry.get("source")
            tok = tokens.get("gitlab") if src == "gitlab" else tokens.get("github")
            base = tokens.get("gitlab_url") if src == "gitlab" else None
            data = None
            if src == "gitlab" and tok:
                data = gitlab_raw(entry["repo"], f, tok, base)
            elif src == "github" and tok:
                try:
                    import base64 as _b64
                    hdr = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {tok}"}
                    raw = _http_json(f"https://api.github.com/repos/{entry['repo']}/contents/{urllib.parse.quote(f, safe='/')}", hdr)
                    data = _b64.b64decode(raw["content"])
                except Exception:  # noqa: BLE001
                    data = None
            if data:
                out[aid] = data.decode("utf-8", errors="replace")
    return out


def adr_page(entry, a, md_html, entries, portal=None):
    """Страница текста ADR: <product>/adr/<id>.html — тот же shell, что и продукт."""
    portal = portal or DEFAULT_PORTAL
    title = f"{a.get('id')} — {a.get('title', '')}"
    side = _sidebar(entries, entry["product"], base="../../", portal=portal)
    body = (f"<div class=\"crumb\"><a href=\"../../overview.html\">← обзор</a> · <a href=\"../index.html\">{entry['product']}</a> · ADR</div>"
            f"<h1>{_html.escape(a.get('id') or '')}: {_html.escape(a.get('title') or '')}</h1>"
            f"<div class=\"adrdoc\">{md_html}</div>")
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{_html.escape(title)}</title>
<style>{CSS}</style>
<style>.adrdoc{{max-width:980px;line-height:1.6}}.adrdoc h2{{margin-top:28px}}.adrdoc h3{{margin-top:20px;font-size:17px}}.adrdoc table{{margin:10px 0;font-size:14px}}.adrdoc pre{{background:#0f2238;color:#e6eef8;padding:12px 14px;border-radius:8px;overflow:auto}}.adrdoc blockquote{{border-left:3px solid var(--line);margin:10px 0;padding:4px 14px;color:var(--muted)}}.adrdoc figure{{margin:10px 0}}.adrdoc img{{max-width:100%}}
.toc{{margin:8px 0 14px}}.tocfilter{{font:inherit;padding:7px 10px;border:1px solid var(--line);border-radius:6px;width:min(520px,100%)}}
.toclist{{columns:2;column-gap:24px;margin:10px 0 0;padding-left:18px;font-size:14px}}.toclist li{{break-inside:avoid;margin:2px 0}}
.vblock{{background:#fff;border:1px solid var(--line);border-radius:8px;padding:6px 14px;margin:8px 0}}
.vblock>summary{{cursor:pointer;font-weight:600;color:var(--blue)}}.vblock[open]>summary{{margin-bottom:6px}}
.draftnote{{background:#e8f1fd;border:1px solid #9cc3f0;border-left:4px solid var(--blue);border-radius:8px;padding:10px 14px;margin:0 0 14px;font-size:14px;line-height:1.55}}
.tabjump{{margin-left:10px;padding:4px 10px;border:1px solid var(--blue);background:#fff;color:var(--blue);border-radius:6px;cursor:pointer;font:inherit}}
.tabjump:hover{{background:var(--blue);color:#fff}}</style>
<div class="layout"><aside class="side">{side}</aside><main class="main">{body}</main></div>
{JS}"""


def _adr_pane(m, svg_by_dir):
    """Вкладка ADR: список решений (текст) + модели-варианты (SVG по manifest adr/{NN})."""
    adrs = m.get("adrs") or []
    if not adrs:
        return "<p class=\"muted\">ADR не заведены (arch.yaml: adrs). Модели-вариантов нет.</p>"
    blocks = []
    for a in adrs:
        d = a.get("directory") or ""
        svg = svg_by_dir.get(d, set())
        views = sorted(svg)
        st = {"proposed": "предложено", "accepted": "принято", "rejected": "отклонено", "superseded": "заменено"}.get(a.get("status"), a.get("status") or "")
        link = (f" · <a href=\"adr/{a.get('id')}.html\">текст ADR →</a>" if m.get("_adr_html", {}).get(a.get("id")) else
                (f" · <a href=\"{a['file']}\">исходник (.md)</a>" if a.get("file") else ""))
        head = (f"<div class=\"adr\"><b>{a.get('id')}</b> — {a.get('title', '')} <span class=\"maturity\">({st})</span>{link}"
                + (f" <span class=\"muted\">{a.get('file')}</span>" if a.get("file") and not m.get("_adr_html", {}).get(a.get("id")) else "") + "</div>")
        if views:
            vt = {v.get("id"): v.get("title", "") for v in (a.get("views") or [])}
            head += "".join(
                f"<h3 class=\"muted\" style=\"margin:14px 0 2px;font-size:15px\">{vt.get(v, v)}</h3>"
                f"<img class=\"diagram\" src=\"{d}/svg/{v}.svg\" alt=\"{a.get('id')} {v}\" loading=\"lazy\">"
                for v in views)
        elif d:
            head += "<p class=\"hint\">Модели-варианты не опубликованы (adr/{NN}/ + arch.ps1 export).</p>"
        blocks.append(head)
    return "".join(blocks)


AGENT_PROMPT = """Ты — архитектор. Перед любой задачей по изменению прочитай модель архитектуры портала.
1. Индекс портала: GET https://v.lim-rel.ru/arch/index.json — домены, продукты (current, increments[], adr[], model, sha).
2. Модель продукта: репозиторий из поля repo → docs/arch/arch.yaml → current (закрытый инкремент) → increment/{NN}/model.c4.
   Изменение = НОВЫЙ инкремент (копия текущего), не правка закрытого; решения — adr/{NN}/ (текст + модели-варианты).
3. Инструменты (ExInfra): pwsh tools/arch/arch.ps1 validate|impact <element>|lint [-Increment NN | -Adr NN | -All].
4. Правила: docs/arch/CONVENTION.md (R1–R8; current — указатель, закрытие инкремента = QG). Не меняй модель без ADR при значимой развилке.
5. Отвечай со ссылками на элементы модели (id) и на ADR; если модели нет — скажи прямо, не выдумывай.
Подробный регламент: https://v.lim-rel.ru/arch/prompt.html"""

# Подробный промпт «как поставлять архитектуру» — страница /arch/prompt.html (копируемый блок целиком).
ARCHITECT_PROMPT = """ЧТО ИЗМЕНИЛОСЬ
Работа с архитектурой переводится на ArchOps: архитектура поставляется как код (LikeC4, docs/arch/) через платформу ExInfra.
Модель — источник правды. Рисунки, схемы в wiki и «по памяти» больше не являются описанием архитектуры.
Норма: ExInfra/docs/arch/CONVENTION.md (ADR-0012, ADR-0013). Эта запись — краткий регламент; конвенция — авторитет.

КАК ТЕПЕРЬ РАБОТАТЬ (через платформу)
1. Перед любой задачей — прочитай модель, не восстанавливай состав по памяти:
   docs/arch/arch.yaml → current (закрытый инкремент = «как есть») → increment/{NN}/model.c4, views.c4.
   Портал (читать): https://v.lim-rel.ru/arch/ — своя страница продукта · индекс для агентов: /arch/index.json.
2. Вопрос «что где работает / что затронет X» — отвечай со ссылками на элементы модели (id) и ADR:
   pwsh tools/arch/arch.ps1 impact -Element <FQN>        (по current; -Increment NN — по черновику)
3. Любое изменение архитектуры = НОВЫЙ ИНКРЕМЕНТ, не правка существующего:
   cp -r docs/arch/increment/01 docs/arch/increment/02  (инкремент — отдельный LikeC4-проект)
   → правь копию → arch.yaml: increments[] += INC-02 (status: draft) → validate -Increment 02 → PR.
   Закрытый инкремент (current) не редактируется.
4. Закрытие инкремента = Quality Gate, а не «я перенёс»:
   validate ✓ · lint ✓ · drift ✓ · impact приложен → status: closed, current: INC-02 (тот же MR).
   Пока QG не пройден — current не меняется.
5. Значимая развилка — ADR: docs/arch/adr/{NN}/ (текст + модели-варианты, view option1…N).
   ADR и инкременты — независимые процессы; если инкремент исполняет ADR — metadata.adr в модели.
6. Платформенное (сервисы exinfra.*, ландшафт парка) — не описывай у себя: ссылайся по FQN
   (svc -> exinfra.apim). Нужно изменить платформенное — MR в ExInfra с пометкой arch:, ревью @DO.

СХЕМА ДОКУМЕНТОВ (docs/arch/ продукта — что где лежит)
  arch.yaml                         манифест: current, increments[] (id/title/status/directory/views/qg), adrs[], sources
  README.md                         зачем, владелец, что когда обновлять
  increment/{NN}/model.c4           МОДЕЛЬ инкремента: элементы, связи, metadata, deployment {}   — источник правды
  increment/{NN}/views.c4           представления L1/L2/L3 + раскладка
  increment/{NN}/platform.c4        копия exinfra.* (только для ссылок по FQN); обновляет CI, не руки
  increment/{NN}/                   самостоятельный LikeC4-проект; новый = копия предыдущего
  adr/{NNN}/ADR-{NNN}.md            ADR — ТЕКСТ: Контекст → Варианты (таблица: #, суть, view, +/−) → Решение → Последствия
  adr/{NNN}/model.c4 + views.c4     ADR — МОДЕЛИ-ВАРИАНТЫ: отдельный LikeC4-проект; общие элементы один раз,
                                    появляющееся — newElement (пунктир); один view на вариант: option1, option2, …
                                    Выбранный вариант фиксируется в тексте ADR; ADR без схем — только текст (directory: null)
  _render/manifest.json             { "increment/01": [views], "adr/002": [views] } — по нему портал берёт SVG (коммитит CI)
  Связь ADR ↔ инкремент — только мягкая: metadata.adr в модели инкремента, который исполняет решение.
  Существующий ADL продукта (Loop/docs/arch/design у DTF, ADL/ у АТБ) остаётся владельцем ТЕКСТОВ решений:
  в docs/arch/adr/ кладутся модели-варианты (и короткая запись со ссылкой на канонический текст), не копия ADL.

ПРАВИЛА МОДЕЛИ (CONVENTION, обязательны)
  R1  У каждого элемента metadata.source (путь в git) или metadata.card (карточка). Элемент без адреса — рисунок.
  R2  metadata.env ⊂ {dev, test, stage, prod}; узлы — из ansible/inventory/hosts.yml или products.yaml.
  R3  Продукт = product, его сервисы = container; платформенные — только по FQN через копию platform.c4.
  R4  Связь с другим продуктом — с description и metadata.adr. Скрытые связи — долг.
  R5  Уровни: L1 контекст, L2 контейнеры, L3 развёртывание; L4 — по желанию.
  R6  Удаление/переименование элемента — в MR вывод impact.
  R7  Секреты, IP внешних провайдеров, токены, ПДн — НЕ в модели.
  R8  current — указатель на закрытый инкремент, не копия. Копий модели между инкрементами нет.
  •   Модель своего продукта — твоя зона (@AR). ExInfra/docs/arch/ и чужие docs/arch/ — не твои: только чтение.
  •   Любое утверждение — с путём/фактом. «Тишина — не подтверждение»: нет модели ≠ «всё хорошо».
  •   Проект ≠ факт: модель — задуманное; фактическое сверяет drift-гейт платформы.

ЗРЕЛОСТЬ (arch.yaml: maturity): A0 рисунки · A1 as-code · A2 linked · A3 на портале · A4 drift ✓ · A5 агенты.

ЧТО ДЕЛАЕТ ПЛАТФОРМА (пользоваться, не делать самому)
  Портал (сборка docs/arch/ всех репозиториев, рендер, публикация) · likec4 validate, arch-lint, drift-гейт в CI ·
  arch.ps1 validate|format|export|impact|lint [-Increment NN|-Adr NN|-All] · ландшафт и платформенные сервисы.

ФОРМАТ ОТВЕТА
  • вопрос про архитектуру → краткий ответ + ссылки на id элементов / ADR / путь к файлу;
  • изменение → файлы модели (инкремент NN) + validate + impact; после QG — отдельный MR на current;
  • чего нет в модели или репозитории — «не найдено», не додумывай; предложи шаг (AR-01 / AR-02).

ССЫЛКИ
  Конвенция: ExInfra/docs/arch/CONVENTION.md · Промпты: ExInfra/docs/arch/prompts/ (AR-00…AR-05)
  Портал: https://v.lim-rel.ru/arch/ · Индекс: https://v.lim-rel.ru/arch/index.json"""


def page(entry, entries, portal=None):
    """Страница продукта: sidebar + вкладки Current / Increments / ADR / Validation (инкрементная модель)."""
    portal = portal or DEFAULT_PORTAL
    p = entry["product"]
    m = entry["meta"] or {}
    # SVG: self → ключи '<dir>/<view>' из manifest; gitlab → те же ключи; старый формат (flat) → корневые view в 'svg/'
    svg_by_dir = {}
    for key in entry.get("svg") or []:
        if "/" in key:
            d, v = key.rsplit("/", 1)
            svg_by_dir.setdefault(d, set()).add(v)
        else:
            svg_by_dir.setdefault("", set()).add(key)   # корневые SVG (старая раскладка)
    title = m.get("title") or p
    crumb = f"<div class=\"crumb\"><a href=\"{entry.get('side_base', '../')}overview.html\">← обзор</a> · {m.get('domain', '')}</div>"

    if entry["model"] == "missing":
        available = {e["product"] for e in entries if e.get("model") == "present"}
        sample_keys = [k for k in ("dtf", "atb", "domains-atb") if k in available]
        if not sample_keys and "exinfra" in available:
            sample_keys = ["exinfra"]
        sample_links = ", ".join(
            f'<a href="../{k}/index.html">{_html.escape("АТБ" if k in ("atb", "domains-atb") else k.upper() if k == "dtf" else "ExInfra")}</a>'
            for k in sample_keys) or "пока нет"
        body = f"""<div class="placeholder"><b>Модель не найдена.</b> В репозитории <code>{entry['repo']}</code> нет <code>docs/arch/arch.yaml</code> —
портал показывает заглушку и продолжает работать (зрелость A0 — «тишина» не считается «всё хорошо»).</div>
<h3>С чего начать</h3>
<ol>
<li><b>Промпт агенту</b> — <a href="../prompt.html">объявление о новом порядке работы</a>: скопировать блок первой строкой в сессию агента-архитектора.</li>
<li><b>Задача</b> — <code>ExInfra/docs/arch/prompts/AR-01-create-model.md</code>: создать <code>docs/arch/</code> с нуля, первый инкремент <code>increment/01/</code> = as-is.</li>
<li><b>Шаблон</b> — <code>ExInfra/templates/exinfra-template/docs/arch/</code> (arch.yaml с <code>current: INC-01</code>, <code>increment/01/</code>, <code>adr/01/</code>).</li>
<li><b>Норма</b> — <code>ExInfra/docs/arch/CONVENTION.md</code> (раскладка, R1–R8). <b>Образец принятой модели</b> — {sample_links}.</li>
</ol>
<p class="hint">После PR и QG (validate ✓, lint ✓, drift ✓) модель появится на этой странице во вкладке Current. Вопросы по границам — @DO.</p>"""
        return _shell(entry, title, crumb, body, active_tab="", portal=portal)
    if entry["model"] == "unreachable":
        body = f"<div class=\"placeholder\"><b>Репозиторий недоступен.</b> {entry.get('note', '')}.</div>"
        return _shell(entry, title, crumb, body, active_tab="", portal=portal)

    incs = m.get("increments") or []
    cur_id = m.get("current")
    cur = next((x for x in incs if x.get("id") == cur_id), None)
    if m.get("layout") == "flat" or not incs:
        # старая/плоская раскладка: корневые SVG в svg/, целевая — INC-02 (legacy_root)
        for x in incs:
            if x.get("legacy_root"):
                d = x.get("directory")
                if x is cur:
                    svg_by_dir.setdefault(d, set()).update(svg_by_dir.get("", set()))
                # target-views старого формата SVG обычно нет
    # --- Current ---
    if cur:
        cur_html = _inc_pane(entry, cur, svg_by_dir, "current", True)
        # черновики после current: если есть незакрытые инкременты — заметный баннер (иначе читатель Current не узнает о них)
        drafts = [x for x in incs if x is not cur and x.get("status") in ("draft", "in-progress")]
        if drafts:
            parts = []
            ST_D = {"draft": "черновик", "in-progress": "в работе"}
            for x in drafts:
                n = len(x.get("views") or [])
                nsvg = len(svg_by_dir.get(x.get("directory") or "", set()))
                svg_note = f", {nsvg} схем" if nsvg else ""
                st = ST_D.get(x.get("status"), x.get("status"))
                parts.append(f"<b>{x.get('id')}</b> — {x.get('title', '')} "
                             f"<span class=\"muted\">· {n} представлений{svg_note} · {st}</span>")
            cur_html = ("<div class=\"draftnote\">Есть незакрытые инкременты (на вкладке <b>Increments</b>): "
                        + "<br>".join(parts)
                        + " <button class=\"tabjump\" onclick=\"showTab('increments')\">→ Increments</button></div>") + cur_html
    else:
        cur_html = "<p class=\"muted\"><code>current</code> не задан в arch.yaml — нет закрытого инкремента (QG не пройден).</p>" + (
            _diagrams(m.get("views"), svg_by_dir.get("", set()), "svg/") if m.get("views") else "")
    # --- Increments ---
    ST_LBL = {"closed": "закрыт", "in-progress": "в работе", "draft": "черновик"}
    rows = []
    for x in incs:
        cur_mark = '· <span class="badge present">current</span>' if x.get("id") == cur_id else ""
        st = ST_LBL.get(x.get("status"), x.get("status"))
        n_views = len(x.get("views") or [])
        rows.append(f"<tr><td><b>{x.get('id')}</b></td><td>{x.get('title', '')}</td><td>{cur_mark}</td>"
                    f"<td class=\"muted\">{n_views}</td><td class=\"maturity\">{st}</td></tr>")
    inc_rows = "".join(rows) or '<tr><td colspan="5" class="muted">Инкременты не описаны.</td></tr>'
    inc_panes = "".join(
        f"<h3>{x.get('id')} — {x.get('title', '')}</h3>" + _inc_pane(entry, x, svg_by_dir, "increments", x.get("id") == cur_id)
        for x in incs if x is not cur)
    inc_html = (f"<table><tr><th>Инкремент</th><th>Что</th><th></th><th>Views</th><th>Статус</th></tr>{inc_rows}</table>"
                + (f"<h3>Следующие (не закрыты)</h3>{inc_panes}" if inc_panes else ""))
    # --- ADR ---
    adr_html = _adr_pane(m, svg_by_dir)
    # --- Validation ---
    val = m.get("validation") or {}
    vstat = val.get("status", "unknown")
    vhtml = (f"<p><span class=\"{'vok' if vstat == 'ok' else 'vbad'}\">{'✓ модель валидна' if vstat == 'ok' else '✗ есть ошибки'}</span>"
             f" <span class=\"muted\">{val.get('last', '')}</span></p>" if val else
             "<p class=\"muted\">Результат валидации не опубликован. Запускается в CI (likec4 validate, arch-lint).</p>")
    vhtml += ('<p class="hint">Проверить локально:</p><ul>'
              '<li><code>pwsh tools/arch/arch.ps1 validate</code> — current инкремент</li>'
              '<li><code>pwsh tools/arch/arch.ps1 validate -Increment 02</code> — конкретный инкремент</li>'
              '<li><code>pwsh tools/arch/arch.ps1 impact -Element &lt;FQN&gt;</code> — что затронет изменение</li>'
              '</ul><p class="hint">Закрытие инкремента (R8): validate ✓ · lint ✓ · drift ✓ · impact приложен → <code>current: INC-NN</code> в MR.</p>')

    tabs = [("current", "Current", cur_html), ("increments", "Increments", inc_html), ("adr", "ADR", adr_html), ("validation", "Валидация", vhtml)]
    # репозиторий только-ADR (нет current и инкрементов) открывается сразу на ADR
    default_tab = "adr" if (not cur and not incs and (m.get("adrs") or [])) else "current"
    tabs_html = "".join(f"<button data-tab=\"{k}\" class=\"{'on' if k == default_tab else ''}\">{lbl}</button>" for k, lbl, _ in tabs)
    panes = "".join(f"<div class=\"tabpane {'on' if k == default_tab else ''}\" id=\"tab-{k}\">{html}</div>" for k, _, html in tabs)
    meta_line = (f"<p class=\"meta\">maturity <b>{m.get('maturity')}</b> · {entry.get('source', '')} · {entry['repo'] or '(self)'}"
                 + (f" · <code>{entry['sha']}</code>" if entry.get("sha") else "") + f" · owner {m.get('owner') or '—'}</p>")
    body = f"{meta_line}<div class=\"tabs\">{tabs_html}</div>{panes}"
    return _shell(entry, title, crumb, body, active_tab=default_tab, portal=portal)


def _sidebar_entry(e, active, base):
    t = (e["meta"] or {}).get("title") or (e.get("id") or e["product"])
    cls = " active" if e["product"] == active else ""
    m = e["meta"] or {}
    cur = m.get("current") or "—"
    n_inc = len(m.get("increments") or [])
    n_adr = len(m.get("adrs") or [])
    lbl = {"present": "модель есть", "missing": "модель не найдена", "unreachable": "недоступно"}.get(e["model"], "")
    out = [f'<a href="{base}{e["product"]}/index.html" class="prod{cls}">{_html.escape(t)}'
           f'<span class="st {e["model"]}" title="{lbl}"></span></a>']
    if e["model"] == "present":
        quick = [f'<a href="{base}{e["product"]}/index.html#current" class="sub">Current <span class="mut">{_html.escape(str(cur))}</span></a>']
        if n_inc:
            quick.append(f'<a href="{base}{e["product"]}/index.html#increments" class="sub">Increments <span class="mut">{n_inc}</span></a>')
        if n_adr:
            quick.append(f'<a href="{base}{e["product"]}/index.html#adr" class="sub">ADR <span class="mut">{n_adr}</span></a>')
        quick.append(f'<a href="{base}{e["product"]}/index.html#validation" class="sub">Валидация</a>')
        out.append('<div class="subs">' + "".join(quick) + '</div>')
    return "".join(out)


def _sidebar_group_entries(group, active, base, tkey):
    """Записи типа; >8 — компактный список с поиском, быстрые ссылки только у активной записи."""
    h = []
    if len(group) > 8:
        h.append(f'<input class="sidefilter" type="search" placeholder="Поиск ({len(group)})…" oninput="sideFilter(this)" data-scope="{_html.escape(tkey)}">')
        for e in group:
            t = (e["meta"] or {}).get("title") or (e.get("id") or e["product"])
            cls = " active" if e["product"] == active else ""
            lbl = {"present": "модель есть", "missing": "модель не найдена", "unreachable": "недоступно"}.get(e["model"], "")
            cis = (e["meta"] or {}).get("cis")
            h.append(f'<a href="{base}{e["product"]}/index.html" class="prod compact{cls}" data-name="{_html.escape((t + " " + str(cis or "")).lower(), quote=True)}" title="{_html.escape(t)}">'
                     f'{_html.escape(cis + " · " if cis and cis != "—" else "")}{_html.escape(t[:38])}{"…" if len(t) > 38 else ""}'
                     f'<span class="st {e["model"]}" title="{lbl}"></span></a>')
            if e["model"] == "present" and cls:
                h.append(_sidebar_entry(e, active, base).split('</a>', 1)[1])
    else:
        h.extend(_sidebar_entry(e, active, base) for e in group)
    return "".join(h)


def _sidebar_domain_entries(group, active, base, tkey):
    """Агрегирует current-представления всех корней domains/* в один каталог сервисных доменов."""
    h = [_sidebar_entry(e, active, base) for e in group]
    links = []
    for e in group:
        if e.get("model") != "present":
            continue
        for v in ((e.get("meta") or {}).get("views") or []):
            title = v.get("title") or ""
            if not title.startswith("BIAN · "):
                continue
            parts = [p.strip() for p in title.split("·")]
            english = parts[1] if len(parts) > 1 else v.get("id")
            russian = parts[2] if len(parts) > 2 else ""
            label = english + (" · " + russian if russian else "")
            links.append((english.casefold(), v.get("id"), label, title, e["product"]))
    links.sort(key=lambda x: (x[0], x[1]))
    if len(links) > 8:
        h.append(f'<input class="sidefilter" type="search" placeholder="Поиск ({len(links)})…" oninput="sideFilter(this)" data-scope="{_html.escape(tkey)}">')
    for _, vid, label, title, product in links:
        cls = " active" if active == f"domain:{vid}" else ""
        h.append(f'<a href="{base}domains/{_html.escape(vid)}/index.html" class="prod compact domain-view{cls}" '
                 f'data-domain-view="v-{_html.escape(vid)}" data-name="{_html.escape(title.lower(), quote=True)}" title="{_html.escape(title)}">'
                 f'{_html.escape(label)}<span class="st present" title="схема есть"></span></a>')
    return "".join(h), len(links), len(links)


def _sidebar_tools(base):
    return [
        '<div class="sec">Инструменты</div>',
        f'<a href="{base}index.json" target="_blank" class="nav">index.json · для агентов</a>',
        f'<a href="{base}prompt.html" class="nav">Промпт архитектору</a>',
        f'<a href="{base}prompts.html" class="nav">Промпты по ролям</a>',
        '<div class="foot">Только docs/arch/ · ничего лишнего</div>',
        '</div>',
    ]


def _sidebar_task_entries(base, active):
    h = []
    for task, title in (("sales", "Целевые продажи"), ("swift", "SWIFT-переводы")):
        cls = " active" if active == f"tasks-{task}" else ""
        h.append(f'<a href="{base}tasks/index.html#{task}" class="prod compact{cls}" data-task-view="{task}">{title}'
                 '<span class="st present" title="концептуальная схема есть"></span></a>')
    cls = " active" if active == "tasks-designer" else ""
    h.append(f'<a href="{base}tasks/index.html#designer" class="prod compact{cls}" data-open-designer>Мастер · выбор систем</a>')
    return "".join(h)


def _sidebar(entries, active, base="", portal=None):
    """Sidebar: ДОМЕН (ExInfra, АТБ) → ПОДРАЗДЕЛЫ-ТИПЫ (Ландшафт / Продукты / Домены / Системы) → записи.
    Как реестр контекстов в DMA: домен — «один открыт» (клик по другому закрывает предыдущий), типы —
    сворачиваемые подразделы (по умолчанию открыт тип текущей записи). Состояние — localStorage.

    Плоский режим (все записи landscape в одном домене) — без уровня типов, как раньше: домен → записи.
    """
    portal = portal or DEFAULT_PORTAL
    # домены в порядке DOMAINS + прочие; внутри — записи по типам
    doms_order = list(DOMAINS) + sorted({e.get("domain", "exinfra") for e in entries} - set(DOMAINS))
    by_dom = {}
    for e in entries:
        by_dom.setdefault(e.get("domain", "exinfra"), []).append(e)

    # активный домен и активный тип внутри него
    active_dom = next((d for d, es in by_dom.items() if any(e["product"] == active for e in es)), None)
    if active in ("__home", "__index", ""):
        active_dom = portal.get("domain", "exinfra")
    active_type = next((e.get("type") for d, es in by_dom.items() for e in es if e["product"] == active), None)

    h = ['<div class="side" id="side">',
         f'<div class="brand"><b>{_html.escape(portal.get("title") or "ArchOps")}</b><span>{_html.escape(portal.get("subtitle") or "портал архитектуры")}</span></div>',
         f'<a href="{base}overview.html" class="nav{" active" if active == "__index" else ""}">Обзор</a>',
         '<div class="sec">Модели</div>']

    if portal.get("id") == "corporate":
        # Corporate: типы — корни дерева, без родительского «АТБ — пилот ArchOps».
        by_type = {}
        for e in entries:
            by_type.setdefault(e.get("type") or "landscape", []).append(e)
        active_type = "tasks" if active.startswith("tasks") else "domains" if active.startswith("domain:") else next((e.get("type") or "landscape" for e in entries if e["product"] == active), None)
        unknown = sorted(set(by_type) - set(CORPORATE_TYPES))
        for t in CORPORATE_TYPES + tuple(unknown):
            group = sorted(by_type.get(t, []), key=lambda x: (x.get("id") or "", x["product"]))
            ton = (t == active_type) or (active_type is None and t == "landscape")
            np_ = sum(1 for e in group if e["model"] == "present")
            total = len(group)
            if t == "tasks":
                group_html, np_, total = _sidebar_task_entries(base, active), 2, 2
            elif t == "domains":
                group_html, np_, total = _sidebar_domain_entries(group, active, base, f"typ:corporate:{t}")
            else:
                group_html = _sidebar_group_entries(group, active, base, f"typ:corporate:{t}")
            tkey = f"typ:corporate:{t}"
            h.append(f'<div class="typ root{" on" if ton else ""}" data-typ="{_html.escape(tkey)}">')
            h.append(f'<button class="typh" onclick="togTyp(this)" aria-expanded="{"true" if ton else "false"}">'
                     f'<span class="car" aria-hidden="true">{"▾" if ton else "▸"}</span>'
                     f'<span class="typt">{_html.escape(CORPORATE_TYPE_LABEL.get(t, t))}</span>'
                     f'<span class="cnt">{np_}/{total}</span></button>')
            h.append('<div class="typbody">')
            h.append(group_html)
            h.append('</div></div>')
        h += _sidebar_tools(base)
        return "\n".join(h)

    for d in doms_order:
        es = by_dom.get(d)
        if not es:
            continue
        title, desc = domain_info(d)
        present = sum(1 for e in es if e["model"] == "present")
        on = (d == active_dom)
        # типы внутри домена; если один тип (landscape) — показываем записи сразу (без лишнего уровня)
        by_type = {}
        for e in es:
            by_type.setdefault(e.get("type") or "landscape", []).append(e)
        # ExInfra — плоский список продуктов, как раньше (решение владельца 26.12): без уровня типов.
        # Подразделы-типы — только у других доменов (АТБ и далее); плоский режим у них — если один тип landscape.
        flat = (d == "exinfra") or (len(by_type) == 1 and next(iter(by_type)) == "landscape")

        h.append(f'<div class="dom{" on" if on else ""}" data-dom="dom:{_html.escape(d)}">')
        h.append(f'<button class="domh" onclick="togDom(this)" data-open="{"true" if on else "false"}" aria-expanded="{"true" if on else "false"}">'
                 f'<span class="car" aria-hidden="true">{"▾" if on else "▸"}</span>'
                 f'<span class="domt">{_html.escape(title)}</span>'
                 f'<span class="cnt" title="модели: {present} из {len(es)}">{present}/{len(es)}</span></button>')
        h.append('<div class="dombody">')
        if desc:
            h.append(f'<div class="domdesc">{_html.escape(desc)}</div>')

        for t in TYPES + tuple(sorted(set(by_type) - set(TYPES))):
            g = by_type.get(t)
            if not g:
                continue
            g = sorted(g, key=lambda x: (x.get("id") or "", x["product"]))
            if flat:
                for e in g:
                    h.append(_sidebar_entry(e, active, base))
                continue
            # подраздел-тип: сворачиваемый, по умолчанию открыт тип текущей записи (или первый, если домен активен)
            ton = on and (t == active_type or (active_type is None and t == TYPES[0]))
            np_ = sum(1 for e in g if e["model"] == "present")
            tkey = f"typ:{d}:{t}"
            h.append(f'<div class="typ{" on" if ton else ""}" data-typ="{_html.escape(tkey)}">')
            h.append(f'<button class="typh" onclick="togTyp(this)" aria-expanded="{"true" if ton else "false"}">'
                     f'<span class="car" aria-hidden="true">{"▾" if ton else "▸"}</span>'
                     f'<span class="typt">{_html.escape(TYPE_LABEL.get(t, t))}</span>'
                     f'<span class="cnt">{np_}/{len(g)}</span></button>')
            h.append('<div class="typbody">')
            h.append(_sidebar_group_entries(g, active, base, tkey))
            h.append('</div></div>')
        h.append('</div></div>')
    h += _sidebar_tools(base)
    return "\n".join(h)


JS = """<script>
document.querySelectorAll('.tabs button').forEach(function(btn){
  btn.addEventListener('click',function(){
    var k=btn.dataset.tab;
    document.querySelectorAll('.tabs button').forEach(function(x){x.classList.remove('on')});
    document.querySelectorAll('.tabpane').forEach(function(x){x.classList.remove('on')});
    btn.classList.add('on');
    var pane=document.getElementById('tab-'+k); if(pane) pane.classList.add('on');
    history.replaceState(null,'','#'+k);
  });});
function markDomainLink(h){document.querySelectorAll('a[data-domain-view]').forEach(function(a){a.classList.toggle('active',a.dataset.domainView===h)});}
function openHash(){var h=location.hash.replace('#','');if(h)markDomainLink(h);if(h.indexOf('v-')===0){var v=document.getElementById(h);if(v){var c=document.querySelector('.tabs button[data-tab="current"]');if(c)c.click();v.open=true;history.replaceState(null,'','#'+h);v.scrollIntoView({block:'start'});}return;}if(h){var b=document.querySelector('.tabs button[data-tab="'+h+'"]');if(b)b.click();}}
openHash();window.addEventListener('hashchange',openHash);
function sideFilter(inp){var q=inp.value.trim().toLowerCase();var scope=inp.dataset.scope;document.querySelectorAll('.typ[data-typ="'+scope+'"] a.prod.compact').forEach(function(a){a.style.display=(!q||a.dataset.name.indexOf(q)>=0)?'':'none'});}
function togTyp(btn){var t=btn.closest('.typ');var was=t.classList.contains('on');t.classList.toggle('on',!was);btn.setAttribute('aria-expanded',String(!was));btn.querySelector('.car').textContent=was?'▸':'▾';}
function togDom(btn){var dom=btn.closest('.dom');var was=dom.classList.contains('on');document.querySelectorAll('.side .dom').forEach(function(d){d.classList.remove('on');var b=d.querySelector('.domh');if(b){b.setAttribute('aria-expanded','false');b.querySelector('.car').textContent='▸';}});if(!was){dom.classList.add('on');btn.setAttribute('aria-expanded','true');btn.querySelector('.car').textContent='▾';try{localStorage.setItem('arch-dom',dom.dataset.dom)}catch(e){}}else{try{localStorage.removeItem('arch-dom')}catch(e){}}}
(function(){try{var k=localStorage.getItem('arch-dom');if(k){var d=document.querySelector('.side .dom[data-dom="'+k+'"]');if(d&&!d.classList.contains('on')){d.classList.add('on');var b=d.querySelector('.domh');if(b){b.setAttribute('aria-expanded','true');b.querySelector('.car').textContent='▾';}}}}catch(e){}})();
function showTab(k){document.querySelectorAll('.tabs button[data-tab]').forEach(function(b){b.classList.toggle('on',b.dataset.tab===k)});document.querySelectorAll('.tabpane').forEach(function(p){p.classList.toggle('on',p.id==='tab-'+k)});var el=document.getElementById('tab-'+k);if(el){el.scrollIntoView({behavior:'smooth',block:'start'})}}
function tocFilter(inp){var q=inp.value.trim().toLowerCase();document.querySelectorAll('.toclist li[data-toc]').forEach(function(li){li.style.display=(!q||li.textContent.toLowerCase().indexOf(q)>=0)?'':'none'});document.querySelectorAll('.vblock').forEach(function(d){d.style.display=(!q||d.dataset.title.toLowerCase().indexOf(q)>=0)?'':'none'});}
function copyPrompt(btn){var t=document.getElementById('agent-prompt').innerText;navigator.clipboard.writeText(t).then(function(){btn.textContent='Скопировано ✓';setTimeout(function(){btn.textContent='Копировать'},1800);});}
</script>"""


ENTRIES_CACHE = []   # все записи портала — для sidebar на страницах продуктов


def _shell(entry, title, crumb, body, active_tab, portal=None):
    portal = portal or DEFAULT_PORTAL
    side = _sidebar(ENTRIES_CACHE, entry["product"], base=entry.get("side_base", "../"), portal=portal)
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} — {_html.escape(portal.get('title') or 'ArchOps')}</title>
<style>{CSS}</style>
<div class="layout"><aside class="side" id="side">{side}</aside><main class="main">{crumb}<h1>{title}</h1>{body}</main></div>
{JS}"""


def _portal_prompt(text, portal):
    """Общий регламент остаётся тем же; меняются только адреса физического портала."""
    base = (portal or DEFAULT_PORTAL)["base_url"]
    return (text.replace("https://v.lim-rel.ru/arch", base)
            .replace("индекс для агентов: /arch/index.json", f"индекс для агентов: {base}/index.json"))


def prompt_html(entries, portal=None):
    """Страница /arch/prompt.html: объявление «работа с архитектурой переведена на ArchOps» + регламент (копируемый блок)."""
    portal = portal or DEFAULT_PORTAL
    side = _sidebar(entries, "", base="", portal=portal)
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Промпт архитектору — ArchOps</title>
<style>{CSS}</style>
<div class="layout"><aside class="side">{side}</aside><main class="main">
<div class="crumb"><a href="overview.html">← обзор</a></div>
<h1>Промпт: работа с архитектурой переведена на ArchOps</h1>
<p class="lead">Объявление для агента-архитектора продукта: порядок работы изменился — архитектура поставляется как код через платформу.
Скопируйте блок целиком первой строкой в сессию агента (DSH / Claude / ChatGPT), затем дайте задачу. Продукт агент знает сам — назначать роль не нужно.</p>
<p class="hint">Порядок такой: промпт → задача (например, AR-05 для DTF: INC-02) → агент читает модель, делает инкремент, PR, QG.</p>
<div class="prompt"><button class="cp" onclick="copyPrompt(this)">Копировать</button><span id="agent-prompt">{_html.escape(_portal_prompt(ARCHITECT_PROMPT, portal))}</span></div>
<p class="hint">Источник: docs/arch/CONVENTION.md (R1–R8) + prompts/AR-00…AR-05 (ADR-0012/0013). Короткая версия — на главной.</p>
</main></div>
{JS}"""


# порядок и подписи промптов на странице /arch/prompts.html
PROMPT_CATALOG = [
    ("prompt.html", "Объявление: работа с архитектурой переведена на ArchOps", "Для любого агента — первой строкой в сессию", "Общее"),
    ("AR-06a-chat-onboarding.md", "@AR Chat — онбординг", "Забрать INC-01 (4 сервиса + 2 ADR), PR, INC-02 (потоки, DTF, SSE)", "Продукты"),
    ("AR-06b-xdiary-onboarding.md", "@AR XDiary — онбординг", "Забрать INC-01 (11 сервисов + 19 ADR), PR, INC-02 (потоки, PWA, шлюзы)", "Продукты"),
    ("AR-05-dtf-architecture-task.md", "@AR DTF — INC-02", "Внутренняя архитектура DTF: сервисы, Registry MCP, DMA", "Продукты"),
    ("AR-00-read-model.md", "AR-00 — прочитать модель", "Перед задачей: arch.yaml → current → increment; impact", "Базовые"),
    ("AR-01-create-model.md", "AR-01 — создать docs/arch с нуля", "Если INC-01 не подготовлена платформой", "Базовые"),
    ("AR-02-update-model.md", "AR-02 — обновить модель (новый инкремент)", "Изменение = копия текущего → INC-NN → QG", "Базовые"),
    ("AR-03-impact.md", "AR-03 — что затронет X", "impact перед удалением/переименованием", "Базовые"),
    ("AR-04-link-to-platform.md", "AR-04 — связать с платформой и соседями", "FQN exinfra.*, ADR, MR в ExInfra", "Базовые"),
    ("AR-06-onboarding-product.md", "AR-06 — схема онбординга", "Как устроено: платформа готовит INC-01, @AR забирает", "Онбординг"),
]


def prompts_html(entries, portal=None):
    """Страница /arch/prompts.html: каталог промптов по ролям; каждый блок копируется одной кнопкой."""
    portal = portal or DEFAULT_PORTAL
    side = _sidebar(entries, "", base="", portal=portal)
    pdir = ROOT / "front" / "prompts"
    cards, groups = [], {}
    for fname, title, desc, grp in PROMPT_CATALOG:
        f = pdir / fname
        if not f.exists():
            continue
        body = f.read_text(encoding="utf-8", errors="replace") if fname.endswith(".md") else None
        if body is None:
            html_body = (f'<p>Откройте <a href="prompt.html">страницу промпта</a> — блок с кнопкой «Копировать».</p>')
        else:
            # копируем только блок агента (между ``` … ```), если есть; иначе весь файл
            m = re.search(r"```\n(.*?)\n```", body, re.S)
            block = m.group(1) if m else body
            html_body = (f'<div class="prompt"><button class="cp" onclick="copyPrompt(this)">Копировать</button>'
                         f'<span id="p-{_html.escape(fname, quote=True)}">{_html.escape(block)}</span></div>')
            cards.append((grp, fname, title, desc, html_body))
            continue
        cards.append((grp, fname, title, desc, html_body))
    for grp, fname, title, desc, html_body in cards:
        groups.setdefault(grp, []).append(
            f'<div class="pcard"><h3>{_html.escape(title)}</h3><p class="muted">{_html.escape(desc)}</p>'
            f'<p class="hint"><a href="https://github.com/Ekstrem/Coraporate-ArchOps/blob/main/front/prompts/{_html.escape(fname)}" target="_blank">исходник</a></p>'
            f'{html_body}</div>')
    body = "".join(f'<h2>{g}</h2>{"".join(c)}' for g, c in groups.items())
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Промпты по ролям — ArchOps</title>
<style>{CSS}</style>
<style>.pcard{{background:#fff;border:1px solid var(--line);border-radius:8px;padding:14px 18px;margin:12px 0}}.pcard h3{{margin:0 0 4px}}</style>
<div class="layout"><aside class="side">{side}</aside><main class="main">
<div class="crumb"><a href="overview.html">← обзор</a></div>
<h1>Промпты по ролям</h1>
<p class="lead">Передайте агенту нужной роли ссылку на этот раздел или скопируйте блок целиком первой строкой в сессию. Продуктовые репозитории — зона их архитекторов: платформа готовит INC-01 и публикацию, не пишет в чужие репозитории.</p>
{body}
</main></div>
{JS}"""


def index_html(entries, portal=None):
    """Обзор: sidebar + по доменам + копируемый промпт для агента-архитектора."""
    portal = portal or DEFAULT_PORTAL
    side = _sidebar(entries, "", portal=portal)
    portal_title = _html.escape(portal.get("title") or "ArchOps")
    order = list(DOMAINS) + sorted({e.get("domain", "exinfra") for e in entries} - set(DOMAINS))
    sections = ""
    for d in order:
        group = [e for e in entries if e.get("domain", "exinfra") == d]
        if not group:
            continue
        title, desc = domain_info(d)
        grow = ""
        for e in group:
            label = {"present": "модель есть", "missing": "модель не найдена", "unreachable": "недоступно"}[e["model"]]
            etitle = (e["meta"] or {}).get("title") or e["product"]
            meta = e["meta"] or {}
            n_inc = len(meta.get("increments") or [])
            n_adr = len(meta.get("adrs") or [])
            cur_lbl = (meta.get("current") or "—") if e["model"] == "present" else "—"
            grow += (f"<tr><td><a href=\"{e['product']}/index.html\">{etitle}</a></td><td class=\"muted\">{e['repo'] or '(self)'}</td>"
                     f"<td class=\"muted\">{e.get('source', '')}</td><td><span class=\"badge {e['model']}\">{label}</span></td>"
                     f"<td class=\"muted\">{cur_lbl} · {n_inc} инкр. · {n_adr} ADR</td>"
                     f"<td class=\"maturity\">{(e['meta'] or {}).get('maturity') if e['meta'] else '—'}</td></tr>")
        sections += (f"<div class=\"domain\"><h2>{title}</h2><p class=\"desc\">{desc}</p>"
                     f"<table><tr><th>Продукт</th><th>Repo</th><th>Источник</th><th>Модель</th><th>Current · инкременты · ADR</th><th>Maturity</th></tr>{grow}</table></div>")
    hero = ""
    for e in entries:
        if e.get("self") and any(k.endswith("/landscape") or k == "landscape" for k in (e.get("svg") or [])):
            k = next(k for k in e["svg"] if k.endswith("/landscape") or k == "landscape")
            hero = (f'<details><summary>Ландшафт ExInfra</summary><img class="diagram" src="../{k}.svg" alt="Ландшафт парка"></details>')
            break
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{portal_title} — портал архитектуры</title>
<style>{CSS}</style>
<div class="layout"><aside class="side">{side}</aside><main class="main">
<h1>{portal_title} — портал архитектуры</h1>
<div class="prompt" id="prompt"><button class="cp" onclick="copyPrompt(this)">Копировать</button><span id="agent-prompt">{_html.escape(_portal_prompt(AGENT_PROMPT, portal))}</span></div>
{hero}
{sections}
</main></div>
{JS}"""


def redirect_html(portal=None):
    portal = portal or DEFAULT_PORTAL
    home = _html.escape(portal["home"])
    title = _html.escape(portal.get("title") or "ArchOps")
    return f"""<!doctype html><meta charset="utf-8"><title>{title}</title>
<meta http-equiv="refresh" content="0; url={home}/index.html">
<script>location.replace('{home}/index.html'+location.hash);</script>
    <p style="font:15px system-ui;padding:20px">Перенаправляю на <a href="{home}/index.html">{title}</a>… · <a href="overview.html">Обзор</a></p>"""


def _domain_view_matches(view, domain_id, english):
    """Один домен → много представлений. Дополнительные TOBE views помечаются domain: <id>."""
    if view.get("domain") in (domain_id, english) or view.get("domain_id") == domain_id:
        return True
    if view.get("id") == domain_id:
        return True
    return str(view.get("title") or "").startswith(f"BIAN · {english} ·")


def domain_pages(entries, portal):
    """Отдельная страница каждого сервисного домена, SVG остаются в исходном domains/* корне."""
    files = {}
    for source in entries:
        if source.get("type") != "domains" or source.get("model") != "present":
            continue
        m = source.get("meta") or {}
        views = {}
        for inc in m.get("increments") or []:
            for v in inc.get("views") or []:
                title = v.get("title") or ""
                if not title.startswith("BIAN · "):
                    continue
                parts = [p.strip() for p in title.split("·")]
                vid = v.get("id")
                if vid and len(parts) > 1:
                    views[vid] = parts[1]
        for domain_id, english in sorted(views.items()):
            incs = []
            for inc in m.get("increments") or []:
                selected = [v for v in inc.get("views") or [] if _domain_view_matches(v, domain_id, english)]
                if selected:
                    incs.append(dict(inc, views=selected))
            current = next((x for x in incs if x.get("id") == m.get("current")), None)
            if not current:
                continue
            title = next((v.get("title") for v in current["views"] if v.get("id") == domain_id), f"BIAN · {english}")
            meta = dict(m, title=title, increments=incs, views=current["views"])
            synthetic = dict(source, product=f"domain:{domain_id}", meta=meta,
                             assets_base=f"../../{source['product']}/", side_base="../../")
            files[f"domains/{domain_id}/index.html"] = page(synthetic, entries, portal)
    return files


TASKS = (
    {"id": "sales", "title": "Целевые продажи", "view": "sales",
     "description": "Каталог предложений, Ordering и взаимодействие систем в целевых продажах (ADR-002)."},
    {"id": "swift", "title": "SWIFT-переводы", "view": "swift",
     "description": "Концептуальная схема SWIFT-перевода: фронт, ДБО, МСП, документы и учётное ядро."},
)


def _task_view_source(entries, view):
    for e in entries:
        if e.get("type") != "domains" or e.get("model") != "present":
            continue
        m = e.get("meta") or {}
        inc = next((x for x in m.get("increments") or [] if x.get("id") == m.get("current")), None)
        if inc and view in [v.get("id") for v in inc.get("views") or []]:
            return e, inc
    raise ValueError(f"Задача без исходного представления: {view}")


def _tasks_shell(entries, portal, active, title, body):
    side = _sidebar(entries, active, base="../", portal=portal)
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{_html.escape(title)} — Corporate ArchOps</title>
<style>{CSS}</style><link rel="stylesheet" href="tasks.css">
<div class="layout"><aside class="side">{side}</aside><main class="main">{body}</main></div>
<script src="designer.js" defer></script>{JS}</html>"""


def _designer_form():
    return """<div id="designer-status" class="hint">Загрузка index.json…</div>
<div class="designer-form"><label>Задача <select id="designer-task"><option value="new">Новая задача</option><option value="sales">Целевые продажи</option><option value="swift">SWIFT-переводы</option></select></label>
<label>Название схемы <input id="designer-title" type="text" value="Новая концептуальная схема"></label>
<label class="wide">Заметки <textarea id="designer-notes" rows="2" placeholder="Цель, границы, допущения…"></textarea></label></div>
<div class="designer-grid"><section><h2>Системы реестра</h2><input id="designer-filter" type="search" placeholder="Поиск по названию, id или CIS…">
<div id="designer-systems" class="systems-list"></div><button id="designer-add" class="button" type="button">Добавить выбранные →</button></section>
<section><h2>Схема-черновик <span id="designer-count" class="muted">0</span></h2><p class="hint">Блоки можно перетаскивать. Координаты сохраняются в JSON; C4-экспорт использует autoLayout.</p><div id="designer-canvas" class="designer-canvas"><p class="muted">Пока пусто. Отметьте системы слева и добавьте их.</p></div></section></div>
<div class="designer-actions"><button id="designer-save" type="button">Сохранить локально</button><button id="designer-json" type="button">Экспорт JSON</button><button id="designer-c4" type="button">Экспорт LikeC4 view</button><button id="designer-clear" type="button">Очистить</button></div>
<p class="hint">Экспорт LikeC4 содержит только view и ссылки на существующие id систем, без копирования элементов модели.</p>"""


def tasks_pages(entries, portal):
    cards = []
    for task in TASKS:
        e, inc = _task_view_source(entries, task["view"])
        href = f"../{e['product']}/index.html#v-{task['view']}"
        svg = f"../{e['product']}/{inc['directory']}/svg/{task['view']}.svg"
        cards.append(f"""<section class="task-card" id="{task['id']}"><h2>{task['title']}</h2><p>{task['description']}</p>
<p class="muted">Источник: {e['product']} · {inc['id']}</p>
<a class="button" href="{href}">Открыть концептуальную схему</a> <a class="button secondary" href="?task={task['id']}#designer" data-open-designer data-task="{task['id']}">Открыть в мастере</a>
<a href="{href}"><img class="task-preview" src="{svg}" alt="{task['title']}" loading="lazy"></a></section>""")
    body = """<div class="crumb"><a href="../overview.html">← обзор</a></div><h1>Earch · Задачи</h1>
<p class="lead">Концептуальные схемы отдельных задач. Существующие представления не дублируются: каталог ссылается на текущий инкремент ATB.</p>
<p><a class="button" href="#designer" data-open-designer>Новая задача · мастер выбора систем</a></p>""" + "".join(cards) + """
<div class="designer-modal-backdrop" id="designer-modal" hidden><section class="designer-window" role="dialog" aria-modal="true" aria-labelledby="designer-heading">
<header class="designer-window-header"><h1 id="designer-heading">Мастер задачи · Design time</h1><a href="designer.html">Открыть отдельно ↗</a><button type="button" data-close-designer aria-label="Закрыть">×</button></header>
<div class="designer-window-body"><p class="lead">Выберите системы и соберите черновик. Локально: ничего не публикуется и не меняет модель.</p>""" + _designer_form() + "</div></section></div>"
    designer = """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Мастер задачи — Corporate ArchOps</title>
<style>""" + CSS + """</style><link rel="stylesheet" href="tasks.css"><div class="layout"><aside class="side">""" + _sidebar(entries, "tasks-designer", base="../", portal=portal) + """</aside><main class="main designer-main">
<div class="crumb"><a href="index.html">← Задачи</a></div><h1>Мастер задачи · Design time</h1>
<p class="lead">Выберите системы актуального реестра и соберите черновик концептуальной схемы. Локально: ничего не публикуется и не меняет модель.</p>
""" + _designer_form() + "</main></div><script src=\"designer.js\" defer></script>" + JS + "</html>"
    return {
        "tasks/index.html": _tasks_shell(entries, portal, "tasks", "Задачи", body),
        "tasks/designer.html": designer,
        "tasks/designer.js": (ROOT / "front" / "designer.js").read_text(encoding="utf-8"),
        "tasks/tasks.css": (ROOT / "front" / "tasks.css").read_text(encoding="utf-8"),
    }


def build(entries, portal=None):
    """→ (files, binary). files — текст {путь: текст}; binary — {путь: bytes} (SVG по manifest)."""
    global ENTRIES_CACHE
    portal = portal or DEFAULT_PORTAL
    ENTRIES_CACHE = list(entries)
    # /arch/ открывается сразу на ExInfra (решение владельца 26.12); обзор — отдельная страница
    files = {"index.html": redirect_html(portal), "overview.html": index_html(entries, portal),
             "prompt.html": prompt_html(entries, portal), "prompts.html": prompts_html(entries, portal)}
    if portal["id"] == "corporate":
        files.update(tasks_pages(entries, portal))
        files.update(domain_pages(entries, portal))
    binary = {}
    for e in entries:
        files[f"{e['product']}/index.html"] = page(e, entries, portal)
        # тексты ADR → <product>/adr/<id>.html (+ картинки ADR рядом: adr/img/<name>)
        m_ = e["meta"] or {}
        for aid, htm in (m_.get("_adr_html") or {}).items():
            a = next((x for x in (m_.get("adrs") or []) if x.get("id") == aid), {})
            files[f"{e['product']}/adr/{aid}.html"] = adr_page(e, a, htm, entries, portal)
        for name, data in (m_.get("_adr_img") or {}).items():
            binary[f"{e['product']}/adr/img/{name}"] = data
        # SVG: ключи '<dir>/<view>' (increment/01/index, adr/0013/option1) или '<view>' (старая раскладка → svg/)
        data = dict(e.get("_svg_data") or {})
        if e.get("self"):
            # self: байты читаем из _render корня модели (docs/arch, docs/arch/landscape, docs/arch/products/<id>…)
            root = (ROOT / e["root"]) if e.get("root") else (SELF / e["sub"] if e.get("sub") else SELF)
            data = self_svg(root)
        for key, b in data.items():
            if "/" in key:
                d, v = key.rsplit("/", 1)
                binary[f"{e['product']}/{d}/svg/{v}.svg"] = b     # <product>/increment/01/svg/index.svg
            else:
                binary[f"{e['product']}/svg/{key}.svg"] = b        # старая раскладка: <product>/svg/index.svg
    idx = {
        "schema": "arch.exinfra/portal/v1",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "portal": portal["base_url"].removeprefix("https://").removeprefix("http://"),
        "portal_id": portal["id"],
        "portal_title": portal.get("title") or "ArchOps",
        "products": [
            {
                "product": e["product"], "repo": e["repo"], "self": e.get("self", False),
                # тип модели и корень (26.12): landscape | products | domains | systems; root — от корня репозитория
                "type": e.get("type", "landscape"), "id": e.get("id"), "root": e.get("root"),
                "title": (e["meta"] or {}).get("title") or e.get("id") or e["product"],
                "cis": (e["meta"] or {}).get("cis"),
                "source": e.get("source"), "domain": e.get("domain", "exinfra"),
                "model": e["model"], "sha": e.get("sha"),
                "maturity": (e["meta"] or {}).get("maturity") if e["model"] == "present" else None,
                # инкрементная модель: что считается «как есть», какие инкременты и ADR есть
                "current": (e["meta"] or {}).get("current") if e["model"] == "present" else None,
                "increments": [
                    {"id": x.get("id"), "title": x.get("title"), "status": x.get("status"),
                     "directory": x.get("directory"), "views": [v.get("id") for v in (x.get("views") or [])]}
                    for x in ((e["meta"] or {}).get("increments") or [])
                ] if e["model"] == "present" else [],
                "adr": [
                    {"id": a.get("id"), "title": a.get("title"), "status": a.get("status"), "directory": a.get("directory")}
                    for a in ((e["meta"] or {}).get("adrs") or [])
                ] if e["model"] == "present" else [],
                # совместимость: views = views текущего инкремента
                "views": [v.get("id") for v in ((e["meta"] or {}).get("views") or [])] if e["model"] == "present" else [],
            }
            for e in entries
        ],
    }
    idx["domains"] = {}
    for e in entries:
        idx["domains"].setdefault(e.get("domain", "exinfra"), []).append(e["product"])
    files["index.json"] = json.dumps(idx, ensure_ascii=False, indent=2) + "\n"
    return files, binary


def write(files, out, binary=None):
    for rel, text in files.items():
        t = out / rel
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(text, encoding="utf-8")
    for rel, data in (binary or {}).items():
        t = out / rel
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_bytes(data)
    # чистка устаревших html/json (страницы удалённых продуктов)
    for f in list(out.glob("*/index.html")) + list(out.glob("index.html")) + list(out.glob("index.json")):
        if f.relative_to(out).as_posix() not in files:
            f.unlink()
    # чистка устаревших svg (view/инкремент/ADR удалён) — рекурсивно по <product>/**/svg/*.svg
    for f in out.glob("*/**/svg/*.svg"):
        if f.relative_to(out).as_posix() not in (binary or {}):
            f.unlink()
    # пустые каталоги svg/ и инкрементов после чистки
    for d in sorted((x for x in out.glob("*/**/svg") if x.is_dir()), key=lambda x: -len(x.parts)):
        if not any(d.iterdir()):
            d.rmdir()
            if d.parent.name in ("increment", "adr") or d.parent.parent.name in ("increment", "adr"):
                pass
    return len(files) + len(binary or {})


def norm(rel, text):
    """Каноническая форма для --check: отбрасывает волатильное (generated_at в index.json)."""
    if rel == "index.json":
        d = json.loads(text)
        d.pop("generated_at", None)
        return json.dumps(d, ensure_ascii=False, sort_keys=True)
    return text


GITLAB_URL_DEFAULT = "http://127.0.0.1:30088/git-lab"   # relative URL GitLab (AGENTS.md §2, 25.12): все внутренние вызовы с префиксом /git-lab; корень отдаёт 404/HTML
GITLAB_PROJECT_DEFAULT = "1"
PORTAL_REL = "docs/arch/_render/arch"     # путь портала в GitLab-репозитории ExInfra


def gitlab_bot_token():
    """Токен бота exinfra-bot из k8s Secret platform/gitlab-bot-token (как conveyor/promote)."""
    out = subprocess.check_output(["k3s", "kubectl", "get", "secret", "gitlab-bot-token", "-n", "platform",
                                   "-o", "jsonpath={.data.token}"], text=True)
    return base64.b64decode(out.strip()).decode()


def gitlab_file(path, ref, token):
    gitlab = os.environ.get("GITLAB_URL", GITLAB_URL_DEFAULT)
    project = os.environ.get("GITLAB_PROJECT", GITLAB_PROJECT_DEFAULT)
    url = f"{gitlab}/api/v4/projects/{project}/repository/files/{urllib.parse.quote(path, safe='')}/raw?ref={ref}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"PRIVATE-TOKEN": token}), timeout=30) as r:
            return r.read().decode()
    except urllib.error.HTTPError:
        return None


def gitlab_commit(token, message, actions):
    gitlab = os.environ.get("GITLAB_URL", GITLAB_URL_DEFAULT)
    project = os.environ.get("GITLAB_PROJECT", GITLAB_PROJECT_DEFAULT)
    body = json.dumps({"branch": "main", "commit_message": message, "actions": actions}).encode()
    req = urllib.request.Request(f"{gitlab}/api/v4/projects/{project}/repository/commits", data=body, method="POST",
                                 headers={"PRIVATE-TOKEN": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r).get("id", "")[:8]
    except urllib.error.HTTPError as e:
        print("GitLab commit error:", e.code, e.read()[:400].decode(errors="replace"))
        raise SystemExit(1)


def gitlab_file_bytes(path, ref, token):
    """Бинарное содержимое файла из GitLab или None (сравнение SVG перед коммитом)."""
    gitlab = os.environ.get("GITLAB_URL", GITLAB_URL_DEFAULT)
    project = os.environ.get("GITLAB_PROJECT", GITLAB_PROJECT_DEFAULT)
    url = f"{gitlab}/api/v4/projects/{project}/repository/files/{urllib.parse.quote(path, safe='')}/raw?ref={ref}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"PRIVATE-TOKEN": token}), timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError:
        return None


def stale_portal_paths(remote_paths, portal_rel, expected):
    """Устаревшие файлы строго внутри output этого портала. Внешние пути никогда не удаляются."""
    prefix = portal_rel.rstrip("/") + "/"
    return sorted(p for p in remote_paths if p.startswith(prefix) and p not in expected)


def apply_commit(files, binary, token, portal_rel=PORTAL_REL):
    """create/update docs/arch/_render/arch/* (текст + SVG) в локальный GitLab (как conveyor.commit)."""
    actions = []
    expected = {f"{portal_rel.rstrip('/')}/{rel}" for rel in set(files) | set(binary or {})}
    for rel, text in files.items():
        p = f"{portal_rel}/{rel}"
        cur = gitlab_file(p, "main", token)
        if cur is None:
            actions.append({"action": "create", "file_path": p, "content": text})
        elif norm(rel, cur) != norm(rel, text):
            actions.append({"action": "update", "file_path": p, "content": text})
    for rel, data in (binary or {}).items():
        p = f"{portal_rel}/{rel}"
        cur = gitlab_file_bytes(p, "main", token)
        b64 = base64.b64encode(data).decode()
        if cur is None:
            actions.append({"action": "create", "file_path": p, "encoding": "base64", "content": b64})
        elif cur != data:
            actions.append({"action": "update", "file_path": p, "encoding": "base64", "content": b64})
    project = os.environ.get("GITLAB_PROJECT", GITLAB_PROJECT_DEFAULT)
    remote_paths, err = gitlab_tree_paths(project, token, os.environ.get("GITLAB_URL", GITLAB_URL_DEFAULT))
    if err:
        raise SystemExit(f"arch-portal: удаление устаревших запрещено без достоверного листинга: {err}")
    for p in stale_portal_paths(remote_paths, portal_rel, expected):
        actions.append({"action": "delete", "file_path": p})
    if not actions:
        return None
    return gitlab_commit(token, f"arch-portal: портал архитектуры ({len(actions)} файлов)", actions)


def selftest():
    """Фикстуры tools/selftest/arch-portal: self (ExInfra) + github present/missing + gitlab present (домен atb)."""
    fx = ROOT / "tools" / "selftest" / "arch-portal"
    present_dir = fx / "with-model" / "docs" / "arch"
    atb_dir = fx / "atb" / "docs" / "arch"
    fx_typed = fx / "typed"
    entries = [
        self_entry(),
        {"product": "withmodel", "repo": "fixture/with-model", "source": "github", "domain": "exinfra", "model": "present", "sha": "1234567",
         "meta": arch_meta(present_dir / "arch.yaml"), "svg": [], "self": False},
        {"product": "nomodel", "repo": "fixture/no-model", "source": "github", "domain": "exinfra", "model": "missing", "sha": None, "meta": None, "self": False},
        {"product": "atb", "repo": "atb/atb-architecture", "source": "gitlab", "domain": "atb", "model": "present", "sha": "abc1234",
         "meta": arch_meta(atb_dir / "arch.yaml"), "svg": [], "self": False},
    ]
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        # SVG по manifest: ключи '<dir>/<view>' (increment/01/index, adr/001/option1)
        entries[3]["_svg_data"] = {
            "increment/01/index": b"<svg xmlns='http://www.w3.org/2000/svg'/>",
            "increment/01/antifraud": b"<svg xmlns='http://www.w3.org/2000/svg'/>",
            "adr/001/option1": b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        }
        entries[3]["svg"] = sorted(entries[3]["_svg_data"])
        # текст ADR → HTML, как в collect() (фикстура читает текст с диска — флаг _adr_local)
        entries[3]["_adr_local"] = True
        _t = fetch_adr_texts(entries[3], {}, None)
        entries[3]["meta"]["_adr_html"] = {k: _md_images(md_to_html(v), "img/") for k, v in _t.items()}
        files, binary = build(entries)
        write(files, pathlib.Path(tmp), binary)
        html = {k: (pathlib.Path(tmp) / k).read_text(encoding="utf-8") for k in files}
        j = json.loads(html["index.json"])
        atb = next(x for x in j["products"] if x["product"] == "atb")
        atb_html = html["atb/index.html"]
        # типизированная раскладка: self_roots на фикстуре typed/ + на реальном docs/arch (теперь типизированный)
        troots = self_roots(fx_typed)
        real_roots = self_roots(SELF)
        typed_entries = [self_entry_from_root(t, i_, r) for t, i_, r in troots]
        tfiles, _ = build(typed_entries)
        thtml = {k: v for k, v in tfiles.items() if k.endswith(".html")}
        tj = json.loads(tfiles["index.json"])
        ex_cfg = load_portal_config(ROOT / "archops" / "exinfra.yaml")
        corporate_cfg = load_portal_config(ROOT / "archops" / "corporate.yaml")
        ex_files, _ = build([e for e in entries if e.get("domain") == "exinfra"], ex_cfg)
        corporate_files, _ = build([e for e in entries if e.get("domain") == "atb"], corporate_cfg)
        ex_index = json.loads(ex_files["index.json"])
        corporate_index = json.loads(corporate_files["index.json"])
        checks = {
            "РАЗДЕЛЕНИЕ: ExInfra — отдельный физический артефакт без ATB": set(ex_index["domains"]) == {"exinfra"} and "atb/index.html" not in ex_files and 'href="atb/index.html"' not in ex_files["overview.html"],
            "РАЗДЕЛЕНИЕ: заглушки ExInfra не ссылаются на удалённый ATB": 'href="../atb/index.html"' not in ex_files["nomodel/index.html"] and 'href="../dtf/index.html"' not in ex_files["nomodel/index.html"] and 'href="../exinfra/index.html"' in ex_files["nomodel/index.html"],
            "РАЗДЕЛЕНИЕ: Corporate ArchOps — только ATB, без моделей ExInfra": set(corporate_index["domains"]) == {"atb"} and "atb/index.html" in corporate_files and "exinfra/index.html" not in corporate_files,
            "РАЗДЕЛЕНИЕ: Corporate — собственные имя, вход, URL и output": corporate_index["portal_title"] == "Corporate ArchOps" and corporate_index["portal"] == "v.lim-rel.ru/corporate/arch" and corporate_cfg["output"] == "docs/arch/_render/corporate-arch" and 'url=atb/index.html' in corporate_files["index.html"],
            "РАЗДЕЛЕНИЕ: конфиги не делят источники": [p["product"] for p in ex_cfg["sources"]] == ["xdiary", "chat"] and [p["product"] for p in corporate_cfg["sources"]] == ["atb", "atb-adr"],
            "РАЗДЕЛЕНИЕ: внутренняя структура страницы ATB сохранена": all(x in corporate_files["atb/index.html"] for x in ('data-tab="current"', 'data-tab="increments"', 'data-tab="adr"', 'data-tab="validation"', 'src="increment/01/svg/index.svg"', 'src="adr/001/svg/option1.svg"')),
            "РАЗДЕЛЕНИЕ: промпт Corporate ссылается на его index.json": "https://v.lim-rel.ru/corporate/arch/index.json" in corporate_files["prompt.html"],
            "ТИПЫ: self_roots находит landscape/products/domains/systems": [(t, i) for t, i, _ in troots] == [("landscape", None), ("products", "withmodel"), ("domains", "atb"), ("systems", "sfd")],
            "ТИПЫ: реальный docs/arch — landscape + products/dtf": [(t, i) for t, i, _ in real_roots] == [("landscape", None), ("products", "dtf")],
            "ТИПЫ: index.json отдаёт type/id/root": all(k in tj["products"][0] for k in ("type", "id", "root")) and any(p["type"] == "domains" and p["id"] == "atb" for p in tj["products"]),
            "ТИПЫ: страницы по ключам (landscape→exinfra, domains-atb, systems-sfd)": all(k in tfiles for k in ("exinfra/index.html", "withmodel/index.html", "domains-atb/index.html", "systems-sfd/index.html")),
            "ТИПЫ: домены видимы верхним уровнем (ExInfra, АТБ)": "ExInfra — мои проекты" in thtml["exinfra/index.html"] and "АТБ — пилот ArchOps" in thtml["exinfra/index.html"],
            "ТИПЫ: у ExInfra — плоский список без уровня типов": 'data-typ="typ:exinfra:' not in thtml["exinfra/index.html"],
            "ТИПЫ: подразделы-типы — только у не-exinfra доменов (АТБ)": 'data-typ="typ:atb:domains"' in thtml["exinfra/index.html"] and 'data-typ="typ:sfd:systems"' in thtml["exinfra/index.html"],
            "ТИПЫ: на странице domains-atb открыт домен АТБ и тип Домены": thtml["domains-atb/index.html"].count('class="dom on"') == 1 and 'data-dom="dom:atb"' in thtml["domains-atb/index.html"].split('class="dom on"')[1][:80] and thtml["domains-atb/index.html"].count('class="typ on"') == 1 and 'data-typ="typ:atb:domains"' in thtml["domains-atb/index.html"].split('class="typ on"')[1][:80],
            "index.json есть и парсится": j["schema"] == "arch.exinfra/portal/v1",
            "вкладки Current/Increments/ADR/Validation": all(f'data-tab="{k}"' in atb_html for k in ("current", "increments", "adr", "validation")),
            "старых вкладок target нет": 'data-tab="target"' not in atb_html,
            "exinfra page — вкладки": 'data-tab="current"' in html["exinfra/index.html"] and 'data-tab="increments"' in html["exinfra/index.html"],
            "exinfra page — sidebar со всеми продуктами": 'class="prod active"' in html["exinfra/index.html"] and "atb" in html["exinfra/index.html"],
            "sidebar — аккордеон доменов (кнопка, car, счётчик)": all(x in html["exinfra/index.html"] for x in ('class="domh"', 'class="car"', 'class="cnt"', 'togDom(this)')),
            "sidebar — группа текущего продукта открыта, остальные свёрнуты": html["exinfra/index.html"].count('class="dom on"') == 1 and 'data-dom="dom:exinfra"' in html["exinfra/index.html"].split('class="dom on"')[1][:80],
            "sidebar — быстрые ссылки на вкладки (Current/Increments/ADR)": all(x in html["exinfra/index.html"] for x in ('#current" class="sub"', '#increments" class="sub"', '#adr" class="sub"')),
            "withmodel page — views": "index" in html["withmodel/index.html"],
            "nomodel page — заглушка": "Модель не найдена" in html["nomodel/index.html"],
            "atb: current = INC-01 показан": "INC-01" in atb_html and "current" in atb_html,
            "atb: инкремент INC-02 (draft) показан": "INC-02" in atb_html,
            "atb: ADR-001 показан": "ADR-001" in atb_html,
            "atb: ссылка «текст ADR» во вкладке": 'href="adr/ADR-001.html"' in atb_html,
            "ADR: страница текста создана (atb/adr/ADR-001.html)": "atb/adr/ADR-001.html" in html,
            "ADR: markdown отрендерен (h2, таблица, список, цитата, код)": all(x in html.get("atb/adr/ADR-001.html", "") for x in ("<h2", "<table>", "<ul>", "<blockquote>", "<pre>")),
            "ADR: frontmatter убран, HTML экранирован (&lt;угловыми&gt;)": not html.get("atb/adr/ADR-001.html", "").startswith("---") and "&lt;угловыми&gt;" in html.get("atb/adr/ADR-001.html", ""),
            "atb: вариант ADR (SVG)": 'src="adr/001/svg/option1.svg"' in atb_html,
            "index.html → редирект на ExInfra": 'url=exinfra/index.html' in html["index.html"] and "overview.html" in html["index.html"],
            "overview перечисляет продукты": all(x in html["overview.html"] for x in ("exinfra", "withmodel", "nomodel", "atb")),
            "overview группирует по доменам": "АТБ — пилот ArchOps" in html["overview.html"] and "ExInfra — мои проекты" in html["overview.html"],
            "index.json содержит domains": set(j["domains"]) == {"exinfra", "atb"},
            "index.json: current": atb["current"] == "INC-01",
            "index.json: increments": [x["id"] for x in atb["increments"]] == ["INC-01", "INC-02"],
            "index.json: adr": [x["id"] for x in atb["adr"]] == ["ADR-001"],
            "overview: промпт для агента": 'id="agent-prompt"' in html["overview.html"] and "index.json" in html["overview.html"],
            "index: без ADR-0013 в заголовке": "ADR-0013" not in html["index.html"].split("</h1>")[0],
            "prompt.html: объявление о новом порядке": "ЧТО ИЗМЕНИЛОСЬ" in html["prompt.html"] and "переводится на ArchOps" in html["prompt.html"],
            "prompt.html: без назначения роли (нет <PRODUCT>)": "&lt;PRODUCT&gt;" not in html["prompt.html"] and "Ты — агент-архитектор" not in html["prompt.html"],
            "prompt.html: через платформу + инкременты + QG": all(x in html["prompt.html"] for x in ("через платформу", "НОВЫЙ ИНКРЕМЕНТ", "Quality Gate", "current не меняется")),
            "prompt.html: зоны (своя / платформа / чужие)": "не твои: только чтение" in html["prompt.html"] and "MR в ExInfra с пометкой arch:" in html["prompt.html"],
            "prompt.html: ограничения R1–R8": all(f"R{i}" in html["prompt.html"] for i in range(1, 9)),
            "sidebar: ссылка на prompt.html": 'href="prompt.html"' in html["overview.html"] and 'href="../prompt.html"' in html["exinfra/index.html"],
            "sidebar: Обзор → overview.html (не на редирект)": 'href="../overview.html"' in html["exinfra/index.html"],
            "SVG инкремента → <product>/increment/01/svg/": (pathlib.Path(tmp) / "atb/increment/01/svg/index.svg").exists(),
            "SVG ADR → <product>/adr/001/svg/": (pathlib.Path(tmp) / "atb/adr/001/svg/option1.svg").exists(),
            "atb page: ссылка на SVG инкремента": 'src="increment/01/svg/index.svg"' in atb_html,
            "плоский arch.yaml (старый формат) → INC-01/INC-02": (lambda m: m["current"] == "INC-01" and len(m["increments"]) == 2 and m["layout"] == "flat")(
                _meta_from({"views": [{"id": "a", "stage": "current"}, {"id": "b", "stage": "target"}]}, "x")),
        }
    ok = True
    for name, passed in checks.items():
        print(("✓" if passed else "✗"), name)
        ok = ok and passed
    print("arch-portal --selftest:", "OK" if ok else "FAIL")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="сравнить с _render/arch на диске; rc=1 при расхождении")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--self-only", action="store_true", help="только ExInfra (self), без GitHub")
    ap.add_argument("--products", nargs="*", help="подмножество продуктов")
    ap.add_argument("--config", help="archops/<portal>.yaml: независимые источники, имя, URL и output")
    ap.add_argument("--out", help="каталог статики; приоритет над portal.output и ARCH_OUT")
    ap.add_argument("--apply", action="store_true", help="собрать и закоммитить _render/arch в локальный GitLab (токен бота)")
    ap.add_argument("--no-commit", action="store_true", help="с --apply: только записать локально, без коммита")
    a = ap.parse_args()

    if a.selftest:
        sys.exit(selftest())

    global OUT
    portal = DEFAULT_PORTAL
    if a.config:
        config_path = pathlib.Path(a.config)
        if not config_path.is_absolute():
            config_path = ROOT / config_path
        portal = load_portal_config(config_path)
        if not a.out and not os.environ.get("ARCH_OUT"):
            OUT = ROOT / portal["output"]
    if a.out:
        OUT = pathlib.Path(a.out)
        if not OUT.is_absolute():
            OUT = ROOT / OUT

    # Токен GitLab-бота нужен и для чтения gitlab-продуктов (АТБ), и для коммита: получаем один раз.
    if not os.environ.get("GITLAB_TOKEN") and not a.self_only:
        try:
            os.environ["GITLAB_TOKEN"] = gitlab_bot_token()
        except (subprocess.CalledProcessError, FileNotFoundError):
            pass   # без токена gitlab-продукты будут 'unreachable' — честный статус, не подмена
    entries = collect(a, portal)
    files, binary = build(entries, portal)
    unreachable = [e["product"] for e in entries if e["model"] == "unreachable"]
    for e in entries:
        print(f"  {e['product']}: {e['model']}" + (f" @{e['sha']}" if e.get("sha") else ""))

    if a.check:
        drift = []
        for rel, text in files.items():
            cur = (OUT / rel).read_text(encoding="utf-8") if (OUT / rel).exists() else None
            if cur is None or norm(rel, cur) != norm(rel, text):
                drift.append(rel)
        for rel in list(OUT.glob("*/index.html")) + list(OUT.glob("index.html")) + list(OUT.glob("index.json")):
            if rel.relative_to(OUT).as_posix() not in files:
                drift.append(f"{rel.relative_to(OUT).as_posix()} (устаревший)")
        if drift:
            print("arch-portal --check: расхождение —", ", ".join(drift))
            sys.exit(1)
        print(f"arch-portal --check: {len(files)} файлов актуальны ✓")
        sys.exit(0)

    n = write(files, OUT, binary)
    print(f"arch-portal: {n} файлов → {OUT.relative_to(ROOT)}")
    if unreachable:
        print("ERROR: недоступны (не подтверждено):", ", ".join(unreachable))
        sys.exit(1)
    if a.apply and not a.no_commit:
        try:
            token = os.environ.get("GITLAB_TOKEN") or gitlab_bot_token()
        except (subprocess.CalledProcessError, FileNotFoundError) as e:
            print("ERROR: нет токена GitLab-бота (k3s kubectl gitlab-bot-token):", e)
            sys.exit(1)
        cid = apply_commit(files, binary, token, portal.get("output", PORTAL_REL))
        if cid:
            print(f"arch-portal: commit {cid} → GitLab project {os.environ.get('GITLAB_PROJECT', GITLAB_PROJECT_DEFAULT)} · {portal['id']}")
        else:
            print("arch-portal: актуально — коммит не нужен")
    return 0


if __name__ == "__main__":
    sys.exit(main())
