"""Обработчик ошибок API: формат Problem Details (RFC 7807).

Ответ на любую ошибку:

    HTTP/1.1 409 Conflict
    Content-Type: application/problem+json

    {
      "type": "https://helpdesk.campus/errors/task-invalid-transition",
      "title": "Недопустимое действие",
      "status": 409,
      "detail": "Переход «Новая» → «Выполнена» не разрешён.",
      "code": "TASK_INVALID_TRANSITION",
      "retryable": false
    }

`code` — стабильный бизнес-код: клиент ветвится по нему, а не по тексту ошибки.
Сами коды и доменные исключения живут в `apps/common/errors.py`.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .errors import (  # noqa: F401  (реэкспорт для обратной совместимости)
    DEFAULT_CODE_BY_STATUS,
    ERROR_TYPE_BASE,
    RETRYABLE_STATUSES,
    TITLE_BY_STATUS,
    BusinessRuleViolation,
    ConsentRequired,
    ErrorCode,
    ProblemDetailException,
    UserBlocked,
    UserNotApproved,
)


def _slug(code):
    return code.lower().replace("_", "-")


def api_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        exc = APIException(detail=exc.messages)
        exc.status_code = status.HTTP_400_BAD_REQUEST

    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    http_status = response.status_code
    code = getattr(exc, "business_code", None) or DEFAULT_CODE_BY_STATUS.get(
        http_status, ErrorCode.INTERNAL_ERROR
    )
    payload_in = response.data
    field_errors = None

    if isinstance(payload_in, dict) and set(payload_in) == {"detail"}:
        detail = str(payload_in["detail"])
    elif isinstance(payload_in, list):
        detail = "; ".join(str(item) for item in payload_in)
    elif http_status == status.HTTP_401_UNAUTHORIZED:
        # SimpleJWT кладёт в тело подробности о токене: наружу отдаём общий текст,
        # чтобы не подсказывать, чем именно не понравился токен.
        detail = "Требуется вход в систему."
    else:
        detail = "Запрос не прошёл валидацию."
        field_errors = payload_in
        code = ErrorCode.VALIDATION_ERROR

    problem = {
        "type": f"{ERROR_TYPE_BASE}{_slug(code)}",
        "title": TITLE_BY_STATUS.get(http_status, "Ошибка"),
        "status": http_status,
        "detail": detail,
        "code": code,
        "retryable": http_status in RETRYABLE_STATUSES,
    }
    if field_errors:
        problem["errors"] = field_errors

    return Response(problem, status=http_status, content_type="application/problem+json")
