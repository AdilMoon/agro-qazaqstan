# API

Swagger: /api/docs. Машиночитаемая схема: /api/openapi.json. Все пути ниже имеют префикс /api.

## Авторизация
POST /auth/register {name,email,password} → 201. Пароль ≥12 символов, буквы+цифры, ≤72 байт UTF-8.
POST /auth/verify {token} → подтверждение.
POST /auth/login {email,password} → {user,csrf} и HttpOnly cookie agro_session.
GET /auth/me → {user,csrf,demo}.
Для POST/PATCH/DELETE с сессией отправляйте X-CSRF-Token. Origin должен совпадать с APP_ORIGIN.
POST /auth/logout инвалидирует сессию.
PATCH /profile {name}.
POST /profile/password {current_password,new_password} инвалидирует все сессии.

## Каталог
GET /layers?q=&kind=VEC&offset=0&limit=100 → {items,total}.
POST /layers {name,geojson,access,region,source,acquired_at,description}.
POST /layers/upload — multipart: file, name, access, region, source, acquired_at, description; для растра bands (JSON) и scale.
GET/PATCH/DELETE /layers/{id}. PATCH: {name,description,access}.
GET /layers/{id}/features?bbox=west,south,east,north → FeatureCollection.
GET /layers/{id}/export → GeoJSON или исходный GeoTIFF.
POST /layers/{id}/publish — только ADM, PUB, VEC; публикует внутренний GeoServer SQL-view.

## Анализ
POST /analyses {layer_id,index,low_threshold:0.2,anomaly_threshold:0.15,baseline_id:null} → 202.
GET /analyses?layer_id=&limit=100.
GET /analyses/{id} → status/progress/statistics/error.
GET /analyses/{id}/download → COG.
GET /analyses/{id}/preview.png → географически привязанный PNG-обзор; bounds берутся у исходного слоя.
GET /anomalies.
PATCH /anomalies/{id}/acknowledge.

## Отчёты
POST /reports {title,layer_ids:[uuid,...],format:"pdf"|"xlsx"}.
GET /reports — свои, ADM видит все.
GET /reports/{id}/download.

## Управление
GET /users — ADM.
PATCH /users/{id} {role,active} — ADM; нельзя изменить собственную роль/активность.
GET /audit?offset=0&limit=100 — ADM.
GET /dashboard — агрегаты доступных данных, последние результаты по одинаковому охвату, временные ряды.
GET /geocode?q= — локальный поиск.
GET /health — готовность БД и описание режима.

## Ошибки
401 — требуется вход; 403 — запрещено/CSRF; 404 — объект отсутствует или скрыт; 409 — конфликт/история; 413 — размер; 422 — валидация; 429 — лимит; 503 — недоступна очередь/почта.
API-ошибки имеют detail. Пароли, session-токены и содержимое файлов не записываются в аудит.


## Дополнения 1.1

Подробные правила и примеры: BACKEND-V1.1.md. Полная схема: openapi.json.

| Метод и путь (префикс /api) | Назначение |
|---|---|
| GET/POST /workspaces | Свои хозяйства / создание команды |
| GET/POST /workspaces/{id}/members | Участники / добавление подтверждённого аккаунта |
| PATCH/DELETE /workspaces/{id}/members/{user_id} | Изменение роли / отзыв доступа |
| GET /auth/sessions | Свои действующие сессии |
| DELETE /auth/sessions/{id} | Отзыв сессии |
| POST /auth/forgot-password | {email}; одинаковый ответ 202 для известного/неизвестного адреса |
| POST /auth/reset-password | {token,password}; одноразовая ссылка, 15 минут |
| GET /layers/{id}/feature-page | bbox, offset, limit до 2000; total и next_offset |
| POST /analyses/{id}/cancel | Кооперативная отмена; только автор/ADM |
| POST /analyses/{id}/retry | Новый расчёт после failed/cancelled |
| GET /analyses/{id}/tiles/{z}/{x}/{y}.png | Авторизованный XYZ PNG 256×256 |
| GET /health/live | Доступность API |
| GET /health/ready | БД/PostGIS и брокер, 503 при отказе |
| GET /operations/queue | Диагностика задач и outbox; ADM |

X-Workspace-ID выбирает хозяйство. /auth/login и /auth/me дополнительно возвращают workspace_id/workspace_role. Глобальная role сохраняет прежнее значение.

POST /analyses принимает aoi (Polygon/MultiPolygon EPSG:4326) и all_touched. Idempotency-Key (8–128 ASCII букв/цифр/.-_) возвращает прежний расчёт при повторе того же тела, 409 при другом теле. Сбой немедленной доставки в брокер больше не означает потерю задачи или 503: задача остаётся queued для outbox.

GET слоя возвращает ETag и revision. PATCH принимает If-Match с точным ETag, например "1"; конфликт версии — 412. Отсутствие заголовка пока поддерживается для старого UI. Ответы содержат X-Request-ID.


## Дополнения 1.2

Сезоны и работы имеют типизированные схемы SeasonRead/WorkRead, обязательные expected_revision при изменении и приватный доступ внутри активного хозяйства. Новые пути: /agronomy/catalog, /agronomy/summary, /fields/{id}/seasons, /seasons/{id}, /seasons/{id}/status, /seasons/{id}/work, /field-work, /field-work/{id}, /field-work/{id}/status, /fields/{id}/monitoring, /fields/{id}/timeline, /analysis-comparisons.

Полные примеры тел, переходы статусов, фильтры календаря и научные ограничения сравнения — в BACKEND-V1.2.md. Для денег и количеств используются JSON-строки Decimal. Закрытые сезоны и завершённые/отменённые работы не редактируются; слой с сезонной историей не удаляется.


## Дополнения 1.5

GET /api/analysis-comparisons?first_id=...&second_id=... возвращает ComparisonResult (см. OpenAPI), включая диагностику качества, scope, low_percent_delta и valid_pixels_delta_percent. Доступ: ADM/ANL/FRM с проверкой обоих исходных слоёв. GET /api/analysis-comparisons/export принимает ту же пару, повторяет проверки и отдаёт UTF-8 CSV с Cache-Control: no-store.

Ответы задач /api/analyses и /api/analyses/{id} дополнены owner_id для отображения доступных действий; авторизация отмены/повтора по-прежнему выполняется сервером. Подробнее: PRODUCT-V1.5.md.
