import pytest
from django.contrib.auth import get_user_model
from knox.models import AuthToken
from rest_framework.test import APIClient

from salas import registro as modulo_registro
from salas.tests.ayudantes import dados, reloj, salas  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def _registro_de_prueba(salas, monkeypatch):  # noqa: F811
    """Cada test usa un registro de salas con reloj y dados falsos, vacío."""
    monkeypatch.setattr(modulo_registro, 'registro', salas)


def cliente_de(usuario: str) -> APIClient:
    """Un cliente con sesión iniciada como [usuario] (la cuenta se crea si no existe)."""
    cuenta, _ = get_user_model().objects.get_or_create(username=usuario)
    _, token = AuthToken.objects.create(cuenta)
    cliente = APIClient()
    cliente.credentials(HTTP_AUTHORIZATION=f'Token {token}')
    return cliente
