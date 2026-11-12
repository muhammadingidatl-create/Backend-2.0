from rest_framework.permissions import SAFE_METHODS

from apps.users.permissions import IsApprovedUser


class TicketObjectPermission(IsApprovedUser):
    """Контекстные права на конкретную заявку.

    Наследуемся от IsApprovedUser намеренно: `permission_classes` во вьюхе
    заменяет глобальные права, а не дополняет их. Без наследования сюда прошёл
    бы заблокированный пользователь с ещё живым токеном.

    Роль сама по себе доступа не даёт: заявитель работает только со своими
    заявками, исполнитель — с назначенными ему.
    """

    message = "У вас нет доступа к этой заявке."

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_admin or user.is_dispatcher:
            return True

        # Руководитель по ТЗ только просматривает заявки и аналитику,
        # менять чужие заявки он не должен.
        if user.is_manager and request.method in SAFE_METHODS:
            return True

        is_owner = obj.applicant_id == user.id
        is_assignee = obj.assignee_id == user.id

        if request.method in SAFE_METHODS:
            return is_owner or is_assignee

        # Редактировать текст заявки может только автор и только до начала работ.
        if view.action in {"update", "partial_update"}:
            return is_owner
        return is_owner or is_assignee
