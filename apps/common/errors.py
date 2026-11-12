"""Коды ошибок и доменные исключения API.

Вынесено отдельно от обработчика: этот модуль импортируется из настроек DRF
(через permissions), а `rest_framework.views` там ещё не инициализирован.

Контракт ответа — Problem Details (RFC 7807), см. `apps/common/exceptions.py`.

`code` — стабильный бизнес-код: клиент ветвится по нему, а не по тексту.
`retryable` — можно ли повторить запрос без изменений.
"""

from rest_framework import status
from rest_framework.exceptions import APIException

ERROR_TYPE_BASE = "https://helpdesk.campus/errors/"


#: Бизнес-коды, которые отдаёт API. Держим список в одном месте.
class ErrorCode:
    VALIDATION_ERROR = "VALIDATION_ERROR"
    AUTHENTICATION_REQUIRED = "AUTHENTICATION_REQUIRED"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    USER_NOT_APPROVED = "USER_NOT_APPROVED"
    USER_BLOCKED = "USER_BLOCKED"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    NOT_FOUND = "NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    TASK_INVALID_TRANSITION = "TASK_INVALID_TRANSITION"
    TASK_REOPEN_LIMIT_REACHED = "TASK_REOPEN_LIMIT_REACHED"
    PHOTO_AFTER_REQUIRED = "PHOTO_AFTER_REQUIRED"
    ATTACHMENT_TOO_LARGE = "ATTACHMENT_TOO_LARGE"
    ATTACHMENT_TYPE_NOT_ALLOWED = "ATTACHMENT_TYPE_NOT_ALLOWED"
    ATTACHMENT_LIMIT_REACHED = "ATTACHMENT_LIMIT_REACHED"
    TICKET_LINK_INVALID = "TICKET_LINK_INVALID"
    THROTTLED = "THROTTLED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


DEFAULT_CODE_BY_STATUS = {
    400: ErrorCode.VALIDATION_ERROR,
    401: ErrorCode.AUTHENTICATION_REQUIRED,
    403: ErrorCode.PERMISSION_DENIED,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    409: ErrorCode.TASK_INVALID_TRANSITION,
    429: ErrorCode.THROTTLED,
    500: ErrorCode.INTERNAL_ERROR,
}

TITLE_BY_STATUS = {
    400: "Некорректные данные запроса",
    401: "Требуется аутентификация",
    403: "Доступ запрещён",
    404: "Ресурс не найден",
    405: "Метод не поддерживается",
    409: "Недопустимое действие",
    429: "Слишком много запросов",
    500: "Внутренняя ошибка сервера",
}

#: Ошибки, которые имеет смысл повторить тем же запросом.
RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


class ProblemDetailException(APIException):
    """Базовое исключение с бизнес-кодом."""

    business_code = ErrorCode.INTERNAL_ERROR

    def __init__(self, detail=None, *, business_code=None):
        super().__init__(detail)
        if business_code:
            self.business_code = business_code


class BusinessRuleViolation(ProblemDetailException):
    """Действие противоречит бизнес-правилам (недопустимый переход и т.п.)."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Действие недопустимо в текущем состоянии заявки."
    business_code = ErrorCode.TASK_INVALID_TRANSITION


class UserNotApproved(ProblemDetailException):
    """Учётная запись создана, но ещё не подтверждена администратором."""

    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Учётная запись ожидает подтверждения администратором."
    business_code = ErrorCode.USER_NOT_APPROVED


class UserBlocked(ProblemDetailException):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Учётная запись заблокирована."
    business_code = ErrorCode.USER_BLOCKED


class ConsentRequired(ProblemDetailException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Необходимо принять актуальную версию согласия."
    business_code = ErrorCode.CONSENT_REQUIRED
