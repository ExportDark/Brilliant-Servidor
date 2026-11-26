"""Las temporadas: la actual, y cerrar una para abrir la siguiente.

Al cerrar una temporada se guarda cómo quedó cada cuenta (`TemporadaJugada`) y se reinicia
el rango a medias, como el LoL: la habilidad (`mu`) se acerca a la mitad y la duda
(`sigma`) vuelve a subir, así que las 5 partidas de clasificación ubican a cada uno cerca de
donde estaba, y un poco más abajo si estaba muy arriba.
"""

from django.db import transaction
from django.utils import timezone

from . import ligas
from .models import Clasificacion, Temporada, TemporadaJugada

# Cuánto se conserva de la habilidad al reiniciar: 0,5 es la mitad del camino a 25.
CONSERVA_DE_LA_HABILIDAD = 0.5
# La duda mínima al empezar una temporada: lo bastante alta para que se mueva rápido.
SIGMA_MINIMA = 5.0


def temporada_actual() -> Temporada:
    """La temporada en curso; si nunca hubo ninguna (base nueva), abre la primera."""
    actual = Temporada.objects.filter(termino__isnull=True).order_by('-numero').first()
    if actual is None:
        ultimo = Temporada.objects.order_by('-numero').first()
        actual = Temporada.objects.create(numero=1 if ultimo is None else ultimo.numero + 1, empezo=timezone.now())
    return actual


def nueva_temporada() -> Temporada:
    """Cierra la actual y abre la siguiente, todo o nada. Devuelve la nueva."""
    from .presentacion import retadores_de_hoy

    with transaction.atomic():
        actual = temporada_actual()
        ahora = timezone.now()
        retadores = retadores_de_hoy()
        cuentas = list(Clasificacion.objects.select_for_update())
        TemporadaJugada.objects.bulk_create(
            TemporadaJugada(
                usuario_id=cuenta.usuario_id,
                temporada=actual,
                clasificado=cuenta.jugadas_de_clasificacion >= ligas.PARTIDAS_DE_CLASIFICACION,
                indice_de_liga=cuenta.indice_de_liga,
                lp=cuenta.lp,
                retador=cuenta.usuario_id in retadores,
                partidas=cuenta.partidas,
                victorias=cuenta.victorias,
                mejor_indice=cuenta.mejor_indice,
            )
            # Solo de quien jugó en la temporada: si no, su perfil se llenaría de "Sin clasificar"
            # de temporadas en las que ni estuvo. El reinicio, en cambio, es para todos.
            for cuenta in cuentas
            if cuenta.partidas > 0
        )
        for cuenta in cuentas:
            cuenta.mu = 25 + (cuenta.mu - 25) * CONSERVA_DE_LA_HABILIDAD
            cuenta.sigma = max(cuenta.sigma, SIGMA_MINIMA)
            cuenta.indice_de_liga = cuenta.lp = cuenta.colchon = cuenta.mejor_indice = 0
            cuenta.partidas = cuenta.victorias = cuenta.jugadas_de_clasificacion = 0
        Clasificacion.objects.bulk_update(
            cuentas,
            ['mu', 'sigma', 'indice_de_liga', 'lp', 'colchon', 'mejor_indice', 'partidas', 'victorias', 'jugadas_de_clasificacion'],
        )
        actual.termino = ahora
        actual.save(update_fields=['termino'])
        return Temporada.objects.create(numero=actual.numero + 1, empezo=ahora)
