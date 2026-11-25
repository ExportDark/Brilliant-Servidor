"""Lo que el servidor recuerda de las partidas: cuáles se jugaron y cómo le fue a cada uno.

Solo cuentan las partidas de las salas del servidor (en línea): lo que corre en el celular
no se puede comprobar. Una partida se guarda cuando termina (ver `guardado.py`).
"""

from django.conf import settings
from django.db import models


class PartidaClasificatoria(models.Model):
    codigo = models.CharField(max_length=12)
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
    cambio = models.IntegerField(null=True)

    class Meta:
        ordering = ['puesto', 'id']
