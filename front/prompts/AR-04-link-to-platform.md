# AR-04 — Связать продукт с платформой и соседями

**Кому:** @AR продукта · **Когда:** онбординг на конвейер (ADR-0009), появление интеграции с другим продуктом/внешней системой.

Скопируй агенту:

```
Продукт <PRODUCT> подключается к платформе / появляется связь с <OTHER>. Оформи связь в моделях (ADR-0012 R3–R4) —
как НОВЫЙ инкремент (CONVENTION §1), не правкой закрытого.

1. Создай increment/<NN>/ копией текущего (cp -r, целиком) и правь копию: increment/<NN>/model.c4
   - сервисы продукта ссылаются на платформенные элементы по FQN: svc -> exinfra.apim '<путь API>',
     svc -> exinfra.pgPlatform '<service>-db', svc -> exinfra.argocdHome 'overlay <env>' (только существующие FQN —
     проверь список: pwsh tools/arch/arch.ps1 export -Format json → _render/increment/01/model.json → elements).
   - связь продукт↔продукт: a -> b '<что передаёт>' { description '<зачем>' metadata { adr: 'ADR-NNN' } }
     — R4: без description/adr связь не принимается. Если решения ещё нет — сначала ADR (adr/{NN}/: текст + варианты).
   - внешняя система: externalSystem <id> '<Название>' { description, metadata { source: '<путь к декларации>' } }.
   - platform.c4 в increment/<NN>/ — копия; если платформенный элемент отсутствует в ExInfra — см. п.2.
2. Если платформенного элемента нет в ExInfra/docs/arch/increment/01/model.c4 — MR в ExInfra (ветка arch/<product>-<what>),
   в описании: что за элемент, путь-источник (k8s/_platform/...), среды/узлы. Ревью — @DO. Это изменение модели
   платформы — тоже через новый инкремент ExInfra (закрывает @DO).
3. Ландшафт ведёт платформа: ты только предлагаешь связь, не рисуешь ландшафт.
4. arch.yaml: increments[] += INC-NN (status: draft); validate -Increment NN, lint -Increment NN, export -All.
   maturity: A2 поднимай по факту (когда связи оформлены) — в том же MR.
5. PR: arch.yaml + increment/NN/, описание — какие FQN использованы, какой MR в ExInfra.
6. После реализации и QG — отдельный MR: status: closed, current: INC-NN (R8).
```

**Критерий приёмки:** нет ссылок на несуществующие FQN (`validate -Increment NN` ✓); у каждой межпродуктовой связи есть `description` и `metadata.adr`; `current` не тронут до QG; ландшафт на портале показывает связь после мерджа ExInfra.
