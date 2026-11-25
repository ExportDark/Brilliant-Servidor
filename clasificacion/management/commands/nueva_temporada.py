"""Cierra la temporada actual y abre la siguiente.

Guarda cómo quedó cada cuenta (aparece en su perfil como "Temporadas pasadas") y reinicia los
rangos a medias: cada uno vuelve a jugar sus 5 partidas de clasificación. Se puede correr con
el servidor encendido.
"""

from django.core.management.base import BaseCommand

from clasificacion.models import Clasificacion
from clasificacion.temporadas import nueva_temporada, temporada_actual


class Command(BaseCommand):
    help = 'Cierra la temporada actual y abre la siguiente (reinicio suave de los rangos).'

    def handle(self, *args, **opciones):
        anterior = temporada_actual().numero
        cuentas = Clasificacion.objects.count()
        nueva = nueva_temporada()
        self.stdout.write(
            f'Terminó la temporada {anterior} ({cuentas} cuentas guardadas). Empezó la temporada {nueva.numero}.'
        )
