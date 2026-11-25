"""La API de la clasificación, bajo `/clasificacion/`. Todas las rutas piden sesión.

Los errores salen como en las salas: `{"codigo": "...", "detail": "..."}`.
"""

from django.contrib.auth import get_user_model
from rest_framework.response import Response
from rest_framework.views import APIView

from . import ligas
from .models import Clasificacion, Participacion
from .presentacion import (
    estadisticas_json,
    fila_de_tabla,
    historial_de,
    participacion_json,
    rango_json,
    retadores_de_hoy,
    temporada_json,
    temporadas_pasadas_de,
)

MAXIMO_EN_LA_TABLA = 200


def _no_encontrado(codigo: str, mensaje: str) -> Response:
    return Response({'codigo': codigo, 'detail': mensaje}, status=404)


class Tabla(APIView):
    def get(self, request):
        """Los clasificados, del más alto al más bajo: Retador y Maestro por LP, y las demás
        ligas por división y LP. Aparte, cuántos siguen en sus partidas de clasificación."""
        retadores = retadores_de_hoy()
        clasificados = (
            Clasificacion.objects.filter(jugadas_de_clasificacion__gte=ligas.PARTIDAS_DE_CLASIFICACION)
            .select_related('usuario')
            .order_by('-indice_de_liga', '-lp', '-mu', 'usuario__username')[:MAXIMO_EN_LA_TABLA]
        )
        filas = []
        for cuenta in clasificados:
            filas.append(fila_de_tabla(0, cuenta, retadores))
        # Los Retador van primero (son el tope de Maestro, que ya viene ordenado por LP).
        filas.sort(key=lambda f: f['rango']['liga'] != 'retador')
        for puesto, fila in enumerate(filas, start=1):
            fila['puesto'] = puesto
        en_clasificacion = Clasificacion.objects.filter(
            jugadas_de_clasificacion__lt=ligas.PARTIDAS_DE_CLASIFICACION,
        ).count()
        clasificandose = (
            Clasificacion.objects.filter(jugadas_de_clasificacion__lt=ligas.PARTIDAS_DE_CLASIFICACION)
            .select_related('usuario')
            .order_by('-jugadas_de_clasificacion', 'usuario__username')[:MAXIMO_EN_LA_TABLA]
        )
        return Response({
            'temporada': temporada_json(),
            'jugadores': filas,
            'en_clasificacion': en_clasificacion,
            'clasificandose': [
                {'usuario': c.usuario.get_username(), 'jugadas_de_clasificacion': c.jugadas_de_clasificacion}
                for c in clasificandose
            ],
        })


class Yo(APIView):
    def get(self, request):
        cuenta = Clasificacion.objects.filter(usuario=request.user).first()
        return Response(
            {
                'usuario': request.user.get_username(),
                'temporada': temporada_json(),
                'rango': rango_json(cuenta),
                **estadisticas_json(cuenta),
            },
        )


class Perfil(APIView):
    def get(self, request, usuario):
        """El perfil de un jugador: su rango, su mejor liga, sus estadísticas y sus últimas
        partidas."""
        cuenta_de_usuario = get_user_model().objects.filter(username__iexact=usuario).first()
        if cuenta_de_usuario is None:
            return _no_encontrado('jugador_no_encontrado', 'No hay ningún jugador con ese nombre.')
        cuenta = Clasificacion.objects.filter(usuario=cuenta_de_usuario).first()
        mejor = None
        if cuenta and cuenta.jugadas_de_clasificacion >= ligas.PARTIDAS_DE_CLASIFICACION:
            mejor = ligas.Rango(cuenta.mejor_indice, 0).nombre
        return Response({
            'usuario': cuenta_de_usuario.get_username(),
            'temporada': temporada_json(),
            'rango': rango_json(cuenta),
            'mejor_liga': mejor,
            **estadisticas_json(cuenta),
            'partidas_recientes': historial_de(cuenta_de_usuario),
            'temporadas_pasadas': temporadas_pasadas_de(cuenta_de_usuario),
        })


class Partida(APIView):
    def get(self, request, codigo):
        """Cómo le fue a quien pregunta en la última partida con ese código: el cambio de LP
        y el rango antes y después. Todavía no está si la partida no terminó o no se guardó."""
        participacion = (
            Participacion.objects.filter(usuario=request.user, partida__codigo=codigo.upper())
            .select_related('partida')
            .order_by('-partida__terminada', '-id')
            .first()
        )
        if participacion is None:
            return _no_encontrado('partida_no_encontrada', 'Esa partida todavía no está registrada.')
        return Response(participacion_json(participacion))
