# Методика агентной разработки

Версионированный процесс от бизнес-анализа до приёмки продукта: нормативная методика, шаблоны и исполняющие скиллы. Сейчас опубликован **черновик v0.1.0**; проект начинает применять его только после явного перехода на закреплённый тег.

- Нормативный текст: [METHOD.md](METHOD.md)
- Изменения версий: [CHANGELOG.md](CHANGELOG.md)
- Владелец: Денис Шадрин ([@Den-box](https://github.com/Den-box))

## Подключение к проекту

После публикации нужного тега создайте локальную offline-копию:

```bash
git submodule add https://github.com/Den-box/agent-development-method.git method
git -C method checkout <TAG>
git add .gitmodules method
git commit -m "Закрепить методику <TAG>"
```

В проектном `AGENTS.md` укажите версию, `method/METHOD.md`, локальные скиллы и настройки проекта по [шаблону](templates/project-AGENTS.md). Не используйте только внешнюю ссылку: агент должен читать методику без сети.

## Проверки репозитория

```bash
python3 -m unittest discover -s skills/business-analysis/scripts -p 'test_*.py' -v
python3 -m py_compile skills/business-analysis/scripts/check_ids.py skills/business-analysis/scripts/test_check_ids.py
python3 scripts/check_links.py
```

Те же проверки выполняются в GitHub Actions.

## Лицензия

Лицензия будет выбрана владельцем до первого стабильного релиза. Публикация исходников не означает предоставление открытой лицензии.
