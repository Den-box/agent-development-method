# Как сходить в стандарт за нужной главой

OWASP ASVS 5.0.0 — 345 требований в 17 главах. Целиком его не читай и не копируй: открой главу того, что меняет задача.

1. Найди в таблице, что задела задача. Задето несколько строк — глав несколько.
2. Открой главу и читай требования, у которых последняя колонка не больше уровня проекта: при уровне 2 — единицы и двойки.
3. Ответь на каждое: выполнено и где; не выполнено; не относится и почему. Первый раздел главы часто просит записать решение — это вопрос человеку.
4. Ссылайся с версией: `v5.0.0-8.2.2`. Номера от выпуска к выпуску меняются.

Глава не открылась — работай по [десяти проверкам](checks.md) и напиши, какая глава не прочитана. По памяти требования не пересказывай.

| Что меняется | Глава | Требований при уровне 1 | При уровне 2 |
|---|---|---|---|
| Вход, пароли людей, восстановление доступа, второй фактор | [V6 Authentication](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x15-V6-Authentication.md) | 13 | 35 |
| Сессии, выход, «запомнить меня» | [V7 Session Management](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x16-V7-Session-Management.md) | 6 | 18 |
| Вход через другую систему, OAuth, OpenID Connect | [V10 OAuth and OIDC](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x19-V10-OAuth-and-OIDC.md) | 5 | 29 |
| Токены, которые проверяются по подписи: JWT и похожие | [V9 Self-contained Tokens](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x18-V9-Self-contained-Tokens.md) | 4 | 7 |
| Роли и права, доступ к записям и полям | [V8 Authorization](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x17-V8-Authorization.md) | 4 | 7 |
| Запросы к базе, команды системы, шаблоны, вывод на страницу | [V1 Encoding and Sanitization](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x10-V1-Encoding-and-Sanitization.md) | 8 | 27 |
| Проверка ввода, шаги процесса, деньги, защита от автоматов | [V2 Validation and Business Logic](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x11-V2-Validation-and-Business-Logic.md) | 4 | 11 |
| Страницы и заголовки браузера, куки, запросы с других сайтов | [V3 Web Frontend Security](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x12-V3-Web-Frontend-Security.md) | 8 | 19 |
| API: формат, GraphQL, WebSocket | [V4 API and Web Service](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x13-V4-API-and-Web-Service.md) | 2 | 10 |
| Приём, хранение и отдача файлов | [V5 File Handling](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x14-V5-File-Handling.md) | 4 | 9 |
| Шифрование, хеши, случайные числа | [V11 Cryptography](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x20-V11-Cryptography.md) | 3 | 14 |
| Защищённое соединение, сертификаты | [V12 Secure Communication](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x21-V12-Secure-Communication.md) | 3 | 9 |
| Настройки, секреты, связь частей системы между собой | [V13 Configuration](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x22-V13-Configuration.md) | 1 | 13 |
| Личные и другие чувствительные данные: хранение, кеш, срок | [V14 Data Protection](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x23-V14-Data-Protection.md) | 2 | 9 |
| Библиотеки, устройство кода, одновременные действия | [V15 Secure Coding and Architecture](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x24-V15-Secure-Coding-and-Architecture.md) | 3 | 13 |
| Логи безопасности и обработка ошибок | [V16 Security Logging and Error Handling](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x25-V16-Security-Logging-and-Error-Handling.md) | 0 | 16 |
| Звонки и видео в браузере, WebRTC | [V17 WebRTC](https://github.com/OWASP/ASVS/blob/v5.0.0/5.0/en/0x26-V17-WebRTC.md) | 0 | 7 |

Ноль означает, что на этом уровне стандарт ничего не требует: хватит десяти проверок.

**Чего в стандарте нет.** Он про веб-приложения и их API. Мобильное приложение, программа на компьютере, прошивка, настройка серверов и сети, резервные копии в него не входят или входят частично. Скажи об этом человеку и не выдавай проверку за полную.

Таблица — указатель по [OWASP ASVS 5.0.0](https://github.com/OWASP/ASVS/tree/v5.0.0/5.0/en), 30.05.2025; числа посчитаны по его выгрузке 26.12.2026. Файл распространяется на условиях [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), как и сам стандарт.
