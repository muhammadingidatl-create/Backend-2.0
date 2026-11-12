"""Тесты блока «Категории и место проблемы» (аудит Backend 2.0)."""

import pytest
from rest_framework import status


pytestmark = pytest.mark.django_db


# --- 1. Возврат вложенных объектов ---


def test_ticket_detail_returns_nested_category_and_location(auth, applicant, ticket_payload):
    """GET /tickets/{id}/ отдаёт и ID, и вложенные объекты."""
    client = auth(applicant)
    created = client.post("/api/v1/tickets/", ticket_payload, format="json")
    assert created.status_code == status.HTTP_201_CREATED

    response = client.get(f"/api/v1/tickets/{created.data['id']}/")
    assert response.status_code == status.HTTP_200_OK

    assert response.data["category"] is not None
    assert response.data["location"] is not None
    assert response.data["category_detail"]["name"] == "Сантехника"
    assert response.data["location_detail"]["building"] == "A"
    assert response.data["location_detail"]["floor"] == 2


# --- 2. Деактивированная категория ---


def test_inactive_category_is_rejected(auth, applicant, ticket_payload, category):
    """Деактивированную категорию выбрать нельзя."""
    category.is_active = False
    category.save(update_fields=["is_active"])

    client = auth(applicant)
    response = client.post("/api/v1/tickets/", ticket_payload, format="json")

    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "category" in response.data["errors"]


# --- 3. Несуществующая категория ---


def test_nonexistent_category_is_rejected(auth, applicant, ticket_payload):
    payload = dict(ticket_payload)
    payload["category"] = 999999

    client = auth(applicant)
    response = client.post("/api/v1/tickets/", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "category" in response.data["errors"]


# --- 4. Несуществующее помещение ---


def test_nonexistent_location_is_rejected(auth, applicant, ticket_payload):
    payload = dict(ticket_payload)
    payload["location"] = 999999

    client = auth(applicant)
    response = client.post("/api/v1/tickets/", payload, format="json")
    assert response.status_code == status.HTTP_400_BAD_REQUEST
    assert "location" in response.data["errors"]


# --- 5. Заявка без категории и места ---


def test_ticket_without_category_and_location_is_allowed(auth, applicant):
    payload = {
        "title": "Заявка без категории",
        "description": "Проверяем, что поля необязательные",
        "priority": "normal",
    }
    client = auth(applicant)
    response = client.post("/api/v1/tickets/", payload, format="json")
    assert response.status_code == status.HTTP_201_CREATED
    assert response.data["category"] is None
    assert response.data["location"] is None
    assert response.data["category_detail"] is None
    assert response.data["location_detail"] is None
