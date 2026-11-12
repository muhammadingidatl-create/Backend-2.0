# API-контракт (v1)

Базовый префикс: `/api/v1/`. Авторизация: `Authorization: Bearer <access>`.
Машинный контракт — `docs/openapi.yaml`, живая документация — `/api/docs/`.

## Аутентификация

| Метод | Endpoint | Кто | Описание |
|---|---|---|---|
| POST | `/auth/register/` | все | регистрация, роль «Заявитель» по умолчанию |
| POST | `/auth/login/` | все | `{email, password}` → `{access, refresh}` |
| POST | `/auth/refresh/` | все | обновление access-токена |
| GET | `/auth/me/` | авторизованные | текущий пользователь и его роли |

## Заявки

| Метод | Endpoint | Кто | Описание |
|---|---|---|---|
| GET | `/tickets/` | все роли | список в рамках видимости роли |
| POST | `/tickets/` | заявитель | создание, статус `new` |
| GET | `/tickets/{id}/` | автор, исполнитель, служба | карточка + комментарии + история |
| PATCH | `/tickets/{id}/` | автор | правка до начала работ (`new`, `assigned`) |
| DELETE | `/tickets/{id}/` | автор, диспетчер, админ | отмена заявки |
| POST | `/tickets/{id}/assign/` | диспетчер, админ | `{assignee_id}` |
| POST | `/tickets/{id}/start/` | назначенный исполнитель | взять в работу |
| POST | `/tickets/{id}/reject/` | назначенный исполнитель | `{reason}` — отказ |
| POST | `/tickets/{id}/complete/` | назначенный исполнитель | `{resolution}` |
| POST | `/tickets/{id}/confirm/` | автор | `{rating, comment}` — закрытие |
| POST | `/tickets/{id}/reopen/` | автор | `{reason}`, один раз |
| POST | `/tickets/{id}/cancel/` | автор, диспетчер, админ | `{reason}` |
| POST | `/tickets/{id}/status/` | диспетчер, админ | `{status, comment}` |
| GET/POST | `/tickets/{id}/comments/` | участники заявки | `{text, is_internal}` |

Фильтры списка: `?status=&priority=&category=&location=&assignee=&search=&ordering=`.

## Пользователи и роли

| Метод | Endpoint | Кто | Описание |
|---|---|---|---|
| GET | `/users/` | служба | список пользователей |
| POST | `/users/{id}/roles/` | админ | `{role: "executor"}` — выдать роль |
| DELETE | `/users/{id}/roles/{code}/` | админ | отозвать роль |
| GET | `/roles/` | авторизованные | справочник ролей |

## Справочники

`GET /categories/`, `GET /locations/` (фильтры `building`, `floor`, `zone`).

## Дополнительная функциональность

### Вложения

| Метод | Endpoint | Кто | Описание |
|---|---|---|---|
| GET | `/tickets/{id}/attachments/` | участники заявки | список файлов |
| POST | `/tickets/{id}/attachments/` | участники заявки | multipart: `file`, `kind` (`before`/`after`/`extra`) |

Ограничения (настраиваются переменными окружения): до 20 МБ на файл, до 5 файлов
на этап, только изображения и PDF. Если включён `REQUIRE_AFTER_PHOTO=1`,
завершить заявку без фото результата нельзя — вернётся `409 PHOTO_AFTER_REQUIRED`.

### Связи заявок

| Метод | Endpoint | Кто | Описание |
|---|---|---|---|
| GET | `/tickets/{id}/links/` | участники заявки | связи заявки |
| POST | `/tickets/{id}/links/` | диспетчер, руководитель, админ | `{target_id, kind}`: `duplicate`, `related`, `blocked_by` |

### Поиск и фильтры

| Запрос | Что делает |
|---|---|
| `GET /tickets/by-number/2026-00001/` | заявка по бизнес-номеру (с проверкой видимости) |
| `GET /tickets/?overdue=true` | просроченные по SLA |
| `GET /tickets/?mine=true` | мои: где я заявитель или исполнитель |
| `GET /tickets/?created_after=&created_before=` | по периоду создания |
| `GET /tickets/?search=кран&ordering=-due_at` | поиск по теме, описанию и номеру |

### Уведомления

| Метод | Endpoint | Описание |
|---|---|---|
| GET | `/notifications/` | свои уведомления, фильтры `is_read`, `type`, `ticket` |
| GET | `/notifications/unread-count/` | счётчик непрочитанных |
| POST | `/notifications/{id}/read/` | отметить прочитанным |
| POST | `/notifications/read-all/` | отметить все прочитанными |
| GET/PATCH | `/notifications/preferences/` | каналы доставки и тихий режим |

Чужие уведомления не видны никому, включая администратора.

### Отчёты

| Метод | Endpoint | Кто | Описание |
|---|---|---|---|
| GET | `/reports/summary/` | руководитель, диспетчер, админ | статусы, приоритеты, просрочка, среднее время закрытия, средняя оценка |
| GET | `/reports/executors/` | те же | нагрузка по исполнителям: назначено, в работе, закрыто, просрочено, рейтинг |
| GET | `/reports/export/` | те же | выгрузка заявок в CSV (открывается в Excel) |
