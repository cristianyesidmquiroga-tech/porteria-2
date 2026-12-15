"""Calculo de asistencia del historial por persona: emparejar entradas y
salidas, dias exigibles por persona y resumen con porcentaje y faltas.
Lo usa app/routes/porteria/historial_persona.py.
"""
from datetime import time, timedelta
from fractions import Fraction

from . import get_colombia_time, parsear_fecha_bd

# Se consultan accesos un dia antes y un dia despues del rango pedido para
# poder emparejar entrada y salida, y solo despues se recorta. Sin este
# margen, el filtro cortaba por marca de tiempo y no por pareja: la entrada
# del ultimo dia aparecia como "movimiento sin salida registrada", una
# anomalia de la persona que en realidad la fabricaba el filtro.
MARGEN_EMPAREJADO = timedelta(days=1)

# El cierre automatico de medianoche (app/utils/tareas.py) inserta salidas a
# las 23:59:59 SIN operador. Una salida real a esa hora si lo tiene, porque la
# registra un celador identificado; por eso no basta con mirar la hora.
HORA_CIERRE_AUTOMATICO = time(23, 59, 59)

# Cuantas veces tiene que haber ocurrido un dia de la semana antes de afirmar
# que es "el dia que mas falta". Con dos lunes en el periodo, faltar a uno no
# es un patron de conducta.
MINIMO_OPORTUNIDADES_DIA = 3

DIAS_SEMANA = ('Lunes', 'Martes', 'Miercoles', 'Jueves', 'Viernes',
               'Sabado', 'Domingo')


def equipos_de(acceso, catalogo):
    """Nombres de los equipos de un movimiento.

    Un equipo pudo borrarse despues de registrarse el ingreso; en ese caso se
    conserva el rastro con el id en lugar de ocultar el dato.
    """
    nombres = []
    for parte in (acceso.equipos_str or '').split(','):
        parte = parte.strip()
        if not parte.isdigit():
            continue
        identificador = int(parte)
        nombres.append(catalogo.get(identificador,
                                    f'Equipo eliminado (#{identificador})'))
    return nombres


def es_cierre_automatico(acceso, momento):
    """Distingue el cierre de medianoche de una salida real a esa hora.

    La hora sola no alcanza: un celador puede registrar una salida legitima a
    las 23:59:59 y quedaba marcada como automatica. El cierre lo inserta una
    tarea programada, sin usuario que lo respalde, asi que la ausencia de
    operador es lo que de verdad lo identifica.
    """
    if momento is None or momento.time() != HORA_CIERRE_AUTOMATICO:
        return False
    return getattr(acceso, 'operador_id', None) is None


def dias_con_marca(entrada, salida):
    """Dias con presencia comprobada de un movimiento.

    Cuenta el dia de la entrada y el de la salida. Quien entra el lunes a las
    22:00 y sale el martes a las 06:00 estuvo dentro de la sede los dos dias;
    fechar el movimiento solo por la entrada le anotaba una falta al martes
    por cada noche trabajada.

    Los dias intermedios de un movimiento larguisimo NO se cuentan: si entre
    la entrada y la salida hay una semana, lo que falta son registros, y dar
    por asistidos dias sin ninguna marca seria inventar presencia.
    """
    dias = set()
    if entrada is not None:
        dias.add(entrada.date())
    if salida is not None:
        dias.add(salida.date())
    return dias


def emparejar(accesos, catalogo_equipos, hoy):
    """Empareja Entrada -> Salida en orden cronologico.

    Casos que hay que soportar porque ocurren de verdad:
    - entrada sin salida (la persona sigue adentro, o nunca se registro),
    - dos entradas seguidas (la primera queda sin salida),
    - una salida sin entrada previa dentro del periodo consultado.
    """
    movimientos = []
    pendiente = None

    for acceso in accesos:
        momento = parsear_fecha_bd(acceso.fecha)
        if momento is None:
            continue
        equipos = equipos_de(acceso, catalogo_equipos)

        if acceso.tipo == 'Entrada':
            if pendiente is not None:
                movimientos.append(pendiente)
            pendiente = {
                'fecha': momento.date(),
                'entrada': momento,
                'salida': None,
                'equipos': equipos,
                'cierre_automatico': False,
                # La entrada existe: si falta algo, es la salida.
                'entrada_fuera_de_ventana': False,
            }
        elif acceso.tipo == 'Salida':
            if pendiente is None:
                # Salida huerfana: la entrada quedo fuera de la ventana leida.
                movimientos.append({
                    'fecha': momento.date(),
                    'entrada': None,
                    'salida': momento,
                    'equipos': equipos,
                    'cierre_automatico': es_cierre_automatico(acceso, momento),
                    'entrada_fuera_de_ventana': True,
                })
                continue
            pendiente['salida'] = momento
            pendiente['cierre_automatico'] = es_cierre_automatico(acceso, momento)
            # Los equipos se registran en la entrada; si la salida trae otros,
            # se suman sin duplicar para no perder informacion.
            for nombre in equipos:
                if nombre not in pendiente['equipos']:
                    pendiente['equipos'].append(nombre)
            movimientos.append(pendiente)
            pendiente = None

    if pendiente is not None:
        movimientos.append(pendiente)

    for movimiento in movimientos:
        entrada, salida = movimiento['entrada'], movimiento['salida']
        movimiento['permanencia_minutos'] = (
            int((salida - entrada).total_seconds() // 60)
            if entrada and salida else None)
        movimiento['dias'] = sorted(dias_con_marca(entrada, salida))
        movimiento['abierto'] = False

    # Una entrada de hoy sin salida es alguien que sigue adentro, no un
    # registro incompleto. Solo puede estarlo el ULTIMO movimiento: una
    # entrada seguida de otra entrada si es una anomalia real, aunque sea de
    # hoy, porque la persona volvio a entrar sin haber salido.
    if movimientos:
        ultimo = movimientos[-1]
        ultimo['abierto'] = (ultimo['salida'] is None
                             and ultimo['entrada'] is not None
                             and ultimo['entrada'].date() >= hoy)
    return movimientos


def recortar_al_rango(movimientos, fecha_inicio, fecha_fin):
    """Deja solo los movimientos que tocan el rango pedido.

    Se ejecuta DESPUES de emparejar (ver MARGEN_EMPAREJADO): primero se arma
    la pareja completa con el margen, y solo entonces se descarta lo que
    quedo fuera. Al reves, el corte partia parejas por la mitad.
    """
    dentro = []
    for movimiento in movimientos:
        if not any(fecha_inicio <= dia <= fecha_fin
                   for dia in movimiento['dias']):
            continue
        entrada, salida = movimiento['entrada'], movimiento['salida']
        movimiento['entrada_previa_al_rango'] = (
            entrada is not None and entrada.date() < fecha_inicio)
        movimiento['salida_posterior_al_rango'] = (
            salida is not None and salida.date() > fecha_fin)
        dentro.append(movimiento)
    return dentro


def dias_esperados(fecha_inicio, fecha_fin, solo_habiles=True, hoy=None):
    """Dias del periodo en los que se esperaba asistencia.

    No se cuentan dias futuros: faltar a un dia que todavia no llega no es
    una falta. Por defecto solo lunes a viernes, que es cuando hay formacion.
    """
    limite = min(fecha_fin, hoy or get_colombia_time().date())
    dias = []
    actual = fecha_inicio
    while actual <= limite:
        if not solo_habiles or actual.weekday() < 5:
            dias.append(actual)
        actual += timedelta(days=1)
    return dias


def ventana_exigible(persona, fecha_inicio, fecha_fin, primer_acceso, hoy):
    """Recorta el rango pedido al periodo en que la persona SI debia asistir.

    El rango del formulario es una pregunta, no un contrato: un aprendiz
    matriculado hace un mes, consultado desde enero, salia con 8,7% de
    asistencia y 157 faltas por dias en los que ni siquiera pertenecia al
    centro. Un egresado seguia acumulando faltas despues de terminar.

    No existe columna de fecha de vinculacion (ver el reporte): se usa como
    aproximacion la fecha del primer acceso registrado de la persona, y la
    fecha de finalizacion de su ficha para el otro extremo. Devuelve
    (inicio, fin, motivos) donde `motivos` explica en la interfaz por que el
    periodo evaluado no es el que se pidio.
    """
    motivos = []
    inicio, fin = fecha_inicio, fecha_fin

    if primer_acceso is not None and primer_acceso > inicio:
        inicio = primer_acceso
        motivos.append('vinculacion')

    ficha = getattr(persona, 'ficha_ref', None)
    finalizacion = getattr(ficha, 'fecha_finalizacion', None) if ficha else None
    if finalizacion is not None and finalizacion < fin:
        fin = finalizacion
        motivos.append('fin_de_ficha')

    if hoy < fin:
        fin = hoy

    return inicio, fin, motivos


def dia_mas_faltado(esperados, faltados):
    """Dia de la semana con mayor TASA de inasistencia, o None.

    Comparar conteos brutos medía el calendario, no la conducta: en 30 dias
    hay cinco lunes y cuatro miercoles, asi que quien no asiste nunca salia
    siempre con "Lunes". Se divide entre las veces que ese dia ocurrio, se
    exige un minimo de oportunidades antes de afirmar un patron, y un empate
    se declara empate en vez de devolver el primero de la lista.

    Se usa Fraction y no float para que 2/4 y 3/6 empaten de verdad; con
    coma flotante el empate se decidiria por error de redondeo.
    """
    oportunidades = {}
    for dia in esperados:
        etiqueta = DIAS_SEMANA[dia.weekday()]
        oportunidades[etiqueta] = oportunidades.get(etiqueta, 0) + 1

    faltas = {}
    for dia in faltados:
        etiqueta = DIAS_SEMANA[dia.weekday()]
        faltas[etiqueta] = faltas.get(etiqueta, 0) + 1

    detalle = {etiqueta: {
        'faltas': faltas.get(etiqueta, 0),
        'oportunidades': total,
        'tasa': round(faltas.get(etiqueta, 0) * 100 / total, 1),
    } for etiqueta, total in oportunidades.items()}

    tasas = {etiqueta: Fraction(faltas.get(etiqueta, 0), total)
             for etiqueta, total in oportunidades.items()
             if total >= MINIMO_OPORTUNIDADES_DIA}

    if not tasas:
        return None, [], 'datos_insuficientes', detalle

    mayor = max(tasas.values())
    if mayor == 0:
        return None, [], 'sin_faltas', detalle

    empatados = sorted((etiqueta for etiqueta, tasa in tasas.items()
                        if tasa == mayor),
                       key=DIAS_SEMANA.index)
    if len(empatados) > 1:
        return None, empatados, 'empate', detalle
    return empatados[0], [], None, detalle


def resumir(movimientos, esperados, motivos_ventana):
    """Resumen de asistencia de una persona sobre el periodo exigible."""
    conjunto_esperados = set(esperados)

    con_marca = set()
    for movimiento in movimientos:
        con_marca.update(movimiento['dias'])

    asistidos = sorted(d for d in con_marca if d in conjunto_esperados)
    # Asistencias reales que caen fuera del calendario evaluado (tipicamente
    # fin de semana con `solo_habiles`). No entran al porcentaje --sumarlas
    # solo al numerador daba 140% de asistencia-- pero tampoco se ocultan.
    fuera_de_computo = sorted(d for d in con_marca if d not in conjunto_esperados)
    faltados = [d for d in esperados if d not in con_marca]

    dia_peor, empate, motivo, detalle = dia_mas_faltado(esperados, faltados)

    minutos = [m['permanencia_minutos'] for m in movimientos
               if m['permanencia_minutos'] is not None]

    # Solo es anomalia de la persona la entrada sin salida que ya no puede
    # cerrarse: ni la que sigue abierta hoy, ni la salida cuya entrada quedo
    # fuera de la ventana leida.
    sin_salida = sum(1 for m in movimientos
                     if m['salida'] is None and not m['abierto'])

    return {
        'dias_asistidos': asistidos,
        'total_dias_asistidos': len(asistidos),
        'dias_fuera_de_computo': fuera_de_computo,
        'total_dias_fuera_de_computo': len(fuera_de_computo),
        'dias_faltados': faltados,
        'total_dias_faltados': len(faltados),
        'total_dias_esperados': len(esperados),
        # None, no 0.0: sin dias exigibles no hay porcentaje que mostrar, y
        # un "0%" se lee como inasistencia total.
        'porcentaje_asistencia': (round(len(asistidos) * 100 / len(esperados), 1)
                                  if esperados else None),
        'periodo_evaluado_inicio': esperados[0] if esperados else None,
        'periodo_evaluado_fin': esperados[-1] if esperados else None,
        'motivos_ventana': motivos_ventana,
        'faltas_por_dia_semana': {e: d['faltas'] for e, d in detalle.items()
                                  if d['faltas']},
        'detalle_dias_semana': detalle,
        'dia_mas_faltado': dia_peor,
        'dias_mas_faltados_empatados': empate,
        'motivo_sin_dia_mas_faltado': motivo,
        'total_movimientos': len(movimientos),
        'sin_salida': sin_salida,
        'abiertos': sum(1 for m in movimientos if m['abierto']),
        'entradas_fuera_de_ventana': sum(1 for m in movimientos
                                         if m['entrada_fuera_de_ventana']),
        'promedio_permanencia_minutos': (round(sum(minutos) / len(minutos))
                                         if minutos else None),
    }
