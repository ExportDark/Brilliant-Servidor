"""Cómo se le muestra la clasificación a la app: JSON con las ligas, las divisiones y los
LP. Retador no se guarda: se calcula al leer, entre los de Maestro."""

from datetime import timedelta

from django.utils import timezone

from . import ligas
from .models import Clasificacion, PartidaClasificatoria, Participacion, TemporadaJugada
from .temporadas import temporada_actual

# Para ser Retador hay que haber jugado en estos días: nadie se queda con el título sin jugar.
DIAS_DE_ACTIVIDAD_PARA_RETADOR = 14


def retadores_de_hoy() -> set[int]:
    """Los ids de cuenta que son Retador ahora: los 3 de Maestro con más LP, con 100 o más y
    que jugaron en los últimos [DIAS_DE_ACTIVIDAD_PARA_RETADOR] días."""
    maestros = Clasificacion.objects.filter(
        indice_de_liga__gte=ligas.INDICE_DE_MAESTRO,
        jugadas_de_clasificacion__gte=ligas.PARTIDAS_DE_CLASIFICACION,
        actualizada__gte=timezone.now() - timedelta(days=DIAS_DE_ACTIVIDAD_PARA_RETADOR),
    ).values_list('usuario_id', 'lp')
    return ligas.retadores(list(maestros))


def temporada_json() -> dict:
    actual = temporada_actual()
    return {
        'numero': actual.numero,
        'empezo': actual.empezo.isoformat(),
        'termina': actual.termina_el.isoformat() if actual.termina_el else None,
    }


def temporada_pasada_json(foto: TemporadaJugada) -> dict:
    """Cómo quedó una cuenta en una temporada que ya terminó."""
    if not foto.clasificado:
        rango = rango_json(None)
    elif foto.retador:
        rango = _rango_json(ligas.Rango(foto.indice_de_liga, foto.lp), 'retador', None, 'Retador')
    else:
        rango = _rango_de_codigo(ligas.Rango(foto.indice_de_liga, 0).codigo, foto.lp)
    mejor = ligas.Rango(foto.mejor_indice, 0).nombre if foto.clasificado else None
    return {
        'temporada': foto.temporada.numero,
        'rango': rango,
        'mejor_liga': mejor,
        'partidas': foto.partidas,
        'victorias': foto.victorias,
    }


def temporadas_pasadas_de(usuario) -> list[dict]:
    fotos = TemporadaJugada.objects.filter(usuario=usuario).select_related('temporada')
    return [temporada_pasada_json(f) for f in fotos]


def rango_json(cuenta: Clasificacion | None, retadores: set[int] | None = None) -> dict:
    """El rango de una cuenta. Mientras juega las partidas de clasificación, no tiene
    liga: solo cuántas lleva."""
    jugadas = cuenta.jugadas_de_clasificacion if cuenta else 0
    if cuenta is None or jugadas < ligas.PARTIDAS_DE_CLASIFICACION:
        return {
            'clasificado': False,
            'jugadas_de_clasificacion': jugadas,
            'de_clasificacion': ligas.PARTIDAS_DE_CLASIFICACION,
            'liga': None,
            'division': None,
            'lp': None,
            'nombre': None,
        }
    rango = ligas.Rango(cuenta.indice_de_liga, cuenta.lp)
    if retadores is None:
        retadores = retadores_de_hoy()
    if cuenta.usuario_id in retadores:
        return _rango_json(rango, 'retador', None, 'Retador')
    return _rango_json(rango, rango.liga, rango.division, rango.nombre)


def _rango_json(rango: ligas.Rango, liga: str, division: int | None, nombre: str) -> dict:
    return {
        'clasificado': True,
        'jugadas_de_clasificacion': ligas.PARTIDAS_DE_CLASIFICACION,
        'de_clasificacion': ligas.PARTIDAS_DE_CLASIFICACION,
        'liga': liga,
        'division': division,
        'lp': rango.lp,
        'nombre': nombre,
    }


def _rango_de_codigo(codigo: str, lp: int | None) -> dict | None:
    if not codigo:
        return None
    rango = ligas.Rango(ligas.indice_de(codigo), lp or 0)
    return _rango_json(rango, rango.liga, rango.division, rango.nombre)


def estadisticas_json(cuenta: Clasificacion | None) -> dict:
    partidas = cuenta.partidas if cuenta else 0
    victorias = cuenta.victorias if cuenta else 0
    return {
        'partidas': partidas,
        'victorias': victorias,
        'porcentaje_de_victorias': round(100 * victorias / partidas) if partidas else 0,
    }


def fila_de_tabla(puesto: int, cuenta: Clasificacion, retadores: set[int]) -> dict:
    return {
        'puesto': puesto,
        'usuario': cuenta.usuario.get_username(),
        'rango': rango_json(cuenta, retadores),
        **estadisticas_json(cuenta),
    }


def participacion_json(participacion: Participacion) -> dict:
    partida = participacion.partida
    return {
        'id': partida.id,
        'codigo': partida.codigo,
        'terminada': partida.terminada.isoformat(),
        'nivel': partida.nivel,
        'jugadores': partida.jugadores,
        'motivo': partida.motivo,
        'anulada': partida.anulada,
        'puesto': participacion.puesto,
        'puntos': participacion.puntos,
        'estado': participacion.estado,
        'cambio': participacion.cambio,
        'proteccion': participacion.proteccion or None,
        'movimiento': participacion.movimiento or None,
        'rango_antes': _rango_de_codigo(participacion.rango_antes, participacion.lp_antes),
        'rango_despues': _rango_de_codigo(participacion.rango_despues, participacion.lp_despues),
    }


def historial_de(usuario, cuantas: int = 20, desde: int = 0) -> list[dict]:
    """Las partidas de [usuario] de la [desde] en adelante, las más nuevas primero."""
    participaciones = (
        Participacion.objects.filter(usuario=usuario)
        .select_related('partida')
        .order_by('-partida__terminada', '-id')[desde:desde + cuantas]
    )
    return [participacion_json(p) for p in participaciones]


def total_de_partidas(usuario) -> int:
    return Participacion.objects.filter(usuario=usuario).count()


def participante_json(participacion: Participacion) -> dict:
    """Uno de los que jugaron una partida, para el detalle. Si su cuenta se borró, `usuario` es
    nulo (el nombre no se muestra). Nunca sale el rating oculto ni los tableros."""
    return {
        'usuario': participacion.usuario.get_username() if participacion.usuario else None,
        'puesto': participacion.puesto,
        'puntos': participacion.puntos,
        'primeros': participacion.primeros,
        'estado': participacion.estado,
        'cambio': participacion.cambio,
        'proteccion': participacion.proteccion or None,
        'movimiento': participacion.movimiento or None,
        'rango_antes': _rango_de_codigo(participacion.rango_antes, participacion.lp_antes),
        'rango_despues': _rango_de_codigo(participacion.rango_despues, participacion.lp_despues),
    }


def participantes_de(partida: PartidaClasificatoria) -> list[dict]:
    participaciones = partida.participaciones.select_related('usuario').order_by('puesto', 'id')
    return [participante_json(p) for p in participaciones]


def detalle_json(partida: PartidaClasificatoria) -> dict:
    """Una partida guardada, con todos los que la jugaron."""
    return {
        'id': partida.id,
        'codigo': partida.codigo,
        'terminada': partida.terminada.isoformat(),
        'nivel': partida.nivel,
        'jugadores': partida.jugadores,
        'motivo': partida.motivo,
        'anulada': partida.anulada,
        'temporada': partida.temporada.numero if partida.temporada else None,
        'participantes': participantes_de(partida),
    }
