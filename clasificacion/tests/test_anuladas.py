"""Las partidas anuladas: si termina por abandono antes de la ronda 3, quien se fue pierde LP y
a los que se quedaron no se les toca nada (nadie puede regalarle LP a otro rindiéndose)."""

import pytest
from django.core.management import call_command

from clasificacion.guardado import guardar
from clasificacion.models import Clasificacion, Participacion, PartidaClasificatoria
from salas.dominio import Participante, ResumenDePartida

from .ayudantes import clasificada, cuenta, jugar_hasta_la_ronda_1
from .conftest import cliente_de

pytestmark = pytest.mark.django_db


def _resumen(motivo, ronda, *, se_fue='beto'):
    participantes = (
        Participante('ana', 1, 0, 0, 'activo'),
        Participante(se_fue, 2, 0, 0, 'se_rindio'),
    )
    for p in participantes:
        cuenta(p.usuario)
    return ResumenDePartida('ANULAD', 2, motivo, participantes, ronda)


@pytest.mark.parametrize(
    ('motivo', 'ronda', 'anulada'),
    [
        ('ultimo_jugador', 0, True),
        ('ultimo_jugador', 1, True),
        ('ultimo_jugador', 2, True),
        ('ultimo_jugador', 3, False),
        ('todos_se_fueron', 2, True),
        ('tablero_lleno', 1, False),
        ('meta_alcanzada', 1, False),
        ('anfitrion_se_fue', 1, False),
    ],
)
def test_solo_se_anula_lo_que_termina_por_abandono_antes_de_la_ronda_3(motivo, ronda, anulada):
    assert _resumen(motivo, ronda).anulada is anulada


def test_en_una_anulada_el_que_se_va_pierde_y_el_que_se_queda_no_cambia():
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)

    guardar(_resumen('ultimo_jugador', 1))

    ana, beto = (Clasificacion.objects.get(usuario__username=u) for u in ('ana', 'beto'))
    assert (ana.lp, ana.partidas, ana.victorias, ana.mu) == (40, 0, 0, pytest.approx(ana.mu))
    assert beto.lp < 40 and beto.partidas == 1
    de_ana = Participacion.objects.get(nombre='ana')
    assert (de_ana.cambio, de_ana.lp_antes, de_ana.lp_despues) == (0, 40, 40)
    assert Participacion.objects.get(nombre='beto').cambio < 0
    assert PartidaClasificatoria.objects.get().anulada is True


def test_quien_se_queda_en_una_anulada_conserva_su_rating_exacto():
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)
    antes = Clasificacion.objects.get(usuario__username='ana')
    mu, sigma = antes.mu, antes.sigma

    guardar(_resumen('ultimo_jugador', 0))

    despues = Clasificacion.objects.get(usuario__username='ana')
    assert (despues.mu, despues.sigma) == (mu, sigma)


def test_irse_al_empezar_cuenta_para_las_partidas_de_clasificacion_de_quien_se_fue():
    guardar(_resumen('ultimo_jugador', 1))

    beto = Clasificacion.objects.get(usuario__username='beto')
    assert beto.jugadas_de_clasificacion == 1 and beto.mu < 25
    assert Clasificacion.objects.get(usuario__username='ana').jugadas_de_clasificacion == 0


def test_una_partida_que_se_acaba_despues_de_la_ronda_3_cuenta_para_todos():
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)

    guardar(_resumen('ultimo_jugador', 3))

    assert Clasificacion.objects.get(usuario__username='ana').lp > 40
    assert Clasificacion.objects.get(usuario__username='beto').lp < 40


def test_por_la_api_irse_en_la_ronda_1_se_ve_como_partida_anulada(salas):
    clasificada('ana', 7, 40)
    clasificada('beto', 7, 40)
    clientes, codigo = jugar_hasta_la_ronda_1(['ana', 'beto'])

    clientes['beto'].post(f'/salas/{codigo}/rendirse/', format='json')

    de_ana = clientes['ana'].get(f'/clasificacion/partidas/{codigo}/').data
    assert (de_ana['anulada'], de_ana['cambio']) == (True, 0)
    de_beto = clientes['beto'].get(f'/clasificacion/partidas/{codigo}/').data
    assert de_beto['anulada'] is True and de_beto['cambio'] < 0
    historial = cliente_de('carla').get('/clasificacion/jugadores/ana/').data['partidas_recientes']
    assert historial[0]['anulada'] is True


def test_limpiar_pruebas_borra_lo_de_las_cuentas_prueba_y_deja_lo_demas(capsys):
    clasificada('prueba_sala_ana', 7, 40)
    clasificada('ana', 7, 40)
    guardar(ResumenDePartida(
        'LIMPIA', 2, 'tablero_lleno',
        (Participante('prueba_sala_ana', 1, 3, 1, 'activo'), Participante('prueba_sala_beto', 2, 1, 0, 'activo')), 5,
    ))
    guardar(ResumenDePartida(
        'REAL', 2, 'tablero_lleno',
        (Participante('ana', 1, 3, 1, 'activo'), Participante('beto', 2, 1, 0, 'activo')), 5,
    ))

    from amigos.models import Amistad
    Amistad.objects.create(de=cuenta('prueba_sala_ana'), para=cuenta('ana'))
    Amistad.objects.create(de=cuenta('ana'), para=cuenta('beto'))

    call_command('limpiar_pruebas')

    assert 'Se borraron' in capsys.readouterr().out
    assert not Clasificacion.objects.filter(usuario__username__startswith='prueba_').exists()
    assert list(PartidaClasificatoria.objects.values_list('codigo', flat=True)) == ['REAL']
    assert Clasificacion.objects.filter(usuario__username='ana').exists()
    assert [(a.de.username, a.para.username) for a in Amistad.objects.all()] == [('ana', 'beto')]
