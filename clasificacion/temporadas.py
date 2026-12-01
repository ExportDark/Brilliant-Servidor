"""Las temporadas: la actual, y cerrar una para abrir la siguiente.

Al cerrar una temporada se guarda cómo quedó cada cuenta (`TemporadaJugada`, con el puesto con
que terminó) y se reinicia el rango a medias, como el LoL: la habilidad (`mu`) se acerca a la
mitad y la duda (`sigma`) vuelve a subir, así que las 5 partidas de clasificación ubican a cada
uno cerca de donde estaba, y un poco más abajo si estaba muy arriba.

Una temporada con fecha de fin (`fin_de_temporada`) se cierra sola: nadie corre nada, la
primera petición después de esa fecha la cierra (`temporada_actual`). Sin fecha, sigue abierta
hasta que alguien corra `nueva_temporada`.
"""

import threading
from datetime import datetime

from django.db import transaction
from django.utils import timezone

from . import ligas
from .models import Clasificacion, Temporada, TemporadaJugada

# Cuánto se conserva de la habilidad al reiniciar: 0,5 es la mitad del camino a 25.
CONSERVA_DE_LA_HABILIDAD = 0.5
# La duda mínima al empezar una temporada: lo bastante alta para que se mueva rápido.
SIGMA_MINIMA = 5.0

# Solo uno cierra a la vez dentro de este proceso (el servidor corre en uno solo). Si dos
# pedidos ven la temporada vencida a la vez, el segundo se encuentra la nueva ya abierta.
_candado = threading.Lock()


def temporada_actual() -> Temporada:
    """La temporada en curso. Si venció su fecha de fin, la cierra y devuelve la nueva; si
    nunca hubo ninguna (base nueva), abre la primera."""
    actual = Temporada.objects.filter(termino__isnull=True).order_by('-numero').first()
    if actual is None:
        ultimo = Temporada.objects.order_by('-numero').first()
        return Temporada.objects.create(numero=1 if ultimo is None else ultimo.numero + 1, empezo=timezone.now())
    if actual.termina_el is not None and actual.termina_el <= timezone.now():
        return _cerrar(actual, actual.termina_el)
    return actual


def nueva_temporada(termina_la_nueva: datetime | None = None) -> Temporada:
    """Cierra la actual ahora y abre la siguiente, todo o nada. Devuelve la nueva, que
    termina en [termina_la_nueva] si se da una fecha."""
    return _cerrar(temporada_actual(), timezone.now(), termina_la_nueva)


def fijar_fin(fecha: datetime | None) -> Temporada:
    """Pone (o quita, con `None`) la fecha en que termina la temporada actual."""
    actual = temporada_actual()
    if fecha is not None:
        if fecha <= timezone.now():
            raise ValueError('Esa fecha ya pasó.')
        if fecha <= actual.empezo:
            raise ValueError('La temporada no puede terminar antes de empezar.')
    actual.termina_el = fecha
    actual.save(update_fields=['termina_el'])
    return actual


def leer_fecha(texto: str) -> datetime:
    """Una fecha de las que escribe quien administra: `2027-01-31` es el final de ese día, a la
    hora de la máquina; con hora (`2027-01-31T20:00`) es esa hora, y con zona
    (`2027-01-31T20:00:00+00:00`) la de esa zona."""
    texto = texto.strip()
    try:
        solo_fecha = len(texto) == 10
        if solo_fecha:
            fecha = datetime.strptime(texto, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
        else:
            fecha = datetime.fromisoformat(texto)
    except ValueError:
        raise ValueError(f'No entiendo la fecha «{texto}». Usa AAAA-MM-DD o AAAA-MM-DDTHH:MM.') from None
    return fecha if fecha.tzinfo else fecha.astimezone()


def _cerrar(actual: Temporada, cuando: datetime, termina_la_nueva: datetime | None = None) -> Temporada:
    """Cierra [actual] con fecha [cuando] y abre la siguiente. Solo la cierra quien gane el
    `UPDATE` condicional; los demás se encuentran la nueva ya abierta.

    `termino` y el `empezo` de la siguiente son la fecha de cierre, no la hora de la petición que
    la cerró: así el resultado no depende de quién llegó primero después de la fecha."""
    from .presentacion import retadores_de_hoy

    with _candado, transaction.atomic():
        # Lo primero es escribir (sin leer antes): así SQLite toma el cerrojo de escritura ya.
        cerradas = Temporada.objects.filter(pk=actual.pk, termino__isnull=True).update(termino=cuando)
        if cerradas == 0:
            abierta = Temporada.objects.filter(termino__isnull=True).order_by('-numero').first()
            return abierta if abierta is not None else temporada_actual()
        retadores = retadores_de_hoy()
        cuentas = list(Clasificacion.objects.select_for_update().select_related('usuario'))
        clasificadas = [c for c in cuentas if c.jugadas_de_clasificacion >= ligas.PARTIDAS_DE_CLASIFICACION]
        clasificadas.sort(
            key=lambda c: (c.usuario_id not in retadores, -c.indice_de_liga, -c.lp, -c.mu, c.usuario.get_username()),
        )
        puestos = {c.pk: puesto for puesto, c in enumerate(clasificadas, start=1)}
        TemporadaJugada.objects.bulk_create(
            TemporadaJugada(
                usuario_id=cuenta.usuario_id,
                temporada=actual,
                clasificado=cuenta.pk in puestos,
                indice_de_liga=cuenta.indice_de_liga,
                lp=cuenta.lp,
                retador=cuenta.usuario_id in retadores,
                partidas=cuenta.partidas,
                victorias=cuenta.victorias,
                mejor_indice=cuenta.mejor_indice,
                puesto_final=puestos.get(cuenta.pk),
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
        return Temporada.objects.create(numero=actual.numero + 1, empezo=cuando, termina_el=termina_la_nueva)


def dias_que_faltan(temporada: Temporada, ahora: datetime | None = None) -> int | None:
    """Cuántos días de calendario faltan para que termine [temporada], en la hora de esta máquina
    (como `leer_fecha`): 0 si termina hoy (o ya pasó), 1 si mañana. `None` si no tiene fecha."""
    if temporada.termina_el is None:
        return None
    ahora = ahora or timezone.now()
    return max(0, (temporada.termina_el.astimezone().date() - ahora.astimezone().date()).days)


def cuando_termina(dias: int) -> str:
    """"termina hoy", "termina mañana" o "termina en N días"."""
    if dias <= 0:
        return 'termina hoy'
    if dias == 1:
        return 'termina mañana'
    return f'termina en {dias} días'
