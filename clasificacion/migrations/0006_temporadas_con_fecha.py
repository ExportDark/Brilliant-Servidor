from django.db import migrations, models


def poner_el_puesto_final(apps, schema_editor):
    """Las temporadas que ya cerraron no guardaron el puesto con que terminó cada cuenta. Se
    calcula con lo que sí se guardó: Retador primero, y después la división, los LP y el nombre.
    (El rating oculto no se guardó, así que un empate exacto puede salir en otro orden.)"""
    Foto = apps.get_model('clasificacion', 'TemporadaJugada')
    Temporada = apps.get_model('clasificacion', 'Temporada')
    for temporada in Temporada.objects.filter(termino__isnull=False):
        fotos = list(Foto.objects.filter(temporada=temporada, clasificado=True).select_related('usuario'))
        fotos.sort(key=lambda f: (not f.retador, -f.indice_de_liga, -f.lp, f.usuario.username))
        for puesto, foto in enumerate(fotos, start=1):
            foto.puesto_final = puesto
        Foto.objects.bulk_update(fotos, ['puesto_final'])


class Migration(migrations.Migration):

    dependencies = [
        ('clasificacion', '0005_cambio_aplicado'),
    ]

    operations = [
        migrations.AddField(
            model_name='temporada',
            name='termina_el',
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='temporadajugada',
            name='puesto_final',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.RunPython(poner_el_puesto_final, migrations.RunPython.noop),
    ]
