"""Pone, cambia o quita la fecha en que termina la temporada actual.

    manage.py fin_de_temporada                 dice cuándo termina (o que no tiene fecha)
    manage.py fin_de_temporada 2027-01-31      termina al final de ese día (hora de esta máquina)
    manage.py fin_de_temporada 2027-01-31T20:00
    manage.py fin_de_temporada --sin-fecha     la deja abierta

Cuando llega la fecha, la primera petición al servidor cierra la temporada y abre la siguiente
(sin fecha), con el reinicio suave de siempre. No hace falta correr nada ni dejar nada programado.
"""

from django.core.management.base import BaseCommand, CommandError

from clasificacion.temporadas import cuando_termina, dias_que_faltan, fijar_fin, leer_fecha, temporada_actual


class Command(BaseCommand):
    help = 'Pone, cambia o quita la fecha en que termina la temporada actual.'

    def add_arguments(self, parser):
        parser.add_argument('fecha', nargs='?', help='AAAA-MM-DD o AAAA-MM-DDTHH:MM.')
        parser.add_argument('--sin-fecha', action='store_true', help='Quita la fecha: la temporada sigue abierta.')

    def handle(self, *args, **opciones):
        if opciones['fecha'] and opciones['sin_fecha']:
            raise CommandError('Pon una fecha o --sin-fecha, no las dos.')
        if opciones['sin_fecha']:
            fijar_fin(None)
        elif opciones['fecha']:
            try:
                fijar_fin(leer_fecha(opciones['fecha']))
            except ValueError as error:
                raise CommandError(str(error)) from None
        actual = temporada_actual()
        if actual.termina_el is None:
            self.stdout.write(f'Temporada {actual.numero}: sin fecha de fin.')
            return
        dias = dias_que_faltan(actual)
        cuando = actual.termina_el.astimezone()
        self.stdout.write(f'Temporada {actual.numero}: termina el {cuando:%d/%m/%Y %H:%M} ({cuando_termina(dias)}).')
