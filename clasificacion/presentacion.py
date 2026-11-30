"""Cómo se le muestra la clasificación a la app: JSON con las ligas, las divisiones y los
LP. Retador no se guarda: se calcula al leer, entre los de Maestro."""

from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from . import ligas
from .models import Clasificacion, PartidaClasificatoria, Participacion, Temporada, TemporadaJugada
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


def insignia_de(foto: TemporadaJugada) -> str | None:
    """La liga de la insignia de una temporada: la mejor que alcanzó (o Retador), o nada si
    no llegó a clasificarse."""
    if not foto.clasificado:
        return None
    return 'retador' if foto.retador else ligas.Rango(foto.mejor_indice, 0).liga


def ultima_temporada_cerrada() -> Temporada | None:
    return Temporada.objects.filter(termino__isnull=False).order_by('-numero').first()


def marcos_de(ids=None) -> dict[int, str]:
    """El marco del emblema de cada cuenta: la liga de su insignia de la última temporada
    que cerró, hasta que cierre la siguiente. Con [ids] solo de esas cuentas; sin ellas, de
    todas (una consulta)."""
    ultima = ultima_temporada_cerrada()
    if ultima is None:
        return {}
    fotos = TemporadaJugada.objects.filter(temporada=ultima, clasificado=True)
    if ids is not None:
        fotos = fotos.filter(usuario_id__in=list(ids))
    return {f.usuario_id: insignia_de(f) for f in fotos}


def clasificados_por_temporada(ids=None) -> dict[int, int]:
    """Cuántas cuentas se clasificaron en cada temporada ya cerrada."""
    fotos = TemporadaJugada.objects.filter(clasificado=True)
    if ids is not None:
        fotos = fotos.filter(temporada_id__in=list(ids))
    return dict(fotos.values_list('temporada_id').annotate(n=Count('id')))


def _rango_de_foto(foto: TemporadaJugada) -> dict:
    if not foto.clasificado:
        return rango_json(None)
    if foto.retador:
        return _rango_json(ligas.Rango(foto.indice_de_liga, foto.lp), 'retador', None, 'Retador')
    return _rango_de_codigo(ligas.Rango(foto.indice_de_liga, 0).codigo, foto.lp)


def temporada_pasada_json(foto: TemporadaJugada, de: int | None = None) -> dict:
    """Cómo quedó una cuenta en una temporada que ya terminó."""
    mejor = ligas.Rango(foto.mejor_indice, 0).nombre if foto.clasificado else None
    return {
        'temporada': foto.temporada.numero,
        'rango': _rango_de_foto(foto),
        'mejor_liga': mejor,
        'partidas': foto.partidas,
        'victorias': foto.victorias,
        'puesto': foto.puesto_final,
        'de': de,
        'insignia': insignia_de(foto),
    }


def temporadas_pasadas_de(usuario) -> list[dict]:
    fotos = list(TemporadaJugada.objects.filter(usuario=usuario).select_related('temporada'))
    de = clasificados_por_temporada([f.temporada_id for f in fotos])
    return [temporada_pasada_json(f, de.get(f.temporada_id, 0)) for f in fotos]


def insignias_de(usuario) -> list[dict]:
    """Las insignias de [usuario]: una por temporada en que se clasificó, la más nueva primero."""
    fotos = TemporadaJugada.objects.filter(usuario=usuario, clasificado=True).select_related('temporada')
    return [{'temporada': f.temporada.numero, 'liga': insignia_de(f)} for f in fotos]


def resumen_pendiente_de(usuario) -> dict | None:
    """El resumen de fin de temporada que [usuario] todavía no vio: el de la última temporada que
    cerró, si jugó en ella. La app lo muestra una vez y avisa."""
    ultima = ultima_temporada_cerrada()
    if ultima is None:
        return None
    foto = TemporadaJugada.objects.filter(usuario=usuario, temporada=ultima, resumen_visto=False).first()
    if foto is None or foto.partidas == 0:
        return None
    insignia = insignia_de(foto)
    return {
        'temporada': ultima.numero,
        'rango': _rango_de_foto(foto),
        'puesto': foto.puesto_final,
        'de': clasificados_por_temporada([ultima.id]).get(ultima.id, 0),
        'insignia': {'temporada': ultima.numero, 'liga': insignia} if insignia else None,
        'partidas': foto.partidas,
        'victorias': foto.victorias,
    }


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


def fila_de_tabla(puesto: int | None, cuenta: Clasificacion, retadores: set[int], marcos: dict | None = None) -> dict:
    return {
        'puesto': puesto,
        'usuario': cuenta.usuario.get_username(),
        'rango': rango_json(cuenta, retadores),
        **estadisticas_json(cuenta),
        'marco': (marcos or {}).get(cuenta.usuario_id),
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
