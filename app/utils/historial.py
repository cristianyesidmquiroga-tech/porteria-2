"""Consultas a la base del historial por persona: primer acceso, cuantos
accesos tiene cada persona en un rango y cargos para el filtro.
"""
from .. import db
from ..models.accesos import Acceso
from ..models.usuarios import Usuario
from . import parsear_fecha_bd


def primer_acceso_por_persona(identificadores):
    """Fecha del primer acceso de cada persona, sin filtrar por el rango.

    Es la mejor aproximacion disponible a la fecha de vinculacion mientras no
    exista esa columna. Es un agregado: no trae los accesos a memoria.
    """
    if not identificadores:
        return {}
    filas = (db.session.query(Acceso.referencia_id, db.func.min(Acceso.fecha))
             .filter(Acceso.referencia_id.in_(identificadores),
                     Acceso.tipo_referencia == 'Usuario')
             .group_by(Acceso.referencia_id).all())
    resultado = {}
    for identificador, minimo in filas:
        momento = parsear_fecha_bd(minimo)
        if momento is not None:
            resultado[identificador] = momento.date()
    return resultado


def accesos_por_persona(identificadores, inicio, fin):
    """Cuantos accesos tiene cada persona en el rango, con un agregado."""
    return dict(db.session.query(Acceso.referencia_id, db.func.count(Acceso.id))
                .filter(Acceso.referencia_id.in_(identificadores),
                        Acceso.tipo_referencia == 'Usuario',
                        Acceso.fecha >= inicio,
                        Acceso.fecha <= fin)
                .group_by(Acceso.referencia_id).all())


def cargos_registrados():
    """Cargos distintos de los usuarios, para el filtro por cargo."""
    return [fila[0] for fila in db.session.query(Usuario.cargo)
            .filter(Usuario.cargo.isnot(None))
            .distinct().order_by(Usuario.cargo).all() if fila[0]]
