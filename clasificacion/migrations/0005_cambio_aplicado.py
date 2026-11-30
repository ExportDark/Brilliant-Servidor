from django.db import migrations, models

_LIGAS = ('bronce', 'plata', 'oro', 'platino', 'diamante')
_DIVISIONES = 5
_MAESTRO = len(_LIGAS) * _DIVISIONES


def _indice(codigo):
    # Una copia de `ligas.indice_de`: una migración no debe depender del código de hoy.
    if codigo == 'maestro':
        return _MAESTRO
    liga, _, division = codigo.partition('-')
    return _LIGAS.index(liga) * _DIVISIONES + (_DIVISIONES - int(division))


def arreglar_el_historial(apps, schema_editor):
    """Hasta ahora `cambio` guardaba lo que tocaba, no lo que se aplicó: con el colchón o en
    Bronce V el rango se quedaba en 0 LP pero el cambio decía, por ejemplo, −12. Se corrige, y
    se anota qué lo frenó y si la partida subió o bajó de división."""
    Participacion = apps.get_model('clasificacion', 'Participacion')
    for p in Participacion.objects.exclude(rango_antes='').exclude(rango_despues='').iterator():
        antes, despues = _indice(p.rango_antes), _indice(p.rango_despues)
        cambios = {}
        if despues > antes:
            cambios['movimiento'] = 'sube'
        elif despues < antes:
            cambios['movimiento'] = 'baja'
        elif p.cambio is not None and p.lp_antes is not None and p.lp_despues == 0 and p.lp_antes + p.cambio < 0:
            cambios['cambio'] = -p.lp_antes
            cambios['proteccion'] = 'suelo' if antes == 0 else 'colchon'
        if cambios:
            for campo, valor in cambios.items():
                setattr(p, campo, valor)
            p.save(update_fields=list(cambios))


class Migration(migrations.Migration):

    dependencies = [
        ('clasificacion', '0004_partidas_anuladas'),
    ]

    operations = [
        migrations.AddField(
            model_name='participacion',
            name='proteccion',
            field=models.CharField(blank=True, default='', max_length=8),
        ),
        migrations.AddField(
            model_name='participacion',
            name='movimiento',
            field=models.CharField(blank=True, default='', max_length=4),
        ),
        migrations.RunPython(arreglar_el_historial, migrations.RunPython.noop),
    ]
