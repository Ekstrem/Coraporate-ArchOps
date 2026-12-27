# Corporate ArchOps — front

Самостоятельный статический фронт Corporate ArchOps. Первая предметная область — ATB.
Внутренняя раскладка моделей, инкременты, ADR и страницы сохранены без изменений.

## Источники

`archops.yaml` читает только `docs/arch/**` из `atb/atb-architecture` и `atb/atb-adr` через GitLab API.
Код продуктов и содержимое моделей в этот репозиторий не копируются.

## Каталог сервисных доменов

Раздел «Домены» агрегирует current-представления всех корней `domains/*`: каждая BIAN-запись EN·RU
ведёт на **отдельную страницу** `domains/<id>/`; поиск работает по обоим названиям. Страница содержит
Current/Increments/Validation только этого домена. Дополнительные TOBE-представления помечаются
`domain: <id>` (или используют текущий id домена) и автоматически попадают на ту же страницу.
SVG остаются в исходном `domains/*` и не копируются.

Источник разметки ATB — `Obsidian/Карьерный трек/АТБ/ArchOps/домены/`. Corporate не читает Obsidian во время CI:
данные публикуются через новый инкремент ATB `docs/arch/domains/atb/`. Текущий гейт — INC-03, 89 доменов,
обязательный `ProductPortfolio`. Специальные представления `systems/swift/antifraud/sales` не считаются доменами.

## Задачи Earch и мастер

«Задачи» — презентационная категория, не отдельный тип ATB-модели. `sales` (целевые продажи) и `swift`
показаны ссылками на текущий инкремент `domains-atb`, без копирования схем.

Мастер открывается **модально** из `tasks/index.html` (`#designer`); `tasks/designer.html` — standalone fallback.
Он работает без backend: загружает системы из общего `index.json`,
поддерживает поиск по названию/id/CIS, добавление и удаление, локальное сохранение черновика,
перетаскивание блоков с координатами в JSON, экспорт JSON и LikeC4 view.
Экспорт ссылается на существующие id и не копирует элементы модели; C4 использует `autoLayout`
(ручной layout LikeC4 не имитируется, координаты остаются в JSON);
публикация выполняется только через новый инкремент ATB, не из браузера.

Проверки: `node --test front/designer.test.js`; browser smoke на опубликованном артефакте покрывает
отдельную страницу домена, модальное открытие, 44 системы, SFD по CIS-53, drag и сохранение координат,
reload/localStorage, скачивание JSON/LikeC4 и закрытие по Escape.

## Локальная проверка и сборка

```bash
python3 -m pip install PyYAML==6.0.2
python3 front/test_portal.py
node --test front/designer.test.js
GITLAB_TOKEN=... python3 front/arch-portal.py --config front/archops.yaml
python3 front/verify_render.py
```

Результат сборки — `front/_render/` (не коммитится). `--out` позволяет выбрать другой каталог.
Для GitLab также поддерживаются `GITLAB_URL` и `GITLAB_PROJECT`; секреты в репозиторий не помещаются.

## CI/CD

- GitHub Actions выполняет автономную проверку фронта на push и pull request.
- ExInfra выполняет реальную сборку ATB-данных на k3s-server и доставку на nl-vps существующими
  защищёнными ключами платформы. Токены и SSH-ключи в GitHub Secrets не копируются.
- Публичная точка: `https://v.lim-rel.ru/corparch/`, доступ через существующий GitHub OAuth.
