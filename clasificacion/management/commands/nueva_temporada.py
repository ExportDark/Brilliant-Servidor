"""Cierra la temporada actual y abre la siguiente.

Guarda cómo quedó cada cuenta (aparece en su perfil como "Temporadas pasadas", con su puesto y su
insignia) y reinicia los rangos a medias: cada uno vuelve a jugar sus 5 partidas de
clasificación. Se puede correr con el servidor encendido.

`--termina FECHA` le pone fecha de fin a la temporada que empieza (`2027-01-31`, o con hora:
`2027-01-31T20:00`); si no, queda abierta. También se puede poner o cambiar después con
`manage.py fin_de_temporada`.
"""

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from clasificacion.models import Clasificacion
from clasificacion.temporadas import leer_fecha, nueva_temporada, temporada_actual


class Command(BaseCommand):
    help = 'Cierra la temporada actual y abre la siguiente (reinicio suave de los rangos).'

    def add_arguments(self, parser):
        parser.add_argument('--termina', metavar='FECHA', help='Cuándo termina la temporada nueva (AAAA-MM-DD).')

    def handle(self, *args, **opciones):
        termina = None
        if opciones['termina']:
            try:
                termina = leer_fecha(opciones['termina'])
            except ValueError as error:
                raise CommandError(str(error)) from None
            if termina <= timezone.now():
                raise CommandError('Esa fecha ya pasó.')
        anterior = temporada_actual().numero
        cuentas = Clasificacion.objects.count()
        nueva = nueva_temporada(termina)
        self.stdout.write(
            f'Terminó la temporada {anterior} ({cuentas} cuentas guardadas). Empezó la temporada {nueva.numero}.'
        )
        if termina is not None:
            self.stdout.write(f'Termina el {termina.astimezone():%d/%m/%Y %H:%M}.')
