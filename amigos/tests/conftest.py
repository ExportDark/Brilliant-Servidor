import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from knox.models import AuthToken
from rest_framework.test import APIClient

from amigos import invitaciones as modulo_invitaciones
from amigos.invitaciones import Invitaciones
from salas import registro as modulo_registro
from salas.tests.ayudantes import dados, reloj, salas  # noqa: F401  (fixtures)


@pytest.fixture(autouse=True)
def _entorno(salas, reloj, monkeypatch):  # noqa: F811
    """Salas con reloj falso, invitaciones con el mismo reloj, y los límites de pedidos en cero."""
    cache.clear()
    monkeypatch.setattr(modulo_registro, 'registro', salas)
    monkeypatch.setattr(modulo_invitaciones, 'registro', Invitaciones(reloj=reloj))
    yield
    cache.clear()


def cliente_de(usuario: str) -> APIClient:
    cuenta, _ = get_user_model().objects.get_or_create(username=usuario)
    _, token = AuthToken.objects.create(cuenta)
    cliente = APIClient()
    cliente.credentials(HTTP_AUTHORIZATION=f'Token {token}')
    return cliente


def amigos(a: str, b: str):
    """Deja a [a] y [b] como amigos, por la API."""
    ca, cb = cliente_de(a), cliente_de(b)
    assert ca.post('/amigos/solicitudes/', {'usuario': b}, format='json').status_code == 200
    assert cb.post(f'/amigos/solicitudes/{a}/aceptar/', format='json').status_code == 200
    return ca, cb
