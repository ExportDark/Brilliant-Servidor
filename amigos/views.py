"""La API de los amigos, bajo `/amigos/`. Todas las rutas piden sesión.

Los errores salen como en las salas: `{"codigo": "...", "detail": "..."}`.
"""

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from salas import registro as modulo_registro

from . import invitaciones as modulo_invitaciones
from . import servicio
from .servicio import ErrorDeAmigos


def _salas():
    # Se busca cada vez, para que los tests puedan cambiar el registro.
    return modulo_registro.registro


def _invitaciones():
    return modulo_invitaciones.registro


class _Vista(APIView):
    def handle_exception(self, exc):
        if isinstance(exc, ErrorDeAmigos):
            return Response({'codigo': exc.codigo, 'detail': exc.mensaje}, status=exc.estado_http)
        return super().handle_exception(exc)

    @staticmethod
    def _lista(cuenta) -> Response:
        return Response(servicio.lista_de(cuenta, _salas().estado_de))


class Lista(_Vista):
    def get(self, request):
        return self._lista(request.user)


class Solicitar(_Vista):
    # Sin tope, alguien podría adivinar nombres de usuario a lo bruto.
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = 'amigos'

    def post(self, request):
        datos = request.data if isinstance(request.data, dict) else {}
        servicio.solicitar(request.user, datos.get('usuario'))
        return self._lista(request.user)


class Aceptar(_Vista):
    def post(self, request, usuario):
        servicio.aceptar(request.user, usuario)
        return self._lista(request.user)


class Rechazar(_Vista):
    def post(self, request, usuario):
        servicio.rechazar(request.user, usuario)
        return self._lista(request.user)


class Quitar(_Vista):
    def delete(self, request, usuario):
        servicio.quitar(request.user, usuario)
        return self._lista(request.user)


class Invitar(_Vista):
    def post(self, request, usuario):
        """Invita a un amigo a la sala (con código, en el lobby) en la que estás."""
        datos = request.data if isinstance(request.data, dict) else {}
        amigo = get_user_model().objects.filter(username__iexact=usuario).first()
        if amigo is None or not servicio.son_amigos(request.user, amigo):
            raise ErrorDeAmigos('no_son_amigos', 'No son amigos.', 404)
        codigo = datos.get('codigo')
        yo = request.user.get_username()
        lobby = _salas().lobby_de(yo)
        if not isinstance(codigo, str) or lobby is None or lobby != codigo.strip().upper():
            raise ErrorDeAmigos('no_estas_en_esa_sala', 'Esa sala ya no está abierta para invitar.', 409)
        _invitaciones().invitar(yo, amigo.get_username(), lobby)
        return Response(status=status.HTTP_204_NO_CONTENT)


class Avisos(_Vista):
    def get(self, request):
        """Lo que la app pregunta seguido: las invitaciones que me hicieron (solo las de salas que
        siguen abiertas) y cuántas solicitudes de amistad tengo."""
        yo = request.user.get_username()
        vigentes = [
            {'de': de, 'codigo': codigo}
            for de, codigo in _invitaciones().de(yo)
            if _salas().lobby_de(de) == codigo
        ]
        return Response({'invitaciones': vigentes, 'solicitudes': servicio.solicitudes_pendientes(request.user)})


class RechazarInvitacion(_Vista):
    def delete(self, request, usuario):
        _invitaciones().quitar(request.user.get_username(), usuario)
        return Response(status=status.HTTP_204_NO_CONTENT)
