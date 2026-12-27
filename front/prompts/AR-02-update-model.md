# AR-02 — Обновить модель после изменения

**Кому:** @AR, @BE/@FE (в своём репозитории) · **Когда:** изменилась внешняя граница, состав сервисов, среда/узел, способ доступа, контракт с другим продуктом. Внутренние классы/слои модель не затрагивают.

Скопируй агенту:

```
Изменение: <ЧТО ИЗМЕНИЛОСЬ — ссылка на PR/ADR/инцидент>. Оформи его как НОВЫЙ инкремент архитектуры <REPO>/docs/arch/ (ADR-0012, CONVENTION §1).

0. Архитектура = инкременты: текущая модель (current в arch.yaml) — закрытый инкремент, её НЕ редактируют.
   Изменение = increment/{следующий NN}/, созданный КОПИЕЙ текущего (это отдельный LikeC4-проект).
1. Прочитай README.md, arch.yaml, модель current. Определи затронутые элементы:
   pwsh tools/arch/arch.ps1 impact -Element <FQN>
2. cp -r docs/arch/increment/<текущий NN> docs/arch/increment/<следующий NN> (целиком, включая specification.c4 и platform.c4).
   Внеси минимальное изменение в КОПИЮ (increment/<NN>/model.c4: элементы/связи/metadata), сохранив R1–R8 из CONVENTION.md:
   - новый сервис → container + metadata.card + связь -> exinfra.apim / -> exinfra.pgPlatform;
   - новая среда → metadata.env + instanceOf в deployment;
   - новая интеграция → связь с description и metadata.adr (если решение есть в adr/{NN}/);
   - удаление → сначала impact, вывод вставь в описание MR.
3. Обнови представления (increment/<NN>/views.c4) только если изменился состав диаграммы; раскладку — в VS Code.
4. В arch.yaml добавь в increments[]: { id: INC-NN, title, status: draft, directory: increment/NN, views: [...] }.
   current НЕ меняй — он сдвигается только после QG (R8).
5. pwsh tools/arch/arch.ps1 validate -Increment NN ; lint -Increment NN ; export -All (svg по manifest).
6. PR: arch.yaml + increment/NN/ + _render/. В описании — что изменилось, вывод impact, validate, lint.
7. Когда изменение реализовано и QG зелёный (validate ✓, lint ✓, drift ✓, impact приложен) — отдельным MR:
   status: closed, qg: {...}, current: INC-NN. Это и есть закрытие инкремента.

Не делай: не редактируй закрытый инкремент, не меняй current до QG, не меняй модель ExInfra (зона @DO),
не добавляй секреты, не переименовывай FQN без impact, не валидируй два инкремента вместе (Duplicate element name).
```

**Критерий приёмки:** CI `arch-lint` без замечаний (до 26.12.2026 — warn, затем блокирующий), MR содержит вывод impact при удалении/переименовании.
