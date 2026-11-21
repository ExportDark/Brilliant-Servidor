"""El motor de salas de la app (Dart) tiene que dar lo mismo que este.

Sin conexión, la app juega las salas dentro del celular: contra bots, o con un celular de
anfitrión en la WiFi. Para eso tiene un port de `dominio.py` (`MotorDeSalas`), y la vista
que arma es la misma que la de este servidor: la pantalla la lee igual.

`juego/datos/casos_de_salas.json` lo genera la app (`tool/exportar_para_el_servidor.dart`):
partidas guionadas, cada paso con quién hizo qué, a qué hora, y lo que vio después (la sala,
o el error con su código y su mensaje). Aquí se repite cada paso con `Salas`, con los mismos
dados, el mismo azar para el reparto vencido y los mismos códigos de sala, y se exige ver lo
mismo. Si falla, el motor cambió en un lado y no en el otro: hay que revisar cuál tiene
razón, volver a exportar y copiar los archivos.

`juego/datos/puntos.json` es la tabla de puntos y la meta de la app.
"""

import json
from pathlib import Path

import pytest

from juego.puntuacion import META_POR_JUGADORES, PUNTOS
from salas.dominio import SALA_CERRADA, ErrorDeSala, Salas

DATOS = Path(__file__).resolve().parents[2] / 'juego' / 'datos'
CASOS = json.loads((DATOS / 'casos_de_salas.json').read_text(encoding='utf-8'))['casos']


class AzarDeLaApp:
    """El generador de la app (congruencial lineal), con `shuffle` como el de Python: desde
    el final, cambiando cada lugar con uno al azar de los anteriores."""

    def __init__(self, semilla: int):
        self._estado = semilla & 0x7FFFFFFF

    def siguiente(self, limite: int) -> int:
        self._estado = (self._estado * 1103515245 + 12345) & 0x7FFFFFFF
        return (self._estado >> 8) % limite

    def shuffle(self, lista: list) -> None:
        for i in reversed(range(1, len(lista))):
            j = self.siguiente(i + 1)
            lista[i], lista[j] = lista[j], lista[i]


class Reloj:
    def __init__(self):
        self.ahora = 0.0

    def __call__(self) -> float:
        return self.ahora


def _hacer(salas: Salas, codigo: str, paso: dict):
    """Hace el paso como lo hizo la app. Devuelve la sala, o lo que devuelve la acción."""
    usuario = paso['usuario']
    match paso['accion']:
        case 'unirse':
            return salas.unirse(paso['codigo'], usuario)
        case 'mapa':
            return salas.elegir_mapa(codigo, usuario, paso['nivel'])
        case 'empezar':
            return salas.empezar(codigo, usuario)
        case 'preparar':
            return salas.preparar(codigo, usuario, paso['valores'])
        case 'jugar':
            return salas.jugar(codigo, usuario, paso['ronda'], paso['ancla'], paso['casilla'])
        case 'pasar':
            return salas.pasar(codigo, usuario, paso['ronda'])
        case 'rendirse':
            return salas.rendirse(codigo, usuario)
        case 'estado':
            return salas.estado(codigo, usuario)
    raise AssertionError(f'Acción desconocida: {paso["accion"]}')


@pytest.mark.parametrize('caso', CASOS, ids=[caso['nombre'] for caso in CASOS])
def test_el_motor_de_la_app_ve_lo_mismo_en_cada_paso(caso):
    reloj = Reloj()
    dados = list(caso['dados'])
    salas = Salas(reloj=reloj, tirar_dado=lambda: dados.pop(0), azar=AzarDeLaApp(caso['semilla']))
    codigos = iter(f'SALA{n:02d}' for n in range(1, 100))
    salas._codigo_nuevo = lambda: next(codigos)
    codigo = ''

    for numero, paso in enumerate(caso['pasos']):
        reloj.ahora = paso['t']
        donde = f'paso {numero}: {paso["usuario"]} {paso["accion"]}'
        usuario = paso['usuario']

        if paso['accion'] == 'crear':
            codigo = salas.crear(usuario).codigo
            assert salas.estado(codigo, usuario) == paso['vista'], donde
            continue

        try:
            resultado = _hacer(salas, codigo, paso)
        except ErrorDeSala as error:
            esperado = paso.get('error')
            assert esperado is not None, f'{donde}: aquí falló ({error.codigo}) y en la app no'
            obtenido = {
                'codigo': error.codigo,
                'estado_http': error.estado_http,
                'motivo': error.detalles.get('motivo'),
                'mensaje': error.mensaje,
            }
            assert obtenido == esperado, donde
            continue
        assert 'error' not in paso, f'{donde}: en la app falló ({paso.get("error")}) y aquí no'

        if paso['accion'] == 'estado':
            vista = resultado
        elif paso['accion'] == 'rendirse':
            sala = resultado
            cerro_el_lobby = sala.motivo == SALA_CERRADA and usuario == sala.anfitrion
            sigue = usuario in sala.jugadores and not cerro_el_lobby
            assert sigue == paso.get('sigue', True), donde
            if not sigue:
                continue
            vista = salas.estado(codigo, usuario)
        else:
            vista = salas.estado(codigo, usuario)

        if 'vista' in paso:
            assert vista == paso['vista'], donde

    assert dados == [], 'La app tiró dados que aquí no se usaron'


def test_la_tabla_de_puntos_y_la_meta_son_las_de_la_app():
    datos = json.loads((DATOS / 'puntos.json').read_text(encoding='utf-8'))

    puntos = {
        int(nivel): {color: tuple(pagos) for color, pagos in tabla.items()}
        for nivel, tabla in datos['puntos'].items()
    }
    meta = {int(jugadores): valor for jugadores, valor in datos['meta_por_jugadores'].items()}

    assert puntos == PUNTOS
    assert meta == META_POR_JUGADORES
