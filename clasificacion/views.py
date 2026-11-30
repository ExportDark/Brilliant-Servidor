"""La API de la clasificación, bajo `/clasificacion/`. Todas las rutas piden sesión.

Los errores salen como en las salas: `{"codigo": "...", "detail": "..."}`.
"""

from django.contrib.auth import get_user_model
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import ligas, tabla
from .models import Clasificacion, PartidaClasificatoria, Participacion
from .presentacion import (
    detalle_json,
    estadisticas_json,
    fila_de_tabla,
    historial_de,
    participacion_json,
    participantes_de,
    rango_json,
    retadores_de_hoy,
    temporada_json,
    temporadas_pasadas_de,
    total_de_partidas,
)
from .temporadas import temporada_actual

MAXIMO_EN_LA_TABLA = 200
# Lo más largo que puede ser el texto de una búsqueda por nombre.
MAXIMO_DE_BUSQUEDA = 30


def _no_encontrado(codigo: str, mensaje: str) -> Response:
    return Response({'codigo': codigo, 'detail': mensaje}, status=404)


class _ConsultaInvalida(Exception):
    pass


def _entero(parametros, nombre: str, defecto: int, minimo: int, maximo: int | None = None) -> int:
    crudo = parametros.get(nombre)
    if crudo is None or crudo == '':
        return defecto
    try:
        valor = int(crudo)
    except ValueError:
        raise _ConsultaInvalida(f'«{nombre}» tiene que ser un número entero.') from None
    if valor < minimo or (maximo is not None and valor > maximo):
        raise _ConsultaInvalida(f'«{nombre}» está fuera de rango.')
    return valor


class Tabla(APIView):
    """La tabla de los clasificados, por páginas. Sin parámetros: los 200 primeros, como
    siempre. Con `desde` y `cuantos` pide una página; `liga` filtra por liga (o
    `en_clasificacion`); `buscar` busca por nombre; y con `con_clasificandose=1` los que siguen
    en clasificación van al final de la misma lista, con `puesto` nulo."""

    def get_throttles(self):
        if self.request.query_params.get('buscar'):
            self.throttle_scope = 'busqueda'
            return [ScopedRateThrottle()]
        return []

    def get(self, request):
        temporada_actual()  # si venció la temporada, se cierra antes de leer la tabla
        parametros = request.query_params
        try:
            desde = _entero(parametros, 'desde', 0, 0)
            cuantos = _entero(parametros, 'cuantos', MAXIMO_EN_LA_TABLA, 1, MAXIMO_EN_LA_TABLA)
        except _ConsultaInvalida as error:
            return Response({'codigo': 'consulta_invalida', 'detail': str(error)}, status=400)
        liga = parametros.get('liga') or None
        if liga is not None and liga not in (*tabla.LIGAS_DE_LA_TABLA, 'en_clasificacion'):
            return Response({'codigo': 'liga_desconocida', 'detail': 'Esa liga no existe.'}, status=400)
        texto = (parametros.get('buscar') or '').strip()[:MAXIMO_DE_BUSQUEDA]
        con_clasificandose = parametros.get('con_clasificandose') == '1'

        retadores = retadores_de_hoy()
        total_clasificados = tabla.clasificados().count()
        total_en_clasificacion = tabla.clasificandose().count()
        filas: list[dict] = []
        placement: list = []
        total = total_clasificados
        if texto:
            encontrados, placement = tabla.buscar(texto, cuantos, retadores)
            filas = [fila_de_tabla(puesto, cuenta, retadores) for puesto, cuenta in encontrados]
            total = len(filas)
        elif liga == 'en_clasificacion':
            placement = tabla.en_clasificacion(desde, cuantos)
            total = total_en_clasificacion
        elif con_clasificandose and liga is None:
            total = total_clasificados + total_en_clasificacion
            filas = [fila_de_tabla(p, c, retadores) for p, c in tabla.pagina(desde, cuantos, retadores)]
            faltan = cuantos - len(filas)
            if faltan > 0:
                salto = max(0, desde - total_clasificados)
                placement = tabla.en_clasificacion(salto, faltan)
        else:
            if liga is not None:
                total = tabla.conteo_por_liga(retadores)[liga]
            filas = [fila_de_tabla(p, c, retadores) for p, c in tabla.pagina(desde, cuantos, retadores, liga)]

        en_la_misma_lista = con_clasificandose and not texto and liga is None
        if en_la_misma_lista or liga == 'en_clasificacion':
            filas += [fila_de_tabla(None, c, retadores) for c in placement]
            placement = []
        aparte = []
        if not con_clasificandose and liga is None or texto:
            if not texto:
                placement = tabla.en_clasificacion(0, MAXIMO_EN_LA_TABLA)
            aparte = [
                {'usuario': c.usuario.get_username(), 'jugadas_de_clasificacion': c.jugadas_de_clasificacion}
                for c in placement
            ]
        return Response({
            'temporada': temporada_json(),
            'total': total,
            'desde': desde,
            'clasificados': total_clasificados,
            'en_clasificacion': total_en_clasificacion,
            'ligas': tabla.conteo_por_liga(retadores),
            'jugadores': filas,
            'yo': _mi_puesto(request.user, retadores),
            'clasificandose': aparte,
        })


def _mi_puesto(usuario, retadores: set[int]) -> dict:
    """Dónde estoy en la tabla, aunque no salga en la página que se pidió."""
    cuenta = Clasificacion.objects.filter(usuario=usuario).select_related('usuario').first()
    puesto = tabla.puesto_de(cuenta, retadores) if cuenta else None
    return {
        'puesto': puesto,
        'fila': fila_de_tabla(puesto, cuenta, retadores) if puesto is not None else None,
        'rango': rango_json(cuenta, retadores),
    }


class Yo(APIView):
    def get(self, request):
        temporada_actual()
        retadores = retadores_de_hoy()
        cuenta = Clasificacion.objects.filter(usuario=request.user).select_related('usuario').first()
        return Response(
            {
                'usuario': request.user.get_username(),
                'temporada': temporada_json(),
                'rango': rango_json(cuenta, retadores),
                'puesto': tabla.puesto_de(cuenta, retadores) if cuenta else None,
                'clasificados': tabla.clasificados().count(),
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
        temporada_actual()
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
        return Response({**participacion_json(participacion), 'participantes': participantes_de(participacion.partida)})


class PartidasDeUnJugador(APIView):
    def get(self, request, usuario):
        """El historial de un jugador por páginas (las más nuevas primero)."""
        cuenta_de_usuario = get_user_model().objects.filter(username__iexact=usuario).first()
        if cuenta_de_usuario is None:
            return _no_encontrado('jugador_no_encontrado', 'No hay ningún jugador con ese nombre.')
        try:
            desde = _entero(request.query_params, 'desde', 0, 0)
            cuantos = _entero(request.query_params, 'cuantos', 20, 1, MAXIMO_EN_LA_TABLA)
        except _ConsultaInvalida as error:
            return Response({'codigo': 'consulta_invalida', 'detail': str(error)}, status=400)
        return Response({
            'total': total_de_partidas(cuenta_de_usuario),
            'desde': desde,
            'partidas': historial_de(cuenta_de_usuario, cuantos, desde),
        })


class Detalle(APIView):
    def get(self, request, identificador):
        """Una partida guardada con todos los que la jugaron. Cualquiera con sesión puede verla:
        el historial de cada jugador ya es público."""
        partida = PartidaClasificatoria.objects.filter(pk=identificador).select_related('temporada').first()
        if partida is None:
            return _no_encontrado('partida_no_encontrada', 'No existe esa partida.')
        return Response(detalle_json(partida))
