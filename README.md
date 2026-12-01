# Servidor de cuentas de Brilliant

Un programa aparte de la app (que vive en su propio repositorio,
https://github.com/ExportDark/Brilliant): guarda las cuentas de los jugadores y les da
sesiones, y lleva las salas del multijugador. La app se registra aquí, inicia sesión y
puede borrar su cuenta. Se hablan solo por HTTPS; no comparten código.

Está hecho con paquetes que ya implementan la autenticación, sin sockets a mano:

| Paquete | Para qué |
|---|---|
| Django | Las cuentas (usuario y contraseña), los validadores de contraseña y la base SQLite |
| Django REST framework | La API |
| djoser | Crear la cuenta, verla y borrarla |
| django-rest-knox | Los tokens de sesión |
| argon2-cffi | El hash de las contraseñas (Argon2id) |
| django-cors-headers | Que la versión web de la app pueda llamar a la API |
| uvicorn | Servir la API con HTTPS |
| cryptography | Generar los certificados locales |
| psutil | Saber las IPs de la PC, de todas sus interfaces de red |
| zeroconf | Anunciar el servidor en la red (mDNS), para que la app lo encuentre sola |

## Levantarlo

```bat
servidor\iniciar.bat
```

La primera vez crea el entorno de Python (`servidor\.venv`) e instala los paquetes. Cada vez
aplica las migraciones, vuelve a generar el certificado del servidor, muestra la IP de la PC
y lo levanta en **https://localhost:8443**. Se detiene con Ctrl+C.

- **Desde el emulador de Android**, la app lo encuentra en `https://10.0.2.2:8443`.
- **Desde el celular**, en la misma WiFi que la PC, **la app lo encuentra sola**: el
  servidor se anuncia en la red como "Brilliant en <nombre de la PC>". Si no aparece, en
  "Iniciar sesión" > Servidor se escribe la IP que muestra `iniciar.bat`. La primera vez
  Windows pregunta si deja entrar conexiones: hay que permitirlo en redes privadas.

### Al arrancar, se cierran todas las sesiones

Las sesiones están en la base de datos y sobreviven a un reinicio. `iniciar.bat` corre
`manage.py cerrar_sesiones` cada vez que se arranca a mano, así una sesión que quedó
abierta (porque el cierre de sesión no llegó) no bloquea la cuenta. No lo corre cuando
`servir.py` se levanta solo por un cambio de red. Cada celular lo nota en su próximo aviso
(2 minutos como mucho) y vuelve a "Iniciar sesión".

Si ya hay un servidor en el puerto 8443, `servir.py` lo dice claro y termina con el código 2;
`iniciar.bat` muestra el error y, si se abrió con doble clic, espera una tecla.

### Si la PC cambia de red

`servir.py` revisa cada 5 segundos las IPs de la PC. Si cambian (otra WiFi, por ejemplo),
se detiene, e `iniciar.bat` lo vuelve a levantar con un certificado y un anuncio para la
red nueva. La app, al no encontrarlo en la dirección vieja, lo busca en la red y se cambia
sola.

### El anuncio en la red

Es mDNS / DNS-SD, lo mismo con lo que se descubren las impresoras: un servicio
`_brilliant._tcp` con las IPs de la PC y el puerto 8443. Se anuncian las IPs de las
interfaces encendidas, sin las de máquinas virtuales (VMware, VirtualBox, Hyper-V, WSL),
porque el celular no llega a esas.

Anunciarse no le da confianza a nadie: la app igual exige que el certificado sea de la
autoridad de Brilliant. Un servidor ajeno que se anunciara con el mismo nombre no pasaría
de ahí.

> [!note] zeroconf sin partes compiladas
> zeroconf trae DLL compiladas sin firmar, y el Control de Aplicaciones de Windows las
> bloquea ("An Application Control policy has blocked this file"). Por eso se instala en
> Python puro: `requirements.txt` dice `--no-binary zeroconf` e `iniciar.bat` pone
> `SKIP_CYTHON=1`. Es un poco más lento, pero solo anuncia un servicio.

## La API

Todo bajo `/auth/`, en JSON:

| Método y ruta | Qué hace | Cuerpo |
|---|---|---|
| `POST /auth/users/` | Crear la cuenta | `username`, `password`, `re_password` |
| `POST /auth/token/login/` | Iniciar sesión: devuelve `token` y `expiry` | `username`, `password` |
| `GET /auth/users/me/` | Quién soy | — |
| `POST /auth/token/logout/` | Cerrar esta sesión | — |
| `DELETE /auth/users/me/` | Borrar la cuenta | `current_password` |
| `GET /servidor/` | El nombre del servidor ("Brilliant en ORION"), **sin sesión**: la app lo pide al encontrarlo probando las direcciones de su red, cuando el anuncio mDNS no llega | — |

Las rutas con sesión llevan el header `Authorization: Token <token>`. Los errores vienen en
español, por campo: `{"password": ["Al menos 8 caracteres"]}`. Son los que la app muestra
tal cual, así que están escritos aquí, cortos y de tú: "Usuario o contraseña incorrectos.",
"Ese nombre ya está en uso", "Es demasiado común"… (`cuentas/serializers.py` y
`cuentas/validadores.py`), no los de DRF, Django o djoser. Los de las salas tampoco dicen
datos de adentro (ni coordenadas como "D4").

Iniciar sesión responde **409** si la cuenta tiene la sesión activa en otro aparato (ver
abajo).

## Las reglas de las cuentas

| Qué | Regla |
|---|---|
| Nombre de usuario | De 3 a 20 caracteres: letras sin acento, números, `.`, `_` y `-`. Se recortan los espacios del borde |
| Mayúsculas | "Ana" y "ana" son la misma cuenta: no se puede crear la otra, y se entra escribiéndola de cualquier forma. El nombre se guarda como se escribió |
| Contraseña | De 8 a 128 caracteres, no común, no solo números y no parecida al usuario. Se recibe tal cual: los espacios del borde son parte de ella, y se aceptan ñ, acentos y emojis |
| Sesiones | Una sola por cuenta, y **vence a los 5 minutos sin usarse** (la app avisa cada 2 minutos mientras está abierta). Si hay una sin vencer en otro aparato, entrar da 409 y dice cuántos minutos faltan; si no, la entrada nueva borra las vencidas |

## El multijugador (`/salas/`)

El servidor es el que manda en una partida en línea: tira los dados, valida cada jugada con
las reglas del juego y calcula los puntos. Todo vive en memoria: si el servidor se reinicia,
las salas y las partidas en curso terminan. Al crear una sala se ponen al día todas (las
abandonadas, donde nadie pregunta, terminan) y las que terminaron hace más de 10 minutos se
olvidan. Todas las rutas piden sesión.

| Método y ruta | Qué hace |
|---|---|
| `POST /salas/` | Crea una sala; quien la crea es el anfitrión. Responde 201 con el código (6 caracteres, sin 0/O/1/I/L) |
| `POST /salas/{código}/unirse/` | Entra a la sala. Hasta 6 jugadores |
| `POST /salas/{código}/mapa/` | `{"nivel": 1..4}`: el anfitrión elige el mapa |
| `POST /salas/{código}/empezar/` | El anfitrión, con 2 o más jugadores |
| `POST /salas/{código}/preparacion/` | `{"valores": {"E1": 1, ...}}`: los números del 1 al 6 en las 6 casillas iniciales |
| `POST /salas/{código}/jugada/` | `{"ronda", "dado_ancla", "casilla"}` o `{"ronda", "pasar": true}` |
| `POST /salas/{código}/rendirse/` | Se sale. En el lobby solo sale (204); si es el anfitrión, la sala se cierra con el motivo `sala_cerrada` y nadie gana. En la partida, queda fuera |
| `GET /salas/{código}/?version=N` | El estado para quien pregunta; 304 si no cambió. **Preguntar cuenta como estar conectado** |

Cada pedido que cambia algo responde con el mismo estado que el `GET`. Los errores salen como
`{"codigo": "...", "detail": "..."}` (a veces con `motivo`) y el código HTTP que toca:
404 la sala no existe, 403 no estás en ella o no eres el anfitrión, 409 el estado no lo
permite (llena, ya empezó, ya jugaste, ronda equivocada), 400 el pedido es inválido.

**Cómo se juega:** en el lobby se elige el mapa y se invita con el código; con 2 o más
jugadores el anfitrión empieza. Cada uno reparte los números del 1 al 6 en sus 6 casillas
iniciales (60 s; si no, se reparten al azar). Luego, en cada ronda salen dos dados iguales
para todos, y cada uno anota el otro dado junto al ancla (60 s; quien no juega, pasa).

**Desconexión:** quien pasa más de 10 segundos sin hablarle a la sala (preguntar, jugar o
cualquier otro pedido cuenta) queda fuera, igual que quien se rinde. Con 2 jugadores, si uno sale gana el otro. **Si se va el anfitrión, ganan los demás.**
Con 3 o más, si se va otro la partida sigue, y si queda uno solo, gana. Quien queda fuera
conserva los puntos que ya había ganado, pero no puede ganar.

**Puntos:** cada zona completa da puntos según el puesto en que se llena (1.º, 2.º, 3.º; del
4.º en adelante, 0), el mapa y el color (`juego/puntuacion.py`). Cada zona paga por
separado, y si varias personas la llenan en la misma ronda, todas toman el mismo puesto.
Los puestos se reparten al terminar la ronda, **solo entre los que siguen jugando**: quien
llenó una zona y se fue (se rindió o se desconectó) antes de que terminara la ronda no se
lleva el puesto, y la zona le sigue pagando ese puesto al siguiente.
**Meta:** gana el primero que llega a la meta de puntos, que depende de cuántos empiezan la
partida: con 2, 26; con 3, 24; con 4, 22; con 5 o 6, 20 (`META_POR_JUGADORES`). Se fija al
empezar y no cambia si después alguien se va. Los puntos se reparten al cerrar cada ronda:
si alguien llegó, la partida termina ahí (`meta_alcanzada`). Si llegan varios en la misma
ronda, gana quien más puntos tiene; si empatan, quien tenga más 1.º; si siguen empatados,
ganan los empatados. Quien quedó fuera no gana ni termina la partida, aunque tenga más.
Si nadie llega, la partida termina como antes, cuando todos llenaron su tablero o nadie
puede jugar, y gana quien más puntos suma, con el mismo desempate. La vista de la sala
trae la `meta`: en el lobby, la que tocaría con los que ya entraron.

**Privacidad:** cada jugador recibe su propio tablero y sus jugadas legales; de los demás,
nombre, estado, si ya jugó, puntos, qué zonas llenó y **su tablero ya jugado**: qué casillas
tiene ocupadas (`ocupadas`), con qué número (`numeros`, desde el 2026-11-21; antes no se
mandaban) y la que ocupó en la última ronda (`ultima`), para el tablero de cada uno en la
app. La casilla de la ronda en curso no se ve, ni su número, hasta que la ronda termina
(todos juegan a la vez con los mismos dados); en la preparación no se ve nada (el reparto es
secreto); al terminar la partida, todo. El panel de zonas (público) dice qué puestos se tomaron y cuántos puntos
da el siguiente, o "agotada".

### La cola: "Buscar partida" (`cola/`, 2026-11-25)

Como el LoL: se busca, aparece la partida encontrada y hay 15 s para aceptar o rechazar. El
dominio está en `salas/cola.py` (Python puro, con el cerrojo y el reloj de las salas; como
ellas, **el tiempo solo corre cuando alguien pregunta**: quien deja de preguntar 10 s sale de
la cola). Vive dentro de `Salas` (`salas.cola`).

- **Cuántos juega:** el que más espera manda. Busca partidas de **4**; a los 30 s acepta de 3
  y al minuto de 2. Siempre toma hasta 4 si ya están.
- **Con quién:** los de MMR parecido. La ventana empieza en ±150 y crece 10 por segundo de
  espera (al minuto, casi cualquiera). Se juntan los más cercanos al que más espera.
- **La propuesta:** no dice contra quién se juega. Si todos aceptan, se crea la sala
  (`Salas.crear_emparejada`: mapa al azar, ya en el reparto). Quien rechaza o no contesta
  queda fuera de la cola (con su motivo); los demás vuelven a ella **con lo que llevaban
  esperando**, avisados.
- No se puede estar en la cola y en una sala a la vez, en ninguno de los dos sentidos
  (`ya_estas_en_la_cola`, `ya_estas_en_una_sala`).

| Método y ruta | Qué hace |
|---|---|
| `POST /cola/` | Se pone a buscar (con su MMR de la base; una cuenta nueva, 1000) |
| `GET /cola/` | El estado: `fuera` (`buscando`: cuántos buscan; `motivo`: `no_aceptaste`, `rechazaste` o `sin_respuesta`, también si la cola te sacó por dejar de preguntar), `buscando` (`segundos`, `aviso`: `alguien_no_acepto`), `propuesta` (`jugadores`, `aceptaron`, `acepte`, `segundos`) o `lista` (`codigo` de la sala; dura 30 s). **Preguntar cuenta como estar conectado** |
| `POST /cola/aceptar/` | Acepta la partida encontrada (409 `sin_partida_encontrada` si no hay) |
| `POST /cola/rechazar/` | La rechaza: sale de la cola |
| `POST /cola/salir/` | Deja de buscar (con una partida encontrada, cuenta como rechazarla) |

### Los amigos (`amigos/`, 2026-11-26)

Agregar amigos por su nombre de usuario, verlos con su rango y qué hacen, e invitarlos a tu sala.

- **Las reglas:** una sola fila (`Amistad`) por par de cuentas, en cualquier sentido. El nombre se
  busca **exacto**, sin distinguir mayúsculas: no hay búsqueda ni listado de cuentas. No puedes
  agregarte a ti mismo; si el otro ya te había pedido, quedan como amigos en el acto; hasta 100
  amigos y 20 solicitudes sin respuesta. **Las solicitudes tienen un límite de 30 por hora** (cuenta
  también las que fallan: así no se pueden adivinar nombres a lo bruto). Borrar una cuenta borra sus
  amistades.
- **Qué hace cada amigo** (solo lo ven sus amigos): `jugando` (en el reparto o la partida) o
  `en_sala` (en un lobby) o `buscando` (en la cola), que salen de `Salas.estado_de`; si no,
  `en_linea` (usó su sesión hace menos de 3 minutos: con `AUTO_REFRESH`, el vencimiento del token
  se corre cada vez que se usa) o `desconectado`.
- **Las invitaciones** viven en memoria (`amigos/invitaciones.py`) y duran 2 minutos. Solo invita
  quien está en el **lobby de una sala con código** (no en una de la cola, ni en una que ya
  empezó), solo a un amigo, y solo vale mientras esa sala siga abierta.

| Método y ruta | Qué hace |
|---|---|
| `GET /amigos/` | `amigos` (`usuario`, `estado`, `rango`, `marco`; los que juegan primero), `recibidas` y `enviadas` |
| `POST /amigos/solicitudes/` `{usuario}` | Manda la solicitud. Errores: `jugador_no_encontrado`, `a_ti_mismo`, `ya_son_amigos`, `ya_enviada`, `demasiados_amigos`, `demasiadas_solicitudes` |
| `POST /amigos/solicitudes/<u>/aceptar/` · `rechazar/` | Acepta o rechaza la solicitud de `<u>` (404 `sin_solicitud`) |
| `DELETE /amigos/quitar/<u>/` | Quita al amigo, o cancela la solicitud que le mandaste |
| `POST /amigos/<u>/invitar/` `{codigo}` | Lo invita a tu sala (204). Errores: `no_son_amigos`, `no_estas_en_esa_sala` |
| `GET /amigos/avisos/` | `{invitaciones: [{de, codigo}], solicitudes: n}`: lo que la app pregunta cada pocos segundos |
| `DELETE /amigos/invitaciones/<u>/` | Rechaza la invitación de `<u>` |

Todas devuelven la lista actualizada (menos invitar y rechazar la invitación, que dan 204).

### La clasificación (`clasificacion/`, 2026-11-24)

Lo que el servidor recuerda de las partidas, para el ELO y la clasificación. Solo cuentan
las salas del servidor: lo que corre en el celular (contra bots, en la WiFi) no se puede
comprobar.

- **Qué partida cuenta (desde 2026-11-25):** solo las salas que armó **la cola de "Buscar
  partida"** (`Sala.emparejada`), con 2 o más jugadores y sea cual sea su motivo de fin. Las
  salas con código son **amistosas**: se juegan igual pero no tocan el rango ni se guardan.
  Irse durante el reparto sí cuenta. En una sala emparejada nadie es el anfitrión: la regla
  "se fue el anfitrión, ganan los demás" no corre y la partida sigue mientras haya dos.
- **El puesto de cada uno:** primero los que siguen jugando, por puntos y después por
  primeros puestos (los empatados comparten puesto); detrás, los que se rindieron o se
  desconectaron, y entre ellos el que se fue antes queda más abajo (`Jugador.salio_en`, con
  el reloj de la sala).
- **Cómo llega a la base:** el dominio de las salas sigue siendo Python puro, sin base. Al
  terminar una partida que cuenta deja un `ResumenDePartida` en una cola
  (`Salas.retirar_resumenes`), y las vistas de `/salas/` lo guardan al contestar
  (`clasificacion/guardado.py`), ya sin el cerrojo. Si guardar falla, se anota en el
  registro de errores y el pedido responde igual.
- **Los modelos:** `PartidaClasificatoria` y `Participacion` (con el puesto, los puntos y el
  rango antes y después). Si se borra una cuenta, sus participaciones quedan con el nombre
  y sin usuario ("Cuenta borrada"): los demás conservan su historial.
- La vista de la sala **no** cambia (la paridad con la app y la privacidad siguen igual):
  lo de la clasificación va por rutas aparte.

**El rating** (`rating.py`) usa **OpenSkill** (Weng-Lin, modelo Plackett-Luce), pensado para
todos contra todos con 2 o más jugadores: lleva la habilidad (`mu`, 25 al empezar) y la duda
(`sigma`) de cada cuenta, así los nuevos se acomodan rápido y los veteranos se mueven menos.
Se instala en Python puro (`--no-binary`, como `zeroconf`). De `mu` sale el **MMR oculto**:
`1000 + 40·(mu − 25)`.

**Las ligas y los LP** (`ligas.py`, Python puro) son los del League of Legends de 2013 a
2018: Bronce, Plata, Oro, Platino y Diamante, cada una con divisiones de la V a la I, y
Maestro; Retador son los 3 de Maestro con más LP, con 100 o más, y se calcula al leer.
- **5 partidas de clasificación** al empezar, sin rango a la vista. Con la quinta entra en
  la división que le toca a su MMR, con 0 LP y como mucho en Platino I.
- **LP por partida:** de +20 al primero a −20 al último, en línea recta (con 2 jugadores,
  ±20; con 6, +20, +12, +4, −4, −12, −20; los empatados promedian su puesto), ajustados por
  el MMR: por encima de la división se gana más y se pierde menos, por debajo al revés
  (entre la mitad y una vez y media). Quien gana siempre gana al menos 3 y el último pierde
  al menos 3.
- **Quien se va pierde como último, siempre.** Aunque su salida haya sido tarde y el orden de
  salida lo deje a media tabla, sus LP se calculan con el último puesto (nunca gana LP ni una
  victoria); el orden de salida solo cuenta para el rating oculto. Y si se borró una cuenta a
  mitad de partida, los puestos se vuelven a numerar entre las que quedan (los LP siguen en su
  escala).
- **Partidas anuladas** (como el *remake* del LoL): si la partida termina por abandono
  (`ultimo_jugador` o `todos_se_fueron`) **antes de la ronda 3**, quien se fue pierde LP
  igual (como último) y a los que se quedaron no se les toca nada: queda su participación con
  cambio 0 y `anulada` en la partida. Así nadie le regala LP a otro rindiéndose al empezar.
- **Subir:** con 100 LP, a la división siguiente con los LP que sobran (de Diamante I a
  Maestro). **Bajar:** con menos de 0, a la anterior con 75 LP; después de subir hay 3
  partidas de colchón en que se queda en 0. En Bronce V no se baja más. **El `cambio` que se guarda
  (y que ve el jugador) es lo que de verdad se movió**: con el colchón o en Bronce V solo se
  pierden los LP que se tenían, y la participación anota la `proteccion` (`colchon` o `suelo`) y
  el `movimiento` (`sube` o `baja`). No hay pérdida de
  LP por inactividad; en su lugar, **Retador pide haber jugado en los últimos 14 días**.

**Limpiar las cuentas de prueba:** `manage.py limpiar_pruebas` borra el rating, las partidas
las temporadas y las amistades de las cuentas `prueba_*` (las que usan las pruebas contra el servidor de
verdad), sin tocar las cuentas ni a nadie más.

**Las temporadas** (`temporadas.py`, 2026-11-25; con fecha de fin desde 2026-11-30). Quien
administra el servidor las cierra a mano, o les pone una **fecha de fin** y se cierran solas:

```bat
.venv\Scripts\python.exe manage.py nueva_temporada                    rem la cierra ahora
.venv\Scripts\python.exe manage.py nueva_temporada --termina 2027-03-31   rem ...y le pone fecha a la que empieza
.venv\Scripts\python.exe manage.py fin_de_temporada                   rem dice cuándo termina la actual
.venv\Scripts\python.exe manage.py fin_de_temporada 2027-01-31        rem pone o cambia la fecha (fin de ese día)
.venv\Scripts\python.exe manage.py fin_de_temporada --sin-fecha       rem la deja abierta
```

- **La fecha** es `AAAA-MM-DD` (el final de ese día, a la hora de la máquina donde se corre el
  comando), `AAAA-MM-DDTHH:MM` o con zona; el servidor la guarda en UTC y no acepta fechas
  pasadas. La temporada nueva **empieza sin fecha**, hasta que se le ponga una.
- **Se cierra sola, sin programar nada:** la primera petición después de la fecha (la tabla,
  mi rango, una partida que se guarda, buscar partida o la lista de amigos) cierra la temporada
  con un `UPDATE` condicional bajo un cerrojo, así solo cierra una aunque lleguen varias a la
  vez. `termino` y el `empezo` de la siguiente son **la fecha planeada**, no la hora de esa
  petición.
- **Una partida que termina después de la fecha** cuenta en la temporada nueva, como la
  primera de clasificación de quien la juega (los rangos ya se reiniciaron).
- `temporada.termina` sale en todas las respuestas que traen la temporada.

Guarda cómo quedó cada cuenta **que jugó en esa temporada** (`TemporadaJugada`: liga, LP, si era Retador, partidas,
victorias, mejor liga y el **puesto final**; sale en el perfil como "Temporadas pasadas") y hace un **reinicio
suave**, como el LoL: la habilidad `mu` se queda en la mitad del camino a 25 y la duda
`sigma` vuelve a ser al menos 5, y cada cuenta vuelve a jugar sus 5 partidas de
clasificación (0 LP, sin colchón, partidas y victorias de la temporada en 0). Cada partida
guarda la temporada en que se jugó; la migración crea la Temporada 1 con todo lo anterior.

**La API** (`/clasificacion/`; todo pide sesión). Los errores salen como en las salas
(`{"codigo", "detail"}`).

| Ruta | Qué devuelve |
|---|---|
| `GET clasificacion/` | La tabla **por páginas**: `desde` y `cuantos` (hasta 200; sin ellos, los 200 primeros como siempre), `liga` (`retador`, `maestro`, `diamante`… `bronce` o `en_clasificacion`), `buscar` (parte del nombre, sin distinguir mayúsculas; 60 por minuto) y `con_clasificandose=1` (los que siguen en clasificación van al final, con `puesto` nulo y su x de 5). Devuelve `temporada`, `total`, `desde`, `clasificados`, `en_clasificacion` (solo quienes ya jugaron en esta temporada), `ligas` (cuántos hay en cada liga, de toda la tabla), `jugadores` (`puesto` de toda la tabla, `usuario`, `rango`, `partidas`, `victorias`, `porcentaje_de_victorias`), `yo` (mi `puesto`, mi `fila` y mi `rango`, aunque no salga en la página) y `clasificandose` (la lista de siempre, quiénes son y cuántas llevan). 400 `consulta_invalida` o `liga_desconocida` |
| `GET clasificacion/yo/` | La `temporada`, mi rango y mis estadísticas, mi `puesto` en la tabla (nulo si no terminé la clasificación) y cuántos `clasificados` hay |
| `GET clasificacion/jugadores/<usuario>/` | El perfil de un jugador: `rango`, `mejor_liga`, estadísticas y `partidas_recientes` (las últimas 20, con el puesto, los puntos, el cambio de LP y el rango antes y después) y `temporadas_pasadas`. 404 `jugador_no_encontrado` |
| `GET clasificacion/jugadores/<usuario>/partidas/` | El historial de un jugador **por páginas** (`desde`, `cuantos`; hasta 200): `total`, `desde` y `partidas`. Cada partida trae su `id`. 404 `jugador_no_encontrado`, 400 `consulta_invalida` |
| `GET clasificacion/partidas/<código>/` | Cómo me fue en esa partida: el `id`, el puesto, el `cambio` de LP (el que se aplicó), la `proteccion`, el `movimiento`, el `rango_antes` y `rango_despues`, y los `participantes` (todos los que la jugaron). 404 `partida_no_encontrada` si todavía no se guardó |
| `GET clasificacion/temporadas/` | Las temporadas que ya terminaron (`numero`, `empezo`, `termino`, `clasificados`), la más nueva primero, y la `actual` |
| `GET clasificacion/temporadas/<n>/` | La **tabla final** de una temporada ya terminada, por páginas (`desde`, `cuantos`): cada cuenta con el `puesto` con que terminó (con huecos si se borró alguna), su `rango` final y su `insignia`, y `yo`. 404 `temporada_no_encontrada` o `temporada_en_curso` |
| `POST clasificacion/temporadas/<n>/visto/` | Anota que ya vi el resumen de esa temporada (204; se puede repetir). 404 `temporada_no_encontrada` si no la jugué |
| `GET clasificacion/detalle/<id>/` | Una partida guardada con todos sus `participantes` (`usuario`, `puesto`, `puntos`, `primeros`, `estado`, `cambio`, `proteccion`, `movimiento`, `rango_antes`, `rango_despues`). Cualquiera con sesión puede verla, como ya pasa con el historial de cada jugador. Una cuenta borrada sale con `usuario` nulo; nunca salen el rating oculto ni los tableros. 404 `partida_no_encontrada` |

**Lo que se lleva cada quien al cerrar una temporada** (2026-11-30):

- **La insignia** es la mejor liga que alcanzó en esa temporada (o `retador`); quien no llegó a
  clasificarse no tiene. Salen en `insignias` (`yo` y el perfil: `[{temporada, liga}]`) y en
  `temporadas_pasadas` (`insignia`, `puesto` y `de`: de cuántos clasificados).
- **El marco del emblema** es la liga de su insignia de **la última temporada que cerró**, hasta
  que cierre la siguiente. Sale como `marco` (`null` si no tiene) en cada fila de la tabla (también
  en las de quien todavía se clasifica), en `yo`, en el perfil y en cada amigo.
- **El resumen de fin de temporada**: `yo` trae `resumen_pendiente` (la temporada, el rango final,
  el `puesto` de `de`, la insignia, las partidas y victorias) si jugó la última temporada que cerró
  y todavía no lo vio. La app lo muestra una vez y avisa con `POST temporadas/<n>/visto/`. **Esto
  se guarda en el servidor** (no en el celular): sobrevive a reinstalar o a cambiar de aparato.
  Las temporadas que ya habían cerrado quedan como vistas (migración 0007).

El `rango` es `{clasificado, jugadas_de_clasificacion, de_clasificacion, liga, division,
lp, nombre}`: `liga` es `bronce`, `plata`, `oro`, `platino`, `diamante`, `maestro` o
`retador`; mientras se clasifica, `liga`, `division`, `lp` y `nombre` son `null`.

### Las reglas del juego, en Python

`juego/` tiene las reglas de color, el tablero con los 4 mapas y la validación de jugadas,
portadas de la app (`lib/reglas`, `lib/modelo`, `lib/juego`). Para que nunca se separen, los
mapas y 320 tableros de partidas simuladas con la respuesta de las reglas en Dart los genera
la app (`tool/exportar_para_el_servidor.dart`) y se copian a mano a `juego/datos/`;
`juego/tests/test_paridad.py` exige que Python dé lo mismo en cada caso. Si cambias una regla
en la app, hay que volver a exportar y copiar esos dos archivos.

### Las salas, también en la app (2026-11-20)

Sin conexión, la app juega las salas dentro del celular (contra bots, o con un celular de
anfitrión en la WiFi), con un port de `salas/dominio.py` (`MotorDeSalas`) que arma la misma
vista que este servidor. Para que no se separen, la app exporta también:

- `juego/datos/puntos.json`: la tabla de puntos y la meta, que deben ser las de
  `juego/puntuacion.py`;
- `juego/datos/casos_de_salas.json`: partidas guionadas (una entera por mapa, rendirse, el
  anfitrión que se va, una desconexión, el reparto y la ronda vencidos, y el lobby con los
  pedidos que se rechazan), cada paso con quién hizo qué, a qué hora y lo que vio después.

`salas/tests/test_paridad_con_la_app.py` repite cada paso con `Salas` (los mismos dados, el
mismo azar para el reparto vencido y los mismos códigos de sala) y exige ver lo mismo: la
sala, o el error con su código, su motivo y su mensaje. Si cambias algo de las salas aquí o en
la app, hay que hacerlo en los dos y volver a exportar y copiar.

## Qué la hace segura

- **Contraseñas con Argon2id**, nunca en texto. Tienen que tener al menos 8 caracteres, no
  ser comunes, no ser solo números y no parecerse al usuario. Como mucho 128: una
  gigante haría trabajar al servidor calculando su hash.
- **Nombres de usuario sin letras de otros alfabetos**: "аna", con una "а" cirílica, no
  puede hacerse pasar por "ana".
- **Tokens que se guardan con hash** (knox): si se filtrara la base, no servirían. Vencen a
  los 7 días y se renuevan al usarse. Cerrar sesión invalida el token, y borrar la cuenta
  borra todos.
- **Borrar la cuenta pide la contraseña actual**, aunque haya sesión abierta.
- **Nadie ve ni toca la cuenta de otro**: solo existen las rutas `me`.
- **Límite de intentos por IP**: 5 inicios de sesión por minuto y 10 cuentas nuevas por
  hora.
- **Siempre HTTPS**, con una autoridad certificadora local (ver abajo). La app solo confía
  en esa autoridad.
- La `SECRET_KEY` se genera la primera vez en `servidor\.env`, que no se sube al repo.
  `DEBUG` está apagado.

## Los certificados

`generar_certificados.py` crea en `servidor\certificados\`:

- una **autoridad local** (`ca.pem` y `ca.key`), una sola vez, que dura 10 años;
- el **certificado del servidor** (`servidor.pem` y `servidor.key`), para `localhost`,
  `127.0.0.1`, `10.0.2.2` y las IPs de todas las interfaces encendidas de la PC (las
  detecta `red_local.py`). Se regenera cada vez que se levanta el servidor, así que sigue
  sirviendo aunque cambie la IP.

Hay que copiar el certificado **público** de la autoridad (`certificados\ca.pem`) a la app
(`assets\certificados\brilliant_ca.pem`). Las claves privadas nunca salen de esta PC ni se
suben al repo.

**Para usar la versión web en tu navegador**, el navegador tiene que confiar en la
autoridad local. Se importa `servidor\certificados\ca.pem` en "Entidades de certificación
raíz de confianza" del usuario de Windows (abrir el archivo → Instalar certificado). Es
opcional: la app de Android no lo necesita.

## Tests

```bat
.venv\Scripts\python.exe -m pytest
```

1345 tests (más 1 que se salta a propósito):

- `cuentas\tests\` (97): crear la cuenta, iniciar sesión, quién soy, cerrar sesión, borrar
  la cuenta, la privacidad entre cuentas, las contraseñas y los tokens, las IPs de la PC y
  el anuncio en la red.
- `juego\tests\` (708): las reglas de color, el tablero y los mapas, la validación de
  jugadas, los puntos, y la paridad con las reglas de la app (320 tableros).
- `amigos\tests\` (38): las solicitudes (aceptar, rechazar, quitar, las dos a la vez, cada error, los
  topes y el límite por hora), el estado de cada amigo (en línea, desconectado, buscando, en la sala,
  jugando) y que solo lo ven sus amigos, y las invitaciones (solo a un amigo, solo desde el lobby de
  una sala con código, que vencen o se cierran con la sala).
- `clasificacion\tests\` (154): una partida jugada por la API queda guardada una sola vez con
  el puesto de cada uno, la sala cerrada en el lobby no, una cuenta borrada no rompe nada, y
  si guardar falla el pedido responde igual; las ligas y los LP (por puesto con 2 a 6
  jugadores y con empates, el ajuste por MMR, subir, bajar, el colchón y el cambio que de verdad se aplicó,
  Maestro y Retador); la migración 0005, que corrige el historial; la tabla por páginas (los puestos de toda la tabla, los Retador primero, mi
  puesto, cuántos hay por liga, el filtro por liga, la búsqueda, su límite y lo que cuesta, y los 400); el detalle de una partida (todos los que la jugaron, la cuenta borrada, lo que nunca se manda) y el
  historial por páginas;
  el rating (clasificación, ganar y perder LP, quien se fue cuenta como último, cuentas
  borradas, y una simulación de 250 partidas con jugadores de habilidad fija que deja la
  tabla en el orden real); la API (la tabla, mi rango, el perfil, la partida por código); y
  las temporadas con fecha (se cierran solas con la fecha planeada, una sola vez, la partida que cruza el cierre, la
  cola y los amigos con el reinicio ya hecho, el puesto final, los días que faltan por calendario, los comandos y la migración 0006); las recompensas (la insignia, el marco, el resumen que se ve una sola vez, la lista de
  temporadas, la tabla final, la temporada vencida que nadie cerró y la migración 0007);
  las temporadas (la foto de cada cuenta, el reinicio suave, el historial que se conserva, el
  perfil con las pasadas, Retador que no juega hace dos semanas y el comando); y las partidas
  anuladas (cuándo se anula, que quien se va pierde y quien se queda no cambia, y
  `limpiar_pruebas`).
- `salas\tests\` (349): el lobby, la preparación, las rondas, las desconexiones, los puntos
  y los puestos, la meta, la privacidad y lo que se ve del tablero de los demás, la API HTTP, y partidas enteras simuladas de 2 a 6 jugadores
  en los 4 mapas, con jugadores que se rinden a la mitad (antes o justo después de anotar).
  En cada ronda de esas partidas se revisa, desde la vista de cada jugador: que de los demás
  solo llegue lo público (sus casillas sin números, nunca la de la ronda en curso), que la
  meta no cambie, que la partida termine en cuanto alguien llega, que quien se fue no sume
  más puntos, y que con la misma `version` la vista sea la misma (si no, el 304 mentiría).
  Y la paridad con el motor de salas de la app (`test_paridad_con_la_app.py`). Y los
  resúmenes de partida para la clasificación (`test_resumenes.py`: solo cuentan las salas
  emparejadas). Y la cola (`test_cola.py`, `test_api_cola.py`): el tamaño según la espera, la
  ventana de MMR, aceptar, rechazar o no contestar, volver con su espera, no estar en cola y en
  sala a la vez, la API y que solo la cola da LP.
