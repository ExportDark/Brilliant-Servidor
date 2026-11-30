"""El rating de cada cuenta después de cada partida del servidor.

Usa OpenSkill (Weng-Lin, modelo Plackett-Luce): un rating pensado para todos contra todos
con cualquier cantidad de jugadores, que lleva la habilidad (`mu`) y la duda (`sigma`) de
cada uno. De la habilidad sale el MMR oculto (`ligas.mmr_de`); lo que se ve son las ligas y
los LP (`ligas.py`).
"""

from django.db import transaction
from openskill.models import PlackettLuce

from . import ligas
from .models import Clasificacion, Participacion, PartidaClasificatoria

_MODELO = PlackettLuce()


def aplicar(partida: PartidaClasificatoria) -> None:
    """Pone al día el rating y el rango de los que jugaron [partida], y anota en cada
    participación cómo estaba y cómo quedó.

    - **Quien se fue (se rindió o se desconectó) pierde como último**, aunque su salida haya
      sido tarde y el orden de salida lo deje a media tabla: los LP se calculan con el último
      puesto. Para el rating oculto (OpenSkill) sí se usa el orden de salida: es información
      real de habilidad. Y nunca suma una victoria.
    - En una partida anulada (terminó por abandono antes de la ronda 3) solo cambian los que
      se fueron.
    - Quien ya no tiene cuenta no cuenta: los puestos se vuelven a numerar entre las cuentas
      que quedan (conservando los empates), para que los LP sigan en su escala. Con menos de 2
      cuentas no hay contra quién y no se hace nada."""
    participaciones = [p for p in partida.participaciones.select_related('usuario') if p.usuario is not None]
    if len(participaciones) < 2:
        return
    with transaction.atomic():
        cuentas = {
            p.id: Clasificacion.objects.select_for_update().get_or_create(usuario=p.usuario)[0]
            for p in participaciones
        }
        # Los puestos entre las cuentas que quedan: 1, 2, 2, 4... (los empates se conservan).
        puestos = [1 + sum(1 for otra in participaciones if otra.puesto < p.puesto) for p in participaciones]
        promedios = ligas.puestos_promedio(puestos)
        jugadores = len(participaciones)
        nuevos = _MODELO.rate(
            [[_MODELO.rating(mu=cuentas[p.id].mu, sigma=cuentas[p.id].sigma)] for p in participaciones],
            ranks=puestos,
        )
        for participacion, puesto, promedio, [nuevo] in zip(participaciones, puestos, promedios, nuevos):
            se_quedo = participacion.estado == 'activo'
            if partida.anulada and se_quedo:
                _sin_cambio(cuentas[participacion.id], participacion)
                continue
            _actualizar(
                cuentas[participacion.id],
                participacion,
                jugadores,
                promedio if se_quedo else jugadores,
                nuevo.mu,
                nuevo.sigma,
                gano=se_quedo and puesto == 1,
            )


def _sin_cambio(cuenta: Clasificacion, participacion: Participacion) -> None:
    """Quien se quedó en una partida anulada: no gana ni pierde nada. Solo queda anotado que
    su rango no cambió."""
    if cuenta.jugadas_de_clasificacion >= ligas.PARTIDAS_DE_CLASIFICACION:
        rango = ligas.Rango(cuenta.indice_de_liga, cuenta.lp)
        participacion.rango_antes = participacion.rango_despues = rango.codigo
        participacion.lp_antes = participacion.lp_despues = rango.lp
        participacion.cambio = 0
        participacion.save()


def _actualizar(
    cuenta: Clasificacion,
    participacion: Participacion,
    jugadores: int,
    promedio: float,
    mu: float,
    sigma: float,
    gano: bool,
) -> None:
    clasificada_antes = cuenta.jugadas_de_clasificacion >= ligas.PARTIDAS_DE_CLASIFICACION
    antes = ligas.Rango(cuenta.indice_de_liga, cuenta.lp)
    mmr_antes = ligas.mmr_de(cuenta.mu)

    cuenta.mu, cuenta.sigma = mu, sigma
    cuenta.partidas += 1
    if gano:
        cuenta.victorias += 1

    if clasificada_antes:
        delta = ligas.lp_de_la_partida(jugadores, promedio, mmr_antes, antes.indice)
        cambio = ligas.aplicar(antes, cuenta.colchon, delta)
        cuenta.indice_de_liga, cuenta.lp, cuenta.colchon = cambio.rango.indice, cambio.rango.lp, cambio.colchon
        participacion.rango_antes, participacion.lp_antes = antes.codigo, antes.lp
        participacion.rango_despues, participacion.lp_despues = cambio.rango.codigo, cambio.rango.lp
        participacion.cambio = cambio.aplicado
        participacion.proteccion = cambio.proteccion or ''
        participacion.movimiento = cambio.movimiento or ''
    else:
        cuenta.jugadas_de_clasificacion += 1
        if cuenta.jugadas_de_clasificacion == ligas.PARTIDAS_DE_CLASIFICACION:
            nuevo = ligas.Rango(ligas.indice_para(ligas.mmr_de(mu)), 0)
            cuenta.indice_de_liga, cuenta.lp, cuenta.colchon = nuevo.indice, 0, 0
            participacion.rango_despues, participacion.lp_despues = nuevo.codigo, 0

    cuenta.mejor_indice = max(cuenta.mejor_indice, cuenta.indice_de_liga if cuenta.jugadas_de_clasificacion >= ligas.PARTIDAS_DE_CLASIFICACION else 0)
    cuenta.save()
    participacion.save()
