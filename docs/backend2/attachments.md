# Блок «Вложения к заявке» — итог аудита Backend 2.0

## Вердикт

Блок **уже реализован** в Backend 1.0 и покрыт тестами. По правилу памятки
(«готовые функции повторно создавать не нужно») — код не дублировали,
провели аудит полного сценария. Единственный пробел — **видео** (вопрос ментору).

## Что было / что стало

| Пункт памятки | Было | Стало |
|---|---|---|
| Добавление фото | ✅ `POST /tickets/{id}/attachments/` + `services.add_attachment` | не трогали, проверено |
| Получение фото | ✅ `GET /tickets/{id}/attachments/` + `AttachmentDownloadView` | не трогали, проверено |
| **Видео** | ❌ нет в `ALLOWED_ATTACHMENT_TYPES` и `FILE_SIGNATURES` | ⏸ ждёт решения ментора (вопрос 7) |
| Автор и сведения о файле | ✅ `uploaded_by`, `original_name`, `size`, `content_type` | не трогали |
| Право на добавление | ✅ участник / диспетчер / админ, иначе `PermissionDenied` | не трогали |
| Право на получение | ✅ `Ticket.objects.visible_to(user)` → чужая 404 | не трогали |
| Проверка типа по сигнатуре | ✅ `sniff_content_type` + `FILE_SIGNATURES` | не трогали |
| Ограничение размера | ✅ 20 МБ, `ATTACHMENT_TOO_LARGE` | не трогали |
| Ограничение количества | ✅ 5 на `kind`, `ATTACHMENT_LIMIT_REACHED` | не трогали |
| Отсутствие файла | ✅ DRF `required` → 400 | не трогали |
| Фото результата (необязательное) | ✅ `kind=after`, `REQUIRE_AFTER_PHOTO=False` | не трогали |
| Закрытая заявка не принимает файлы | ✅ `is_terminal` → `BusinessRuleViolation` | не трогали |

## Покрытие тестами (уже было)

`tests/test_extras.py` (раздел «вложения»):
- добавление файла;
- `ATTACHMENT_TOO_LARGE`;
- `ATTACHMENT_TYPE_NOT_ALLOWED`;
- `ATTACHMENT_LIMIT_REACHED`.

`tests/test_email_and_security.py`:
- `ATTACHMENT_TYPE_NOT_ALLOWED` (повторная проверка).

`tests/test_security_audit.py`:
- `test_attachment_download_requires_access` — чужой без доступа → 404;
- `test_attachment_download_requires_authentication` — без авторизации → 401;
- `test_attachment_response_has_no_public_file_path` — нет публичного пути.

## Как проверить руками (для демо)

1. Загрузить фото к своей заявке:
   `POST /api/v1/tickets/{id}/attachments/` (multipart, `file`, `kind=before`) → 201.
2. Получить список вложений:
   `GET /api/v1/tickets/{id}/attachments/` → 200, есть `download_url`.
3. Скачать:
   `GET /api/v1/attachments/{attachment_id}/download/` → 200, файл.
4. Чужой пользователь по тому же URL → 404 (не раскрываем существование).
5. Без токена → 401.
6. Загрузить `.exe`, переименованный в `.png` → 400 `ATTACHMENT_TYPE_NOT_ALLOWED` (sniff по сигнатуре).
7. Загрузить файл больше 20 МБ → 400 `ATTACHMENT_TOO_LARGE`.
8. Загрузить 6-й файл с `kind=before` → 400 `ATTACHMENT_LIMIT_REACHED`.

## Вопрос ментору (ждёт решения)

7. **Видео.** Памятка: «Реализовать добавление и получение **фото и видео**».
   Сейчас `ALLOWED_ATTACHMENT_TYPES` содержит только изображения и PDF, видео
   отклоняется как неподдерживаемый тип. Нужно ли видео? Если да — какие
   форматы (`video/mp4`, `video/quicktime`, ...) и какой максимальный размер
   (20 МБ для видео мало)?

## Ссылки

- Ветка: `feature/categories-location-audit`
- Код блока: `apps/tickets/services.py` (`add_attachment`, `sniff_content_type`), `apps/tickets/views.py` (`AttachmentDownloadView`, `attachments`)
- Тесты: `tests/test_extras.py`, `tests/test_security_audit.py`, `tests/test_email_and_security.py`
