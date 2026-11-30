"""Guardar en la base las partidas que terminaron. El dominio de las salas no toca la base
(es Python puro y corre bajo un cerrojo): deja los resúmenes en una cola, y las vistas
los guardan después de contestar, ya sin el cerrojo."""

import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from salas.dominio import ResumenDePartida

from . import rating
from .temporadas import temporada_actual
from .models import Participacion, PartidaClasificatoria

registro_de_errores = logging.getLogger(__name__)


def guardar(resumen: ResumenDePartida) -> PartidaClasificatoria:
    """Guarda una partida terminada y a sus participantes, todo o nada. Un participante
    cuya cuenta ya no existe se guarda sin usuario."""
    usuarios = {
        u.get_username(): u
        for u in get_user_model().objects.filter(username__in=[p.usuario for p in resumen.participantes])
    }
    # Antes de la transacción: si la temporada venció, se cierra (y se reinician los rangos) ya, y
    # esta partida cuenta en la nueva, como la primera de clasificación de quien la juega.
    temporada = temporada_actual()
    with transaction.atomic():
        partida = PartidaClasificatoria.objects.create(
            temporada=temporada,
            codigo=resumen.codigo,
            nivel=resumen.nivel,
            jugadores=len(resumen.participantes),
            motivo=resumen.motivo,
            anulada=resumen.anulada,
            terminada=timezone.now(),
        )
        Participacion.objects.bulk_create(
            Participacion(
                partida=partida,
                usuario=usuarios.get(p.usuario),
                nombre=p.usuario,
                puesto=p.puesto,
                puntos=p.puntos,
                primeros=p.primeros,
                estado=p.estado,
            )
            for p in resumen.participantes
        )
        rating.aplicar(partida)
    return partida


def guardar_las_terminadas(registro) -> None:
    """Guarda lo que el [registro] de salas tenga pendiente. Si una partida falla, se
    anota en el registro de errores y no se pierde la respuesta del pedido que la causó."""
    for resumen in registro.retirar_resumenes():
        try:
            guardar(resumen)
        except Exception:  # noqa: BLE001 - nada de esto debe romper la respuesta
            registro_de_errores.exception('No se pudo guardar la partida %s', resumen.codigo)
