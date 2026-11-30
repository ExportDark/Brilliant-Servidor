"""Las ligas y los LP: cuentas puras, sin base."""

import pytest

from clasificacion import ligas
from clasificacion.ligas import Rango, aplicar, lp_de_la_partida, puestos_promedio


def test_las_25_divisiones_y_maestro_tienen_su_nombre_y_se_pueden_ir_y_volver():
    nombres = [Rango(i, 0).nombre for i in range(26)]

    assert nombres[0] == 'Bronce V'
    assert nombres[4] == 'Bronce I'
    assert nombres[5] == 'Plata V'
    assert nombres[12] == 'Oro III'
    assert nombres[19] == 'Platino I'
    assert nombres[24] == 'Diamante I'
    assert nombres[25] == 'Maestro'
    assert len(set(nombres)) == 26
    for indice in range(26):
        assert ligas.indice_de(Rango(indice, 0).codigo) == indice


def test_el_mmr_de_una_cuenta_nueva_cae_en_plata_v_y_sube_con_el_rating():
    assert ligas.mmr_de(25.0) == 1000
    assert ligas.mmr_de(30.0) == 1200
    assert ligas.mmr_de(20.0) == 800
    assert Rango(ligas.indice_para(1000), 0).nombre == 'Plata V'


def test_la_clasificacion_manda_a_la_division_mas_cercana_y_a_lo_sumo_a_platino_i():
    assert ligas.indice_para(0) == 0  # no baja de Bronce V
    assert Rango(ligas.indice_para(1480), 0).nombre == 'Oro II'
    assert ligas.indice_para(5000) == ligas.INDICE_DE_PLATINO_I
    assert Rango(ligas.indice_para(5000), 0).nombre == 'Platino I'


@pytest.mark.parametrize(
    ('puestos', 'promedios'),
    [
        ([1, 2, 3], [1, 2, 3]),
        ([1, 2, 2, 4], [1, 2.5, 2.5, 4]),
        ([1, 1], [1.5, 1.5]),
        ([1, 1, 1], [2, 2, 2]),
    ],
)
def test_los_empatados_promedian_su_puesto(puestos, promedios):
    assert puestos_promedio(puestos) == promedios


def test_con_dos_jugadores_se_ganan_y_se_pierden_20_cuando_el_mmr_es_el_de_la_division():
    referencia = ligas.referencia_de(7)
    assert lp_de_la_partida(2, 1, referencia, 7) == 20
    assert lp_de_la_partida(2, 2, referencia, 7) == -20


def test_con_seis_jugadores_los_lp_bajan_en_linea_recta():
    referencia = ligas.referencia_de(7)
    assert [lp_de_la_partida(6, p, referencia, 7) for p in range(1, 7)] == [20, 12, 4, -4, -12, -20]


def test_quien_queda_en_el_medio_con_un_numero_impar_no_gana_ni_pierde():
    referencia = ligas.referencia_de(7)
    assert lp_de_la_partida(3, 2, referencia, 7) == 0
    assert lp_de_la_partida(5, 3, referencia, 7) == 0


def test_el_mmr_por_encima_de_la_division_gana_mas_y_pierde_menos_y_por_debajo_al_reves():
    referencia = ligas.referencia_de(7)
    arriba, abajo = referencia + 150, referencia - 150

    assert lp_de_la_partida(2, 1, arriba, 7) == 30  # 20 por 1,5
    assert lp_de_la_partida(2, 1, abajo, 7) == 10  # 20 por 0,5
    assert lp_de_la_partida(2, 2, arriba, 7) == -10
    assert lp_de_la_partida(2, 2, abajo, 7) == -30
    # Más lejos todavía: el ajuste tiene tope.
    assert lp_de_la_partida(2, 1, referencia + 900, 7) == 30
    assert lp_de_la_partida(2, 1, referencia - 900, 7) == 10


def test_ganar_siempre_da_lp_y_ultimo_siempre_quita():
    referencia = ligas.referencia_de(7)
    for mmr in (referencia - 2000, referencia, referencia + 2000):
        for jugadores in range(2, 7):
            assert lp_de_la_partida(jugadores, 1, mmr, 7) >= ligas.LP_MINIMOS
            assert lp_de_la_partida(jugadores, jugadores, mmr, 7) <= -ligas.LP_MINIMOS


def test_sumar_lp_sin_llegar_a_100_ni_bajar_de_0_solo_mueve_los_lp():
    cambio = aplicar(Rango(7, 40), 0, 20)

    assert cambio.rango == Rango(7, 60)
    assert cambio.movimiento is None


def test_con_100_lp_se_sube_con_los_lp_que_sobran_y_empieza_el_colchon():
    cambio = aplicar(Rango(7, 90), 0, 18)

    assert cambio.rango == Rango(8, 8)
    assert cambio.movimiento == 'sube'
    assert cambio.colchon == ligas.PARTIDAS_DE_COLCHON


def test_de_diamante_i_se_sube_a_maestro_y_ahi_los_lp_no_tienen_tope():
    cambio = aplicar(Rango(ligas.INDICE_DE_DIAMANTE_I, 95), 0, 10)
    assert cambio.rango == Rango(ligas.INDICE_DE_MAESTRO, 5)
    assert cambio.movimiento == 'sube'

    seguido = aplicar(Rango(ligas.INDICE_DE_MAESTRO, 450), 0, 20)
    assert seguido.rango == Rango(ligas.INDICE_DE_MAESTRO, 470)
    assert seguido.movimiento is None


def test_con_menos_de_0_lp_se_baja_de_division_con_75():
    cambio = aplicar(Rango(7, 10), 0, -18)

    assert cambio.rango == Rango(6, ligas.LP_AL_BAJAR)
    assert cambio.movimiento == 'baja'


def test_de_maestro_con_menos_de_0_se_baja_a_diamante_i():
    cambio = aplicar(Rango(ligas.INDICE_DE_MAESTRO, 5), 0, -15)

    assert cambio.rango == Rango(ligas.INDICE_DE_DIAMANTE_I, ligas.LP_AL_BAJAR)
    assert cambio.movimiento == 'baja'


def test_en_bronce_v_no_se_baja_mas():
    cambio = aplicar(Rango(0, 5), 0, -20)

    assert cambio.rango == Rango(0, 0)
    assert cambio.movimiento is None


def test_el_colchon_despues_de_subir_deja_en_0_en_vez_de_bajar_y_se_gasta_con_cada_partida():
    colchon = ligas.PARTIDAS_DE_COLCHON
    rango = Rango(8, 5)
    for restante in range(colchon - 1, -1, -1):
        cambio = aplicar(rango, restante + 1, -20)
        assert cambio.rango == Rango(8, 0)
        assert cambio.movimiento is None
        assert cambio.colchon == restante
        rango, _ = cambio.rango, cambio.colchon
    # Sin colchón, la misma derrota baja.
    assert aplicar(Rango(8, 5), 0, -20).movimiento == 'baja'


def test_el_colchon_tambien_se_gasta_ganando():
    assert aplicar(Rango(8, 30), 3, 10).colchon == 2


def test_retadores_son_los_3_de_maestro_con_mas_lp_y_solo_si_llegaron_a_100():
    maestros = [(1, 340), (2, 120), (3, 100), (4, 99), (5, 500)]
    assert ligas.retadores(maestros) == {5, 1, 2}
    assert ligas.retadores([(1, 99), (2, 40)]) == set()
    assert ligas.retadores([(1, 100)]) == {1}
    assert ligas.retadores([]) == set()


def test_el_cambio_aplicado_es_el_de_la_partida_si_nada_lo_frena():
    assert aplicar(Rango(7, 40), 0, 20).aplicado == 20
    assert aplicar(Rango(7, 40), 0, -12).aplicado == -12
    assert aplicar(Rango(7, 90), 0, 18).aplicado == 18, 'al subir, lo que tocaba'
    assert aplicar(Rango(7, 10), 0, -18).aplicado == -18, 'al bajar, lo que tocaba'
    assert aplicar(Rango(7, 40), 0, 20).proteccion is None


def test_con_el_colchon_solo_se_pierde_lo_que_se_tenia():
    cambio = aplicar(Rango(8, 5), 2, -12)

    assert cambio.rango == Rango(8, 0)
    assert cambio.aplicado == -5
    assert cambio.proteccion == 'colchon'


def test_en_bronce_v_solo_se_pierde_lo_que_se_tenia():
    cambio = aplicar(Rango(0, 5), 0, -20)
    assert (cambio.aplicado, cambio.proteccion) == (-5, 'suelo')

    en_cero = aplicar(Rango(0, 0), 0, -12)
    assert (en_cero.aplicado, en_cero.proteccion) == (0, 'suelo')


def test_con_el_colchon_y_0_lp_no_se_pierde_nada():
    cambio = aplicar(Rango(8, 0), 1, -12)
    assert (cambio.aplicado, cambio.proteccion) == (0, 'colchon')
