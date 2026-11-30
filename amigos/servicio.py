"""Las reglas de los amigos. Lo único que sabe de la base: `Amistad`. El estado de cada amigo
(en línea, jugando...) sale de lo que el servidor ya sabe (sesiones y salas)."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone
from knox.models import AuthToken
from knox.settings import knox_settings

from clasificacion.models import Clasificacion
from clasificacion.presentacion import marcos_de, rango_json, retadores_de_hoy
from clasificacion.temporadas import temporada_actual

from .models import Amistad

MAXIMO_DE_AMIGOS = 100
MAXIMO_DE_ENVIADAS = 20
# Cuánto sin usar la sesión sigue contando como "en línea". La app avisa cada 2 minutos.
MINUTOS_EN_LINEA = 3


class ErrorDeAmigos(Exception):
    def __init__(self, codigo: str, mensaje: str, estado_http: int = 400):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.estado_http = estado_http


def _usuario_llamado(nombre) -> object:
    if not isinstance(nombre, str) or not nombre.strip():
        raise ErrorDeAmigos('jugador_no_encontrado', 'Escribe el nombre de tu amigo.')
    cuenta = get_user_model().objects.filter(username__iexact=nombre.strip()).first()
    if cuenta is None:
        raise ErrorDeAmigos('jugador_no_encontrado', 'No hay nadie con ese nombre.', 404)
    return cuenta


def _entre(a, b):
    return Amistad.objects.filter(Q(de=a, para=b) | Q(de=b, para=a))


def _cuantos_amigos(cuenta) -> int:
    return Amistad.objects.filter(Q(de=cuenta) | Q(para=cuenta), aceptada=True).count()


def solicitar(de, nombre) -> Amistad:
    """[de] le manda una solicitud a [nombre]. Si esa persona ya se la había mandado, quedan
    como amigos en el acto."""
    para = _usuario_llamado(nombre)
    if para.pk == de.pk:
        raise ErrorDeAmigos('a_ti_mismo', 'No puedes agregarte a ti mismo.')
    existente = _entre(de, para).first()
    if existente is not None:
        if existente.aceptada:
            raise ErrorDeAmigos('ya_son_amigos', 'Ya son amigos.', 409)
        if existente.de_id == de.pk:
            raise ErrorDeAmigos('ya_enviada', 'Ya le mandaste una solicitud.', 409)
        return _aceptar(existente, de)
    if _cuantos_amigos(de) >= MAXIMO_DE_AMIGOS:
        raise ErrorDeAmigos('demasiados_amigos', f'Ya tienes {MAXIMO_DE_AMIGOS} amigos.', 409)
    if Amistad.objects.filter(de=de, aceptada=False).count() >= MAXIMO_DE_ENVIADAS:
        raise ErrorDeAmigos('demasiadas_solicitudes', 'Tienes demasiadas solicitudes sin respuesta.', 409)
    return Amistad.objects.create(de=de, para=para)


def _aceptar(amistad: Amistad, quien) -> Amistad:
    if _cuantos_amigos(quien) >= MAXIMO_DE_AMIGOS or _cuantos_amigos(amistad.de) >= MAXIMO_DE_AMIGOS:
        raise ErrorDeAmigos('demasiados_amigos', f'Ya tienes {MAXIMO_DE_AMIGOS} amigos.', 409)
    amistad.aceptada = True
    amistad.aceptada_en = timezone.now()
    amistad.save(update_fields=['aceptada', 'aceptada_en'])
    return amistad


def _recibida_de(cuenta, nombre) -> Amistad:
    otro = _usuario_llamado(nombre)
    amistad = Amistad.objects.filter(de=otro, para=cuenta, aceptada=False).first()
    if amistad is None:
        raise ErrorDeAmigos('sin_solicitud', 'Esa solicitud ya no está.', 404)
    return amistad


def aceptar(cuenta, nombre) -> Amistad:
    return _aceptar(_recibida_de(cuenta, nombre), cuenta)


def rechazar(cuenta, nombre) -> None:
    _recibida_de(cuenta, nombre).delete()


def quitar(cuenta, nombre) -> None:
    """Quita al amigo, o cancela la solicitud que se le mandó."""
    otro = _usuario_llamado(nombre)
    amistad = _entre(cuenta, otro).first()
    if amistad is None or (not amistad.aceptada and amistad.de_id != cuenta.pk):
        raise ErrorDeAmigos('no_son_amigos', 'No son amigos.', 404)
    amistad.delete()


def son_amigos(a, b) -> bool:
    return _entre(a, b).filter(aceptada=True).exists()


def en_linea(ids) -> set[int]:
    """Quiénes de [ids] usaron su sesión hace poco. Con `AUTO_REFRESH`, el vencimiento del
    token se corre cada vez que se usa: usado hace poco = le falta casi todo su tiempo."""
    ahora = timezone.now()
    ttl = knox_settings.TOKEN_TTL
    minimo = ahora + ttl - timedelta(minutes=MINUTOS_EN_LINEA)
    return set(
        AuthToken.objects.filter(user_id__in=list(ids), expiry__gt=minimo).values_list('user_id', flat=True)
    )


def lista_de(cuenta, estado_de_salas) -> dict:
    """Las tres listas de [cuenta]: sus amigos (con su rango y qué hacen), las solicitudes que le
    llegaron y las que mandó. [estado_de_salas] dice quiénes juegan, están en una sala o buscan."""
    temporada_actual()  # si venció una temporada, se cierra antes de mostrar los rangos
    amistades = list(Amistad.objects.filter(Q(de=cuenta) | Q(para=cuenta)).select_related('de', 'para'))
    amigos = [(a.para if a.de_id == cuenta.pk else a.de) for a in amistades if a.aceptada]
    nombres = [u.get_username() for u in amigos]
    haciendo = estado_de_salas(nombres)
    conectados = en_linea([u.pk for u in amigos])
    clasificaciones = {c.usuario_id: c for c in Clasificacion.objects.filter(usuario__in=amigos)}
    retadores = retadores_de_hoy()
    marcos = marcos_de([u.pk for u in amigos])

    def estado(u) -> str:
        nombre = u.get_username()
        if nombre in haciendo:
            return haciendo[nombre]
        return 'en_linea' if u.pk in conectados else 'desconectado'

    orden = {'jugando': 0, 'buscando': 1, 'en_sala': 2, 'en_linea': 3, 'desconectado': 4}
    filas = [
        {
            'usuario': u.get_username(),
            'estado': estado(u),
            'rango': rango_json(clasificaciones.get(u.pk), retadores),
            'marco': marcos.get(u.pk),
        }
        for u in amigos
    ]
    filas.sort(key=lambda f: (orden[f['estado']], f['usuario'].lower()))
    return {
        'amigos': filas,
        'recibidas': [a.de.get_username() for a in amistades if not a.aceptada and a.para_id == cuenta.pk],
        'enviadas': [a.para.get_username() for a in amistades if not a.aceptada and a.de_id == cuenta.pk],
    }


def solicitudes_pendientes(cuenta) -> int:
    return Amistad.objects.filter(para=cuenta, aceptada=False).count()
