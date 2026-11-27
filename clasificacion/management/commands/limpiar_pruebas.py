"""Borra de la clasificación lo que dejaron las cuentas de prueba (`prueba_*`).

Las pruebas que juegan contra el servidor de verdad (`tool/probar_todo.sh`) usan cuentas
`prueba_...`: si el servidor es el de uso diario, sus partidas ensucian la tabla. Esto borra
el rating, las partidas, las temporadas y las amistades de esas cuentas; no toca las cuentas ni a nadie más.
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q

from amigos.models import Amistad
from clasificacion.models import Clasificacion, Participacion, PartidaClasificatoria, TemporadaJugada

PREFIJO = 'prueba_'


class Command(BaseCommand):
    help = 'Borra la clasificación de las cuentas de prueba (prueba_*).'

    def handle(self, *args, **opciones):
        with transaction.atomic():
            ratings, _ = Clasificacion.objects.filter(usuario__username__startswith=PREFIJO).delete()
            fotos, _ = TemporadaJugada.objects.filter(usuario__username__startswith=PREFIJO).delete()
            participaciones, _ = Participacion.objects.filter(nombre__startswith=PREFIJO).delete()
            partidas, _ = PartidaClasificatoria.objects.filter(participaciones__isnull=True).delete()
            Amistad.objects.filter(Q(de__username__startswith=PREFIJO) | Q(para__username__startswith=PREFIJO)).delete()
        self.stdout.write(
            f'Se borraron {ratings} cuentas con rating, {participaciones} participaciones y {partidas} partidas '
            f'de las cuentas de prueba.'
        )
