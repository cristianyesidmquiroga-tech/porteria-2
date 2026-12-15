"""Pruebas de las cifras de asistencia del historial por persona: dias
asistidos y faltados, ventana exigible, turno nocturno, porcentaje y dia que
mas falta.
"""
from datetime import date, datetime, timedelta

import pytest

from app import db
from app.models.fichas import Ficha
from app.routes.porteria.historial_persona import dias_esperados
from app.utils import get_colombia_time

from .historial_ayudas import HOY, acceso, anclar_vinculacion, bloques, jornada


class TestDiasAsistidosYFaltados:
    def test_dias_esperados_solo_cuenta_habiles_y_no_el_futuro(self):
        # Lunes 2026-08-24 .. domingo 2026-08-30; "hoy" es el jueves 27.
        habiles = dias_esperados(date(2026, 8, 24), date(2026, 8, 30),
                                 solo_habiles=True, hoy=date(2026, 8, 27))
        assert habiles == [date(2026, 8, 24), date(2026, 8, 25),
                           date(2026, 8, 26), date(2026, 8, 27)]

    def test_dias_esperados_puede_incluir_fin_de_semana(self):
        todos = dias_esperados(date(2026, 8, 29), date(2026, 8, 30),
                               solo_habiles=False, hoy=date(2026, 8, 31))
        assert todos == [date(2026, 8, 29), date(2026, 8, 30)]

    def test_asistencias_y_faltas_del_periodo(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        inicio, fin = date(2026, 8, 3), date(2026, 8, 9)  # lunes a domingo

        # Asiste el primer y el tercer dia del periodo.
        for desplazamiento in (0, 2):
            jornada(persona.id, inicio + timedelta(days=desplazamiento))
        db.session.commit()

        resumen = bloques([persona], inicio, fin, solo_habiles=False,
                           hoy=HOY)[0]['resumen']
        assert resumen['total_dias_esperados'] == 7
        assert resumen['total_dias_asistidos'] == 2
        assert resumen['total_dias_faltados'] == 5
        assert resumen['porcentaje_asistencia'] == pytest.approx(28.6)
        assert sum(resumen['faltas_por_dia_semana'].values()) == 5
        assert resumen['promedio_permanencia_minutos'] == 360

    def test_varias_entradas_el_mismo_dia_cuentan_un_solo_dia(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date()
        base = datetime.combine(dia, datetime.min.time())
        for hora_entrada, hora_salida in ((7, 9), (10, 12), (14, 16)):
            acceso(persona.id, 'Entrada', base.replace(hour=hora_entrada))
            acceso(persona.id, 'Salida', base.replace(hour=hora_salida))
        db.session.commit()

        resumen = bloques([persona], dia, dia, solo_habiles=False)[0]['resumen']
        assert resumen['total_movimientos'] == 3
        assert resumen['total_dias_asistidos'] == 1
        assert resumen['total_dias_faltados'] == 0

    def test_periodo_fuera_de_rango_no_trae_movimientos(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        antiguo = get_colombia_time().date() - timedelta(days=90)
        acceso(persona.id, 'Entrada',
                datetime.combine(antiguo, datetime.min.time()).replace(hour=7))
        db.session.commit()

        reciente = get_colombia_time().date()
        bloque = bloques([persona], reciente - timedelta(days=5), reciente)[0]
        assert bloque['movimientos'] == []
        assert bloque['resumen']['total_dias_asistidos'] == 0


class TestVentanaExigible:
    """Nadie falta antes de estar vinculado ni despues de terminar su ficha."""

    def test_aprendiz_recien_vinculado_con_asistencia_perfecta(
            self, app, crear_usuario):
        """El caso medido: 8,7% de asistencia y 157 faltas con asistencia perfecta.

        Se consulta desde el 1 de enero a alguien cuyo primer ingreso es del 3
        de agosto. Antes, `dias_esperados` se calculaba una sola vez sobre todo
        el rango y le anotaba una falta por cada dia habil en que ni siquiera
        pertenecia al centro.
        """
        persona = crear_usuario(correo='nuevo@sena.edu.co', cargo='Aprendiz')
        dia = date(2026, 8, 3)
        while dia <= date(2026, 8, 28):
            if dia.weekday() < 5:
                jornada(persona.id, dia, 7, 17)
            dia += timedelta(days=1)
        db.session.commit()

        resumen = bloques([persona], date(2026, 1, 1), date(2026, 8, 28),
                           hoy=HOY)[0]['resumen']
        assert resumen['total_dias_asistidos'] == 20
        assert resumen['total_dias_esperados'] == 20
        assert resumen['total_dias_faltados'] == 0
        assert resumen['porcentaje_asistencia'] == 100.0
        assert resumen['periodo_evaluado_inicio'] == date(2026, 8, 3)
        assert 'vinculacion' in resumen['motivos_ventana']

    def test_egresado_no_acumula_faltas_tras_terminar_su_ficha(
            self, app, crear_usuario):
        ficha = Ficha(numero='2758899', programa='ADSO',
                      fecha_finalizacion=date(2026, 8, 14))
        db.session.add(ficha)
        db.session.commit()
        persona = crear_usuario(correo='egresado@sena.edu.co', cargo='Aprendiz',
                                ficha='2758899', ficha_id=ficha.id)

        dia = date(2026, 8, 3)
        while dia <= date(2026, 8, 14):
            if dia.weekday() < 5:
                jornada(persona.id, dia)
            dia += timedelta(days=1)
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 31),
                           hoy=HOY)[0]['resumen']
        assert resumen['periodo_evaluado_fin'] == date(2026, 8, 14)
        assert resumen['total_dias_esperados'] == 10
        assert resumen['total_dias_faltados'] == 0
        assert 'fin_de_ficha' in resumen['motivos_ventana']

    def test_sin_ningun_ingreso_se_avisa_que_no_hay_referencia(
            self, app, crear_usuario):
        """Sin un solo acceso no hay forma de acotar: se dice, no se disimula."""
        persona = crear_usuario(correo='fantasma@sena.edu.co', cargo='Aprendiz')
        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 7),
                           hoy=HOY)[0]['resumen']
        assert 'sin_referencia_de_vinculacion' in resumen['motivos_ventana']
        assert resumen['total_dias_faltados'] == 5

    def test_periodo_anterior_a_la_vinculacion_no_da_porcentaje(
            self, app, crear_usuario):
        """Consultar enero de quien entro en agosto no es 0%, es 'sin datos'."""
        persona = crear_usuario(correo='nuevo@sena.edu.co', cargo='Aprendiz')
        jornada(persona.id, date(2026, 8, 3))
        db.session.commit()

        resumen = bloques([persona], date(2026, 1, 5), date(2026, 1, 9),
                           hoy=HOY)[0]['resumen']
        assert resumen['total_dias_esperados'] == 0
        assert resumen['total_dias_faltados'] == 0
        assert resumen['porcentaje_asistencia'] is None


class TestTurnoNocturno:
    """Un dia con presencia comprobada no puede figurar como falta."""

    def test_la_salida_de_madrugada_marca_asistido_ese_dia(
            self, app, crear_usuario):
        celador = crear_usuario(correo='noct@sena.edu.co', cargo='Celador',
                                documento='777001')
        # Entra el domingo a las 22:00 y sale el lunes a las 06:00.
        acceso(celador.id, 'Entrada', datetime(2026, 8, 2, 22, 0))
        acceso(celador.id, 'Salida', datetime(2026, 8, 3, 6, 0))
        db.session.commit()

        bloque = bloques([celador], date(2026, 8, 3), date(2026, 8, 3),
                          hoy=HOY)[0]
        movimiento = bloque['movimientos'][0]
        assert movimiento['dias'] == [date(2026, 8, 2), date(2026, 8, 3)]
        assert date(2026, 8, 3) in bloque['resumen']['dias_asistidos']
        assert bloque['resumen']['total_dias_faltados'] == 0

    def test_celador_nocturno_no_acumula_una_falta_por_noche(
            self, app, crear_usuario):
        """Antes se fechaba el movimiento por la entrada: el lunes salia falta."""
        celador = crear_usuario(correo='noct@sena.edu.co', cargo='Celador',
                                documento='777001')
        # Tres turnos domingo 22:00 -> lunes 06:00.
        for domingo in (date(2026, 8, 2), date(2026, 8, 9), date(2026, 8, 16)):
            acceso(celador.id, 'Entrada',
                    datetime.combine(domingo, datetime.min.time()).replace(hour=22))
            acceso(celador.id, 'Salida',
                    datetime.combine(domingo + timedelta(days=1),
                                     datetime.min.time()).replace(hour=6))
        db.session.commit()

        resumen = bloques([celador], date(2026, 8, 3), date(2026, 8, 21),
                           hoy=HOY)[0]['resumen']
        lunes = [date(2026, 8, 3), date(2026, 8, 10), date(2026, 8, 17)]
        assert all(dia in resumen['dias_asistidos'] for dia in lunes)
        assert not any(dia in resumen['dias_faltados'] for dia in lunes)
        assert resumen['faltas_por_dia_semana'].get('Lunes', 0) == 0
        # Las noches del domingo se ven, pero no entran al calculo habil.
        assert resumen['total_dias_fuera_de_computo'] == 3


class TestPorcentajeDeAsistencia:
    """Numerador y denominador tienen que hablar del mismo calendario."""

    def test_asistir_los_siete_dias_no_pasa_de_cien(self, app, crear_usuario):
        """Medido antes del arreglo: 140%."""
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        for desplazamiento in range(7):
            jornada(persona.id, date(2026, 8, 3) + timedelta(days=desplazamiento))
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 9),
                           solo_habiles=True, hoy=HOY)[0]['resumen']
        assert resumen['total_dias_esperados'] == 5
        assert resumen['total_dias_asistidos'] == 5
        assert resumen['porcentaje_asistencia'] == 100.0
        assert resumen['total_dias_fuera_de_computo'] == 2

    def test_asistir_solo_en_fin_de_semana_no_inventa_asistencia(
            self, app, crear_usuario):
        """Medido antes del arreglo: 40% de asistencia y 5 faltas sobre 5 dias."""
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        anclar_vinculacion(persona.id)
        jornada(persona.id, date(2026, 8, 8))   # sabado
        jornada(persona.id, date(2026, 8, 9))   # domingo
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 9),
                           solo_habiles=True, hoy=HOY)[0]['resumen']
        assert resumen['total_dias_esperados'] == 5
        assert resumen['total_dias_asistidos'] == 0
        assert resumen['total_dias_faltados'] == 5
        assert resumen['porcentaje_asistencia'] == 0.0
        # La asistencia real no se oculta, solo queda fuera del computo.
        assert resumen['dias_fuera_de_computo'] == [date(2026, 8, 8),
                                                    date(2026, 8, 9)]

    def test_contando_todos_los_dias_el_fin_de_semana_si_suma(
            self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        for desplazamiento in range(7):
            jornada(persona.id, date(2026, 8, 3) + timedelta(days=desplazamiento))
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 9),
                           solo_habiles=False, hoy=HOY)[0]['resumen']
        assert resumen['total_dias_esperados'] == 7
        assert resumen['porcentaje_asistencia'] == 100.0
        assert resumen['total_dias_fuera_de_computo'] == 0


class TestDiaMasFaltado:
    """Debe reflejar conducta, no cuantos lunes trae el calendario."""

    def test_usa_la_tasa_y_no_el_conteo_bruto(self, app, crear_usuario):
        """Lunes y miercoles empatan a 3 faltas, pero hay 4 lunes y 3 miercoles."""
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        anclar_vinculacion(persona.id)
        dia = date(2026, 8, 3)
        while dia <= date(2026, 8, 24):
            # Asiste martes, jueves y viernes; un solo lunes; ningun miercoles.
            if dia.weekday() in (1, 3, 4) or dia == date(2026, 8, 24):
                jornada(persona.id, dia)
            dia += timedelta(days=1)
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 24),
                           hoy=HOY)[0]['resumen']
        assert resumen['faltas_por_dia_semana']['Lunes'] == 3
        assert resumen['faltas_por_dia_semana']['Miercoles'] == 3
        assert resumen['detalle_dias_semana']['Lunes']['oportunidades'] == 4
        assert resumen['detalle_dias_semana']['Miercoles']['oportunidades'] == 3
        assert resumen['dia_mas_faltado'] == 'Miercoles'

    def test_quien_nunca_asiste_no_tiene_un_dia_peor(self, app, crear_usuario):
        """Antes salia siempre 'Lunes', que era el dia mas frecuente del mes."""
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        anclar_vinculacion(persona.id)
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 21),
                           hoy=HOY)[0]['resumen']
        assert resumen['total_dias_faltados'] == 15
        assert resumen['dia_mas_faltado'] is None
        assert resumen['motivo_sin_dia_mas_faltado'] == 'empate'
        assert len(resumen['dias_mas_faltados_empatados']) == 5

    def test_empate_entre_dos_dias_no_devuelve_el_primero(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        anclar_vinculacion(persona.id)
        dia = date(2026, 8, 3)
        while dia <= date(2026, 8, 21):
            # Falta todos los lunes y todos los miercoles, asiste el resto.
            if dia.weekday() in (1, 3, 4):
                jornada(persona.id, dia)
            dia += timedelta(days=1)
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 21),
                           hoy=HOY)[0]['resumen']
        assert resumen['dia_mas_faltado'] is None
        assert resumen['dias_mas_faltados_empatados'] == ['Lunes', 'Miercoles']

    def test_periodo_corto_no_afirma_un_patron(self, app, crear_usuario):
        """Con un solo lunes en el periodo, faltar a el no es una costumbre."""
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        anclar_vinculacion(persona.id)
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 7),
                           hoy=HOY)[0]['resumen']
        assert resumen['total_dias_faltados'] == 5
        assert resumen['dia_mas_faltado'] is None
        assert resumen['motivo_sin_dia_mas_faltado'] == 'datos_insuficientes'

    def test_sin_faltas_no_hay_dia_peor(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = date(2026, 8, 3)
        while dia <= date(2026, 8, 21):
            if dia.weekday() < 5:
                jornada(persona.id, dia)
            dia += timedelta(days=1)
        db.session.commit()

        resumen = bloques([persona], date(2026, 8, 3), date(2026, 8, 21),
                           hoy=HOY)[0]['resumen']
        assert resumen['dia_mas_faltado'] is None
        assert resumen['motivo_sin_dia_mas_faltado'] == 'sin_faltas'
