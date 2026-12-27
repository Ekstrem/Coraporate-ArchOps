# AR-01 — Создать `docs/arch/` продукта с нуля (A0 → A1/A2)

**Кому:** @AR продукта (оформляет @LM) · **Вход:** репозиторий без модели; `exinfra.yaml`/карточки, OpenAPI, runbook деплоя.
**Шаблон:** `ExInfra/templates/exinfra-template/docs/arch/` (скопировать в `<REPO>/docs/arch/`).

Скопируй агенту:

```
Задача: описать архитектуру <PRODUCT> как код (LikeC4, инкременты) в <REPO>/docs/arch/ — норма ExInfra/docs/arch/CONVENTION.md, ADR-0012.
Первый инкремент INC-01 — это AS-IS («как есть»): то, что реально работает сейчас.

Вход (читай, не придумывай): карточки k8s/<product>/services/*.yaml (или exinfra.yaml в репо), openapi.json,
runbook деплоя/сред, существующие схемы (04-architecture/c4/*.svg, c4-containers.md), grafana/registry/<product>/.
Не найдено — пиши «не найдено» и переходи дальше, не достраивай по памяти.

Шаги:
1. Скопируй шаблон ExInfra/templates/exinfra-template/docs/arch/ → docs/arch/.
   Если docs/arch/ занят — используй docs/arch/c4/ (внутри та же раскладка).
2. arch.yaml: product, owner, maturity: A1, current: INC-01, increments: [INC-01 { title: "As-is", status: closed,
   directory: increment/01, views: [...] }], sources, adrs: [].
3. increment/01/model.c4 (самостоятельный LikeC4-проект; specification.c4 и platform.c4 уже внутри):
   - продукт = product <id> '<Название>' { description, metadata { source: 'k8s/<product>/services/', card: '...', env: 'prod,stage,test', host: '<узлы>' } }
   - каждый сервис = container <id> '<Название>' { description, metadata { card: 'k8s/<product>/services/<svc>.yaml' } }
     ⇒ R1: у каждого элемента source или card.
   - сервисы платформы не описывать — ссылаться: svc -> exinfra.apim '/api/v1/*', svc -> exinfra.pgPlatform '<service>-db'
   - внешние системы (GitHub, Garmin, платежи…) = externalSystem; связи с description.
   - развертывание: блок deployment { node <env> '<Среда>' { instanceOf <svc> } } по средам из карточек (R2).
4. increment/01/views.c4 — минимум три представления (R5):
   - view index { include * autoLayout LeftRight }                 — L1 контекст
   - view containers of <product> { include * autoLayout TopBottom } — L2 контейнеры
   - deployment view deployment { include * autoLayout TopBottom }  — L3 развёртывание
5. Проверь: pwsh tools/arch/arch.ps1 validate (по current) ; pwsh tools/arch/arch.ps1 lint → OK.
6. Открой increment/01/ в VS Code (расширение LikeC4), поправь раскладку мышью, сохрани. Экспорт: pwsh tools/arch/arch.ps1 export -All.
7. README.md: кто владелец, что когда обновлять, ссылка на CONVENTION. Старые svg не удаляй — пометь «устарело → docs/arch/».

Правила: без секретов/IP провайдеров (R7); имена узлов и сред — только из карточек/инвентаря; ничего не писать в
ExInfra/docs/arch/ (это зона @DO) — если нужна связь с платформой, оформи MR в ExInfra с пометкой arch: (→ AR-04).
Следующие изменения — новые инкременты (AR-02), не правки INC-01.

Результат: PR с docs/arch/ (README.md, arch.yaml, increment/01/*, _render/manifest.json), в описании — вывод validate и lint.
```

**Критерий приёмки:** `validate` ✓ (increment/01), `lint` OK, ≥ 3 представления, у каждого элемента `source`/`card`, `arch.yaml` с `current: INC-01`.
