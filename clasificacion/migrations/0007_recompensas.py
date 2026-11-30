from django.db import migrations, models


def nadie_ve_un_resumen_viejo(apps, schema_editor):
    """Las temporadas que ya cerraron no se van a "estrenar": su resumen queda como visto."""
    Foto = apps.get_model('clasificacion', 'TemporadaJugada')
    Foto.objects.update(resumen_visto=True)


class Migration(migrations.Migration):

    dependencies = [
        ('clasificacion', '0006_temporadas_con_fecha'),
    ]

    operations = [
        migrations.AddField(
            model_name='temporadajugada',
            name='resumen_visto',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(nadie_ve_un_resumen_viejo, migrations.RunPython.noop),
    ]
