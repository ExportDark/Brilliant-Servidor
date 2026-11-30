"""Lo que el servidor recuerda de las partidas: cuáles se jugaron y cómo le fue a cada uno.

Solo cuentan las partidas de las salas del servidor (en línea): lo que corre en el celular
no se puede comprobar. Una partida se guarda cuando termina (ver `guardado.py`).
"""

from django.conf import settings
from django.db import models


class Temporada(models.Model):
    """Un periodo de la clasificación. Se cierra a mano (`manage.py nueva_temporada`) o sola, en
    la primera petición después de `termina_el` (que se pone con `manage.py fin_de_temporada`):
    se guarda cómo quedó cada cuenta y los rangos se reinician a medias. La actual es la que no
    tiene `termino`. Sin `termina_el`, la temporada sigue abierta hasta que alguien la cierre."""

    numero = models.PositiveIntegerField(unique=True)
    empezo = models.DateTimeField()
    # Cuándo termina, si se puso una fecha.
    termina_el = models.DateTimeField(null=True, blank=True)
    termino = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-numero']


class PartidaClasificatoria(models.Model):
    # Todas las partidas pertenecen a una temporada (la actual cuando se guardaron).
    temporada = models.ForeignKey(Temporada, null=True, on_delete=models.PROTECT, related_name='partidas')
    codigo = models.CharField(max_length=12)
    # Terminó por abandono antes de la ronda 3: a los que se quedaron no se les toca nada.
    anulada = models.BooleanField(default=False)
    nivel = models.PositiveSmallIntegerField()
    jugadores = models.PositiveSmallIntegerField()
    motivo = models.CharField(max_length=32)
    terminada = models.DateTimeField(db_index=True)

    class Meta:
        ordering = ['-terminada', '-id']


class Participacion(models.Model):
    """Cómo le fue a un jugador en una partida. Si se borra su cuenta, `usuario` queda
    vacío pero `nombre` se queda: los demás conservan su historial y ahí se ve "Cuenta
    borrada"."""

    partida = models.ForeignKey(PartidaClasificatoria, on_delete=models.CASCADE, related_name='participaciones')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name='participaciones',
    )
    nombre = models.CharField(max_length=150)
    puesto = models.PositiveSmallIntegerField()
    puntos = models.IntegerField()
    primeros = models.PositiveSmallIntegerField()
    estado = models.CharField(max_length=16)
    # El rango antes y después de la partida, y cuánto cambió (los llena el rating).
    rango_antes = models.CharField(max_length=32, blank=True, default='')
    lp_antes = models.IntegerField(null=True)
    rango_despues = models.CharField(max_length=32, blank=True, default='')
    lp_despues = models.IntegerField(null=True)
    # Cuántos LP se movieron de verdad (con el colchón o el suelo, menos que lo que tocaba).
    cambio = models.IntegerField(null=True)
    # Qué frenó la pérdida: 'colchon', 'suelo' o vacío.
    proteccion = models.CharField(max_length=8, blank=True, default='')
    # 'sube', 'baja' o vacío.
    movimiento = models.CharField(max_length=4, blank=True, default='')

    class Meta:
        ordering = ['puesto', 'id']


class Clasificacion(models.Model):
    """El rating y el rango de una cuenta. Se crea con la primera partida clasificatoria y
    se borra con la cuenta.

    `mu` y `sigma` son el rating de OpenSkill (la habilidad y cuánto se duda de ella); de
    ahí sale el MMR oculto. `indice_de_liga` y `lp` son lo que se ve (ver `ligas.py`), y no
    significan nada hasta terminar las partidas de clasificación."""

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='clasificacion')
    mu = models.FloatField(default=25.0)
    sigma = models.FloatField(default=25.0 / 3)
    indice_de_liga = models.PositiveSmallIntegerField(default=0)
    lp = models.IntegerField(default=0)
    partidas = models.PositiveIntegerField(default=0)
    victorias = models.PositiveIntegerField(default=0)
    # Cuántas de las partidas de clasificación jugó (de 5).
    jugadas_de_clasificacion = models.PositiveSmallIntegerField(default=0)
    # Cuántas partidas le quedan sin poder bajar de división, después de subir.
    colchon = models.PositiveSmallIntegerField(default=0)
    mejor_indice = models.PositiveSmallIntegerField(default=0)
    actualizada = models.DateTimeField(auto_now=True)


class TemporadaJugada(models.Model):
    """Cómo quedó una cuenta al cerrar una temporada. Se borra con la cuenta."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='temporadas_jugadas')
    temporada = models.ForeignKey(Temporada, on_delete=models.CASCADE, related_name='jugadas')
    clasificado = models.BooleanField()
    indice_de_liga = models.PositiveSmallIntegerField()
    lp = models.IntegerField()
    retador = models.BooleanField(default=False)
    partidas = models.PositiveIntegerField()
    victorias = models.PositiveIntegerField()
    mejor_indice = models.PositiveSmallIntegerField()
    # El puesto con que terminó la temporada (solo si se clasificó).
    puesto_final = models.PositiveIntegerField(null=True, blank=True)
    # Si ya vio el resumen de fin de temporada (la app lo muestra una sola vez).
    resumen_visto = models.BooleanField(default=False)

    class Meta:
        ordering = ['-temporada__numero']
        constraints = [models.UniqueConstraint(fields=['usuario', 'temporada'], name='una_foto_por_temporada')]
