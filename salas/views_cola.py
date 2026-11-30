"""La API de la cola de "Buscar partida", bajo `/cola/`. Todas las rutas piden sesión.

Todas responden el estado de la búsqueda (ver `Cola._estado`): `fuera`, `buscando`,
`propuesta` o `lista`. Antes de aceptar no se dice contra quién se juega, como en el LoL.
Los errores salen como en las salas: `{"codigo": "...", "detail": "..."}`.
"""

from rest_framework.response import Response

from clasificacion import ligas
from clasificacion.models import Clasificacion
from clasificacion.temporadas import temporada_actual

from .views import _registro, _VistaDeSala


def _mmr_de(usuario) -> int:
    """El MMR oculto de [usuario]; una cuenta sin partidas empieza en el de una nueva."""
    cuenta = Clasificacion.objects.filter(usuario=usuario).first()
    return ligas.mmr_de(cuenta.mu) if cuenta else ligas.MMR_INICIAL


class Cola(_VistaDeSala):
    def get(self, request):
        return Response(_registro().cola.estado(request.user.get_username()))

    def post(self, request):
        """Se pone a buscar partida."""
        # Si la temporada venció, se cierra antes de leer el MMR: tiene que ser el ya reiniciado.
        temporada_actual()
        return Response(_registro().cola.entrar(request.user.get_username(), _mmr_de(request.user)))


class Aceptar(_VistaDeSala):
    def post(self, request):
        return Response(_registro().cola.aceptar(request.user.get_username()))


class Rechazar(_VistaDeSala):
    def post(self, request):
        return Response(_registro().cola.rechazar(request.user.get_username()))


class Salir(_VistaDeSala):
    def post(self, request):
        return Response(_registro().cola.salir(request.user.get_username()))
