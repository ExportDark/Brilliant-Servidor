"""Los amigos: una solicitud que, al aceptarse, es una amistad. Hay una sola fila por par de
cuentas, en cualquier sentido (`de` es quien la mandó). Se borra con cualquiera de las dos
cuentas."""

from django.conf import settings
from django.db import models


class Amistad(models.Model):
    de = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='amistades_enviadas')
    para = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='amistades_recibidas')
    aceptada = models.BooleanField(default=False)
    creada = models.DateTimeField(auto_now_add=True)
    aceptada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-creada']
        constraints = [models.UniqueConstraint(fields=['de', 'para'], name='una_amistad_por_par')]
