"""Las temporadas con fecha de fin: se cierran solas en la primera petición después de la fecha."""

from datetime import datetime, timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from amigos.models import Amistad
from amigos.servicio import lista_de
from clasificacion import ligas
from clasificacion.models import Clasificacion, Temporada, TemporadaJugada
from clasificacion.temporadas import (
    _cerrar,
    cuando_termina,
    dias_que_faltan,
    fijar_fin,
    leer_fecha,
    nueva_temporada,
    temporada_actual,
)

from .ayudantes import clasificada, cuenta, partida
from .conftest import cliente_de

pytestmark = pytest.mark.django_db

MAESTRO = ligas.INDICE_DE_MAESTRO


def _vencida(dias: int = 1):
    """La temporada actual con su fecha de fin ya pasada (como si nadie hubiera preguntado)."""
    temporada = temporada_actual()
    Temporada.objects.filter(pk=temporada.pk).update(termina_el=timezone.now() - timedelta(days=dias))
    return Temporada.objects.get(pk=temporada.pk)


def test_una_temporada_sin_fecha_sigue_abierta_para_siempre():
    clasificada('ana', 12, 40)

    assert temporada_actual().numero == 1
    assert cliente_de('ana').get('/clasificacion/').data['temporada']['termina'] is None
    assert Temporada.objects.count() == 1


def test_con_la_fecha_pasada_la_primera_peticion_cierra_y_abre_la_siguiente_con_la_fecha_planeada():
    clasificada('ana', 12, 40, partidas=20, victorias=9)
    vencida = _vencida(3)

    datos = cliente_de('ana').get('/clasificacion/').data

    assert datos['temporada']['numero'] == 2 and datos['temporada']['termina'] is None
    primera = Temporada.objects.get(numero=1)
    assert primera.termino == vencida.termina_el, 'termina en la fecha planeada, no cuando alguien preguntó'
    nueva = Temporada.objects.get(numero=2)
    assert nueva.empezo == vencida.termina_el and nueva.termino is None
    foto = TemporadaJugada.objects.get(usuario__username='ana', temporada=primera)
    assert (foto.indice_de_liga, foto.lp, foto.partidas) == (12, 40, 20)
    ana = Clasificacion.objects.get(usuario__username='ana')
    assert (ana.indice_de_liga, ana.jugadas_de_clasificacion, ana.partidas) == (0, 0, 0), 'rangos reiniciados'


def test_varias_peticiones_despues_de_la_fecha_crean_una_sola_temporada():
    clasificada('ana', 12, 40, partidas=3)
    _vencida()

    for _ in range(3):
        cliente_de('ana').get('/clasificacion/yo/')

    assert list(Temporada.objects.order_by('numero').values_list('numero', flat=True)) == [1, 2]
    assert TemporadaJugada.objects.filter(usuario__username='ana').count() == 1


def test_cerrar_dos_veces_la_misma_temporada_no_abre_otra():
    clasificada('ana', 12, 40, partidas=3)
    vieja = temporada_actual()

    primera = _cerrar(vieja, timezone.now())
    segunda = _cerrar(vieja, timezone.now())

    assert primera.numero == segunda.numero == 2
    assert Temporada.objects.count() == 2 and TemporadaJugada.objects.count() == 1


def test_la_partida_que_termina_despues_de_la_fecha_cuenta_en_la_temporada_nueva_como_la_primera_de_clasificacion():
    clasificada('ana', 12, 40, partidas=10, jugadas_de_clasificacion=5)
    clasificada('beto', 12, 40, partidas=10)
    _vencida()

    guardada = partida(('ana', 1), ('beto', 2))

    assert guardada.temporada.numero == 2
    ana = Clasificacion.objects.get(usuario__username='ana')
    assert (ana.jugadas_de_clasificacion, ana.partidas) == (1, 1)
    assert TemporadaJugada.objects.get(usuario__username='ana').partidas == 10, 'las 10 quedaron en la foto'


def test_buscar_partida_usa_el_mmr_ya_reiniciado_si_la_temporada_vencio():
    clasificada('ana', 20, 0, mu=40.0)
    _vencida()

    assert cliente_de('ana').post('/cola/', format='json').status_code == 200

    assert Clasificacion.objects.get(usuario__username='ana').mu == pytest.approx(32.5)


def test_la_lista_de_amigos_ya_muestra_los_rangos_reiniciados():
    ana, beto = cuenta('ana'), cuenta('beto')
    clasificada('beto', 12, 40, partidas=3)
    Amistad.objects.create(de=ana, para=beto, aceptada=True)
    _vencida()

    amigos = lista_de(ana, lambda nombres: {})['amigos']

    assert amigos[0]['usuario'] == 'beto' and amigos[0]['rango']['clasificado'] is False


def test_el_puesto_final_es_el_de_la_tabla_con_los_retador_primero():
    for usuario, indice, lp in [('a', MAESTRO, 300), ('b', MAESTRO, 200), ('c', MAESTRO, 150), ('d', MAESTRO, 120),
                                ('e', 12, 40), ('f', 12, 60)]:
        clasificada(usuario, indice, lp, partidas=5)
    partida(('g', 1), ('h', 2))  # siguen clasificándose: sin puesto

    nueva_temporada()

    puestos = dict(TemporadaJugada.objects.values_list('usuario__username', 'puesto_final'))
    assert [puestos[u] for u in 'abcdfe'] == [1, 2, 3, 4, 5, 6]
    assert puestos['g'] is None and puestos['h'] is None


def test_la_temporada_nueva_empieza_sin_fecha_o_con_la_que_se_le_da():
    assert nueva_temporada().termina_el is None
    fecha = timezone.now() + timedelta(days=30)

    assert nueva_temporada(fecha).termina_el == fecha


def test_fijar_fin_pone_cambia_y_quita_la_fecha_y_no_acepta_fechas_malas():
    en_un_mes = timezone.now() + timedelta(days=30)
    assert fijar_fin(en_un_mes).termina_el == en_un_mes
    en_dos = timezone.now() + timedelta(days=60)
    assert fijar_fin(en_dos).termina_el == en_dos
    assert fijar_fin(None).termina_el is None

    with pytest.raises(ValueError, match='ya pasó'):
        fijar_fin(timezone.now() - timedelta(hours=1))
    assert temporada_actual().termina_el is None


def test_leer_fecha_entiende_el_dia_la_hora_y_la_zona():
    dia = leer_fecha('2027-01-31')
    assert (dia.year, dia.month, dia.day, dia.hour, dia.minute) == (2027, 1, 31, 23, 59) and dia.tzinfo
    hora = leer_fecha('2027-01-31T20:00')
    assert (hora.hour, hora.minute) == (20, 0) and hora.tzinfo
    con_zona = leer_fecha('2027-01-31T20:00:00+00:00')
    assert con_zona.utcoffset() == timedelta(0) and con_zona.hour == 20
    for mala in ['mañana', '31/01/2027', '2027-13-01']:
        with pytest.raises(ValueError, match='No entiendo'):
            leer_fecha(mala)


def test_el_comando_fin_de_temporada_dice_el_estado_pone_cambia_y_quita(capsys):
    call_command('fin_de_temporada')
    assert 'sin fecha' in capsys.readouterr().out

    futura = (timezone.now() + timedelta(days=40)).astimezone().strftime('%Y-%m-%d')
    call_command('fin_de_temporada', futura)
    salida = capsys.readouterr().out
    assert 'Temporada 1: termina el' in salida and 'días' in salida
    assert temporada_actual().termina_el is not None

    call_command('fin_de_temporada', '--sin-fecha')
    assert 'sin fecha' in capsys.readouterr().out and temporada_actual().termina_el is None


def test_los_dias_que_faltan_son_de_calendario_en_la_hora_de_la_maquina():
    temporada = Temporada(numero=9, empezo=timezone.now(), termina_el=leer_fecha('2027-01-31'))

    def a_las(texto):
        return datetime.fromisoformat(texto).astimezone()

    # El último día, a cualquier hora, termina hoy (antes decía "mañana" hasta la última hora).
    assert dias_que_faltan(temporada, a_las('2027-01-31T00:01')) == 0
    assert dias_que_faltan(temporada, a_las('2027-01-31T10:00')) == 0
    assert dias_que_faltan(temporada, a_las('2027-01-30T10:00')) == 1
    assert dias_que_faltan(temporada, a_las('2027-01-30T23:59')) == 1
    assert dias_que_faltan(temporada, a_las('2027-01-01T12:00')) == 30
    assert dias_que_faltan(temporada, a_las('2027-02-05T12:00')) == 0, 'si ya pasó, 0'
    assert dias_que_faltan(Temporada(numero=9, empezo=timezone.now())) is None
    assert [cuando_termina(d) for d in (0, 1, 2)] == ['termina hoy', 'termina mañana', 'termina en 2 días']


def test_el_comando_dice_termina_manana_sin_errores_de_plural(capsys):
    manana = (timezone.now() + timedelta(days=1)).astimezone().strftime('%Y-%m-%d')
    call_command('fin_de_temporada', manana)

    salida = capsys.readouterr().out
    assert '(termina mañana)' in salida and 'días' not in salida


def test_el_comando_fin_de_temporada_no_acepta_una_fecha_pasada_ni_mala_ni_las_dos_cosas():
    for argumentos in [('2020-01-01',), ('mañana',), ('2099-01-01', '--sin-fecha')]:
        with pytest.raises(CommandError):
            call_command('fin_de_temporada', *argumentos)
    assert temporada_actual().termina_el is None


def test_el_comando_nueva_temporada_acepta_cuando_termina_la_nueva(capsys):
    call_command('nueva_temporada', '--termina', '2099-12-31')

    salida = capsys.readouterr().out
    assert 'Empezó la temporada 2' in salida and 'Termina el 31/12/2099' in salida
    assert temporada_actual().termina_el.astimezone().year == 2099
    with pytest.raises(CommandError):
        call_command('nueva_temporada', '--termina', '2020-01-01')
    assert Temporada.objects.count() == 2, 'una fecha mala no cierra nada'


def test_la_api_dice_cuando_termina_la_temporada():
    en_un_mes = timezone.now() + timedelta(days=30)
    fijar_fin(en_un_mes)

    assert cliente_de('ana').get('/clasificacion/').data['temporada']['termina'] == en_un_mes.isoformat()


@pytest.mark.django_db(transaction=True)
def test_la_migracion_0006_calcula_el_puesto_final_de_las_temporadas_ya_cerradas():
    def migrar(destino):
        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate([('clasificacion', destino)])
        return ejecutor.loader.project_state([('clasificacion', destino)]).apps

    antes = migrar('0005_cambio_aplicado')
    try:
        Usuario = get_user_model()
        Temp = antes.get_model('clasificacion', 'Temporada')
        Foto = antes.get_model('clasificacion', 'TemporadaJugada')
        temporada = Temp.objects.get_or_create(numero=1, defaults={'empezo': timezone.now()})[0]
        temporada.termino = timezone.now()
        temporada.save()
        usuarios = {n: Usuario.objects.create(username=n) for n in 'abcd'}

        def foto(nombre, indice, lp, clasificado=True, retador=False):
            Foto.objects.create(
                usuario_id=usuarios[nombre].id, temporada=temporada, clasificado=clasificado, indice_de_liga=indice,
                lp=lp, retador=retador, partidas=5, victorias=1, mejor_indice=indice,
            )

        foto('a', 12, 40)
        foto('b', 12, 60)
        foto('c', 25, 300, retador=True)
        foto('d', 0, 0, clasificado=False)

        despues = migrar('0006_temporadas_con_fecha')
        Foto = despues.get_model('clasificacion', 'TemporadaJugada')
        por_id = {u.id: n for n, u in usuarios.items()}
        puestos = {por_id[f.usuario_id]: f.puesto_final for f in Foto.objects.all()}
        assert puestos == {'c': 1, 'b': 2, 'a': 3, 'd': None}
    finally:
        migrar('0006_temporadas_con_fecha')
