import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.tickets.models import Category, Location
from apps.users.models import (
    ConsentVersion,
    Role,
    RoleCode,
    User,
    UserStatus,
)

PASSWORD = "Bootcamp2026!"


@pytest.fixture(autouse=True)
def reset_throttles():
    """Счётчики троттлинга живут в кэше и текут между тестами — чистим их."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def roles(db):
    # роли уже созданы миграцией 0004_seed_roles — просто подтягиваем их
    return {
        code: Role.objects.get_or_create(code=code, defaults={"name": label})[0]
        for code, label in RoleCode.choices
    }


@pytest.fixture
def make_user(db, roles):
    def _make(email, *role_codes, status=UserStatus.ACTIVE):
        user = User.objects.create_user(
            email=email,
            username=email.split("@")[0],
            password=PASSWORD,
            status=status,
        )
        for code in role_codes:
            user.roles.add(roles[code])
        return user

    return _make


@pytest.fixture
def applicant(make_user):
    return make_user("app@campus.ru", RoleCode.EMPLOYEE)


@pytest.fixture
def other_applicant(make_user):
    return make_user("app2@campus.ru", RoleCode.EMPLOYEE)


@pytest.fixture
def executor(make_user):
    return make_user("exec@campus.ru", RoleCode.EXECUTOR)


@pytest.fixture
def dispatcher(make_user):
    return make_user("disp@campus.ru", RoleCode.DISPATCHER)


@pytest.fixture
def admin_user(make_user):
    return make_user("admin@campus.ru", RoleCode.ADMIN)


@pytest.fixture
def auth(api):
    def _auth(user):
        client = APIClient()
        response = client.post("/api/v1/auth/login/", {"email": user.email, "password": PASSWORD})
        assert response.status_code == 200, response.data
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        return client

    return _auth


@pytest.fixture
def category(db):
    return Category.objects.create(name="Сантехника", slug="plumbing")


@pytest.fixture
def location(db):
    return Location.objects.create(
        building="A", floor=2, zone=Location.Zone.KITCHEN, name="Кухня А-2"
    )


@pytest.fixture
def ticket_payload(category, location):
    return {
        "title": "Течёт кран на кухне",
        "description": "Вода капает постоянно, лужа под мойкой.",
        "priority": "high",
        "category": category.id,
        "location": location.id,
    }


@pytest.fixture
def consent(db):
    return ConsentVersion.objects.create(
        version="1.0", body="Согласие на обработку персональных данных."
    )


@pytest.fixture
def pending_user(make_user):
    """Зарегистрирован, но ещё не подтверждён администратором."""
    return make_user("pending@campus.ru", RoleCode.GUEST, status=UserStatus.PENDING_APPROVAL)


@pytest.fixture
def blocked_user(make_user):
    return make_user("blocked@campus.ru", RoleCode.EMPLOYEE, status=UserStatus.BLOCKED)


@pytest.fixture
def manager(make_user):
    return make_user("manager@campus.ru", RoleCode.MANAGER)
