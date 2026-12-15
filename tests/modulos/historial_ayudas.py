"""Ayudas compartidas por las pruebas del historial por persona."""
from datetime import date, datetime

from app import db
from app.models.accesos import Acceso
from app.routes.porteria.historial_persona import construir_historial

# Fecha fija de referencia para las pruebas de calendario. Sin esto, cada
# prueba mediria un periodo distinto segun el dia en que se ejecute.
HOY = date(2026, 9, 1)


def entrar(client, usuario, contrasena='Segura2026'):
    return client.post('/auth/login',
                       data={'correo': usuario.correo, 'password': contrasena},
                       headers={'X-Requested-With': 'XMLHttpRequest'})


def acceso(referencia_id, tipo, momento, tipo_referencia='Usuario',
            equipos_str=None, operador_id=None):
    db.session.add(Acceso(punto_id=1, referencia_id=referencia_id,
                          tipo_referencia=tipo_referencia, tipo=tipo,
                          fecha=momento, equipos_str=equipos_str,
                          operador_id=operador_id))


def bloques(*argumentos, **nombrados):
    return construir_historial(*argumentos, **nombrados)['bloques']


def jornada(persona_id, dia, hora_entrada=7, hora_salida=13):
    base = datetime.combine(dia, datetime.min.time())
    acceso(persona_id, 'Entrada', base.replace(hour=hora_entrada))
    acceso(persona_id, 'Salida', base.replace(hour=hora_salida))


def anclar_vinculacion(persona_id, dia=date(2026, 7, 1)):
    """Deja un acceso viejo para que la ventana exigible no se recorte.

    La fecha del primer acceso hace de fecha de vinculacion (no existe esa
    columna). En las pruebas que miden otra cosa, este ancla evita que el
    recorte por vinculacion cambie el periodo sin que se note.
    """
    acceso(persona_id, 'Entrada',
            datetime.combine(dia, datetime.min.time()).replace(hour=7))
    acceso(persona_id, 'Salida',
            datetime.combine(dia, datetime.min.time()).replace(hour=13))
