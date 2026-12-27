# Corporate ArchOps — front

Самостоятельный статический фронт Corporate ArchOps. Первая предметная область — ATB.
Внутренняя раскладка моделей, инкременты, ADR и страницы сохранены без изменений.

## Источники

`archops.yaml` читает только `docs/arch/**` из `atb/atb-architecture` и `atb/atb-adr` через GitLab API.
Код продуктов и содержимое моделей в этот репозиторий не копируются.

## Локальная проверка и сборка

```bash
python3 -m pip install PyYAML==6.0.2
python3 front/test_portal.py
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
