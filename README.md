# Методика агентной разработки

Версионированный процесс от бизнес-потребности до проверенной пользы у пользователей: нормативная методика, шаблоны, исполняющие скиллы и эталонные проверки.

Опубликованная версия — **v0.3.0**. В рабочей ветке готовится **0.4.0**: короткие результаты скиллов, независимые сессии проверок, методы тест-дизайна и анализа, скилл `design.md` и проверки Figma. Проект начинает применять методику только после явного перехода на опубликованный тег.

- Нормативный текст: [METHOD.md](METHOD.md)
- Изменения версий: [CHANGELOG.md](CHANGELOG.md)
- Эталонные проверки: [evals/README.md](evals/README.md)
- Владелец: Денис Шадрин ([@Den-box](https://github.com/Den-box))

## Подключение к проекту

Создайте локальную offline-копию на закреплённый опубликованный тег:

```bash
git submodule add https://github.com/Den-box/agent-development-method.git method
git -C method checkout v0.3.0
git add .gitmodules method
git commit -m "Закрепить методику v0.3.0"
```

В проектном `AGENTS.md` укажите версию, `method/METHOD.md`, локальные скиллы и настройки проекта по [шаблону](templates/project-AGENTS.md). Не используйте только внешнюю ссылку: агент должен читать методику без сети.

## Состав скиллов

- `scale` — масштаб и маршрут;
- `business-analysis` — бизнес-анализ и vision;
- `product-analysis` — сценарии и состояния;
- `interface-design` — `design.md` и проверка Figma;
- `system-analysis` — требования, данные, контракты и НФТ;
- `plan-epic` — планирование крупной работы;
- `run-task` — исполнение;
- `testing` — стратегия, проверки и аудит их полноты после реализации;
- `review-and-accept` — независимое ревью;
- `acceptance` — стенд и приёмка результата;
- выпуск и валидация — этапы маршрута с отдельными решениями человека.

## Проверки репозитория

```bash
python3 -m unittest discover -s skills/business-analysis/scripts -p 'test_*.py' -v
python3 -m unittest discover -s scripts -p 'test_*.py' -v
python3 scripts/check_eval_leakage.py
python3 -m py_compile skills/business-analysis/scripts/check_ids.py skills/business-analysis/scripts/test_check_ids.py scripts/check_links.py scripts/check_eval_leakage.py scripts/test_check_eval_leakage.py
python3 scripts/check_links.py
```

Те же проверки выполняются в GitHub Actions. Эталонные случаи проверяются отдельными свежими прогонами; их наличие не заменяет фактические прогоны.

## Лицензия

Распространяется по [лицензии MIT](LICENSE).
