# Блок «Категории и место проблемы» — итог аудита Backend 2.0

## Что было / что стало

| Пункт памятки | Было | Стало |
|---|---|---|
| API справочника категорий | ✅ `/api/v1/categories/` (ReadOnly, `is_active=True`) | не трогали |
| API справочника мест | ✅ `/api/v1/locations/` + фильтры по `building`/`floor`/`zone` | не трогали |
| Возврат категории/места в заявке | ⚠️ только ID | ✅ ID + `category_detail`/`location_detail` |
| Валидация деактивированной категории | ❌ не было | ✅ 400 «Категория деактивирована и недоступна» |
| Валидация несуществующей категории/места | ⚠️ стандартная ошибка DRF | ✅ 400 с понятным сообщением |
| Заявка без категории/места | ✅ работает (поля nullable) | ✅ покрыто тестом |
| Подкатегории | ❌ нет | ⏸ ждёт решения ментора (вопрос 4) |
| Трёхуровневое место (корпус→этаж→помещение) | ⚠️ плоская `Location` | ⏸ ждёт решения ментора (вопрос 1) |
| Обязательность `category`/`location` | ⚠️ необязательные | ⏸ ждёт решения ментора (вопрос 2) |
| Негативные тесты блока | ❌ не было | ✅ 5 тестов в `tests/test_categories_locations.py` |

## Что сделано в коде

- `apps/tickets/serializers.py`:
  - `TicketListSerializer`: добавлены `category_detail`, `location_detail` (вложенные объекты рядом с ID — обратная совместимость сохранена).
  - `TicketCreateSerializer`: `validate_category` (проверка `is_active`), `validate_location`.
  - `TicketUpdateSerializer`: те же валидаторы.
- `tests/test_categories_locations.py`: 5 тестов.
  - `test_ticket_detail_returns_nested_category_and_location`
  - `test_inactive_category_is_rejected`
  - `test_nonexistent_category_is_rejected`
  - `test_nonexistent_location_is_rejected`
  - `test_ticket_without_category_and_location_is_allowed`

## Как проверить руками (для демо)

1. Создать заявку с корректными `category`/`location`:
   `POST /api/v1/tickets/` → 201, в ответе есть `category_detail` и `location_detail`.
2. Получить заявку:
   `GET /api/v1/tickets/{id}/` → 200, оба вложенных объекта на месте.
3. Деактивировать категорию (через админку) и попробовать создать заявку с ней:
   `POST /api/v1/tickets/` → 400, `errors.category = ["Категория деактивирована и недоступна."]`.
4. Отправить несуществующий `category` или `location` (например, `999999`):
   `POST /api/v1/tickets/` → 400, `errors.category` / `errors.location`.
5. Создать заявку без `category`/`location`:
   `POST /api/v1/tickets/` → 201, оба поля `null` (пока ментор не решит сделать их обязательными).

## Вопросы ментору (ждут решения)

1. **Иерархия места.** Оставить плоскую `Location` (корпус+этаж+зона+название в одной строке) или перейти на `Корпус → Этаж → Помещение`?
2. **Обязательность.** Делать ли `category`/`location` обязательными при создании заявки?
3. **Справочник.** Где взять реальный справочник категорий от заказчика? В каком формате?
4. **Подкатегории.** Нужны ли, сколько уровней, может ли заявка ссылаться на корневую категорию?
5. **Тестовые данные.** Нужен ли флаг `is_demo`/`is_test` у категорий/мест?
6. **Формат ответа.** Устраивает ли схема «ID + вложенный объект» или нужно заменить ID на объект полностью?

## Ссылки

- Ветка: `feature/categories-location-audit`
- Тесты: `pytest tests/test_categories_locations.py -v`
- Полный прогон: `pytest` (145 passed)
