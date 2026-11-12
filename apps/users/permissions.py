from rest_framework.permissions import BasePermission

from apps.common.errors import UserBlocked, UserNotApproved

from .models import RoleCode, UserStatus


class IsApprovedUser(BasePermission):
    """Пользователь аутентифицирован И его учётка подтверждена.

    Ставится глобально: даже с валидным токеном заблокированный или ещё не
    подтверждённый пользователь не должен работать с API.
    """

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.status == UserStatus.BLOCKED:
            raise UserBlocked()
        if user.status != UserStatus.ACTIVE:
            raise UserNotApproved()
        return True


class HasAnyRole(IsApprovedUser):
    """Базовый класс: доступ по списку ролей `required_roles`."""

    required_roles: tuple = ()
    message = "Ваша роль не позволяет выполнить это действие."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        return request.user.has_role(*self.required_roles)


class IsAdmin(HasAnyRole):
    required_roles = (RoleCode.ADMIN,)
    message = "Операция доступна только администратору."


class IsDispatcherOrAdmin(HasAnyRole):
    required_roles = (RoleCode.DISPATCHER, RoleCode.ADMIN)


class IsStaffRole(HasAnyRole):
    """Сотрудники службы: видят чужие заявки."""

    required_roles = (
        RoleCode.EXECUTOR,
        RoleCode.DISPATCHER,
        RoleCode.MANAGER,
        RoleCode.ADMIN,
    )
