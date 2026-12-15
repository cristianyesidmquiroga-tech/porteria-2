"""Pruebas del historial de ingresos por persona.

Cubren lo que puede romperse en silencio: los permisos a nivel de objeto (un
aprendiz mirando el historial de otro), el emparejado entrada/salida cuando
faltan registros, la contaminacion entre entidades por el referencia_id
polimorfico, y --sobre todo-- las tres cifras con las que la institucion toma
decisiones sobre una persona: porcentaje de asistencia, total de faltas y dia
que mas falta. Cada una tuvo un defecto medido en produccion y cada uno tiene
su prueba en test_historial_calculos.py.
"""
from datetime import date, datetime, timedelta

from app import db
from app.models.entidades import Equipo
from app.routes.porteria import historial_persona as modulo
from app.routes.porteria.historial_persona import construir_historial
from app.utils import get_colombia_time

from .historial_ayudas import HOY, acceso, anclar_vinculacion, bloques, entrar, jornada

RUTA = '/porteria/historial-persona'
RUTA_API = '/porteria/api/historial-persona'


class TestPermisos:
    def test_aprendiz_ve_su_propio_historial(self, client, crear_usuario):
        aprendiz = crear_usuario(correo='aprendiz@sena.edu.co', cargo='Aprendiz')
        entrar(client, aprendiz)
        respuesta = client.get(f'{RUTA}?usuario_id={aprendiz.id}')
        assert respuesta.status_code == 200

    def test_aprendiz_no_ve_el_historial_de_otro(self, client, crear_usuario):
        aprendiz = crear_usuario(correo='aprendiz@sena.edu.co', cargo='Aprendiz')
        otro = crear_usuario(correo='otro@sena.edu.co', cargo='Aprendiz',
                             documento='999999')
        entrar(client, aprendiz)
        respuesta = client.get(f'{RUTA}?usuario_id={otro.id}',
                               follow_redirects=False)
        assert respuesta.status_code == 302
        assert '/usuarios/profile' in respuesta.headers['Location']

    def test_api_niega_con_403_el_historial_ajeno(self, client, crear_usuario):
        aprendiz = crear_usuario(correo='aprendiz@sena.edu.co', cargo='Aprendiz')
        otro = crear_usuario(correo='otro@sena.edu.co', cargo='Aprendiz',
                             documento='999999')
        entrar(client, aprendiz)
        respuesta = client.get(f'{RUTA_API}?usuario_id={otro.id}')
        assert respuesta.status_code == 403

    def test_aprendiz_no_puede_listar_una_ficha_completa(self, client, crear_usuario):
        """Filtrar por ficha no debe ser un rodeo para ver a los demas."""
        aprendiz = crear_usuario(correo='aprendiz@sena.edu.co', cargo='Aprendiz',
                                 ficha='2758899')
        crear_usuario(correo='otro@sena.edu.co', cargo='Aprendiz',
                      documento='999999', ficha='2758899')
        entrar(client, aprendiz)
        respuesta = client.get(f'{RUTA_API}?ficha=2758899')
        assert respuesta.status_code == 200
        personas = respuesta.get_json()['personas']
        assert [p['id'] for p in personas] == [aprendiz.id]

    def test_celador_consulta_a_cualquiera(self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        aprendiz = crear_usuario(correo='aprendiz@sena.edu.co', cargo='Aprendiz')
        entrar(client, celador)
        respuesta = client.get(f'{RUTA_API}?usuario_id={aprendiz.id}')
        assert respuesta.status_code == 200
        assert respuesta.get_json()['personas'][0]['id'] == aprendiz.id

    def test_instructor_consulta_su_ficha(self, client, crear_usuario):
        instructor = crear_usuario(correo='instructor@sena.edu.co',
                                   cargo='Instructor', documento='555555')
        crear_usuario(correo='ap1@sena.edu.co', cargo='Aprendiz',
                      documento='111111', ficha='2758899')
        crear_usuario(correo='ap2@sena.edu.co', cargo='Aprendiz',
                      documento='222222', ficha='2758899')
        entrar(client, instructor)
        respuesta = client.get(f'{RUTA_API}?ficha=2758899')
        assert respuesta.status_code == 200
        assert len(respuesta.get_json()['personas']) == 2

    def test_anonimo_es_redirigido_al_login(self, client):
        respuesta = client.get(RUTA, follow_redirects=False)
        assert respuesta.status_code == 302
        assert '/auth/login' in respuesta.headers['Location']


class TestEmparejado:
    def test_entrada_y_salida_se_emparejan_con_permanencia(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date()
        acceso(persona.id, 'Entrada', datetime.combine(dia, datetime.min.time())
                .replace(hour=7))
        acceso(persona.id, 'Salida', datetime.combine(dia, datetime.min.time())
                .replace(hour=12, minute=30))
        db.session.commit()

        movimientos = bloques([persona], dia, dia)[0]['movimientos']
        assert len(movimientos) == 1
        assert movimientos[0]['permanencia_minutos'] == 330
        assert movimientos[0]['salida'].hour == 12

    def test_entrada_de_hoy_sin_salida_es_alguien_que_sigue_adentro(
            self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date()
        acceso(persona.id, 'Entrada',
                datetime.combine(dia, datetime.min.time()).replace(hour=8))
        db.session.commit()

        bloque = bloques([persona], dia, dia)[0]
        assert len(bloque['movimientos']) == 1
        assert bloque['movimientos'][0]['salida'] is None
        assert bloque['movimientos'][0]['abierto'] is True
        # No es una anomalia de la persona: todavia no le toca salir.
        assert bloque['resumen']['sin_salida'] == 0
        assert bloque['resumen']['abiertos'] == 1

    def test_entrada_antigua_sin_salida_si_es_anomalia(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date() - timedelta(days=10)
        acceso(persona.id, 'Entrada',
                datetime.combine(dia, datetime.min.time()).replace(hour=8))
        db.session.commit()

        resumen = bloques([persona], dia, dia)[0]['resumen']
        assert resumen['sin_salida'] == 1
        assert resumen['abiertos'] == 0

    def test_dos_entradas_seguidas_dejan_la_primera_sin_salida(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date()
        base = datetime.combine(dia, datetime.min.time())
        acceso(persona.id, 'Entrada', base.replace(hour=7))
        acceso(persona.id, 'Entrada', base.replace(hour=9))
        acceso(persona.id, 'Salida', base.replace(hour=11))
        db.session.commit()

        bloque = bloques([persona], dia, dia)[0]
        movimientos = bloque['movimientos']
        assert len(movimientos) == 2
        assert movimientos[0]['salida'] is None
        assert movimientos[1]['permanencia_minutos'] == 120
        # Volver a entrar sin haber salido si es un registro incompleto real,
        # aunque sea de hoy: solo el ULTIMO movimiento puede estar abierto.
        assert bloque['resumen']['sin_salida'] == 1

    def test_salida_sin_entrada_previa_se_conserva(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date()
        acceso(persona.id, 'Salida',
                datetime.combine(dia, datetime.min.time()).replace(hour=6))
        db.session.commit()

        movimientos = bloques([persona], dia, dia)[0]['movimientos']
        assert len(movimientos) == 1
        assert movimientos[0]['entrada'] is None
        assert movimientos[0]['salida'].hour == 6
        assert movimientos[0]['entrada_fuera_de_ventana'] is True

    def test_equipos_se_traducen_a_nombres_y_toleran_borrados(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        portatil = Equipo(nombre='Portatil Lenovo', tipo='Portátil',
                          usuario_id=persona.id)
        db.session.add(portatil)
        db.session.commit()

        dia = get_colombia_time().date()
        acceso(persona.id, 'Entrada',
                datetime.combine(dia, datetime.min.time()).replace(hour=7),
                equipos_str=f'{portatil.id},9999')
        db.session.commit()

        equipos = bloques([persona], dia, dia)[0]['movimientos'][0]['equipos']
        assert 'Portatil Lenovo' in equipos
        assert any('9999' in nombre for nombre in equipos)


class TestCierreAutomatico:
    def test_cierre_de_medianoche_sin_operador_se_marca(self, app, crear_usuario):
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date()
        base = datetime.combine(dia, datetime.min.time())
        acceso(persona.id, 'Entrada', base.replace(hour=7))
        acceso(persona.id, 'Salida',
                base.replace(hour=23, minute=59, second=59))
        db.session.commit()

        movimiento = bloques([persona], dia, dia)[0]['movimientos'][0]
        assert movimiento['cierre_automatico'] is True

    def test_salida_real_a_las_2359_no_es_cierre_automatico(self, app, crear_usuario):
        """La hora sola no distingue: el cierre lo delata la falta de operador."""
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date()
        base = datetime.combine(dia, datetime.min.time())
        acceso(persona.id, 'Entrada', base.replace(hour=7),
                operador_id=celador.id)
        acceso(persona.id, 'Salida',
                base.replace(hour=23, minute=59, second=59),
                operador_id=celador.id)
        db.session.commit()

        movimiento = bloques([persona], dia, dia)[0]['movimientos'][0]
        assert movimiento['cierre_automatico'] is False


class TestAislamientoDeEntidades:
    def test_no_se_mezclan_accesos_de_visitantes(self, app, crear_usuario):
        """referencia_id es polimorfico: el visitante N no es el usuario N."""
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        dia = get_colombia_time().date()
        base = datetime.combine(dia, datetime.min.time())
        acceso(persona.id, 'Entrada', base.replace(hour=7))
        # Mismo referencia_id, otra entidad: no debe aparecer en el historial.
        acceso(persona.id, 'Entrada', base.replace(hour=8),
                tipo_referencia='Visitante')
        acceso(persona.id, 'Entrada', base.replace(hour=9),
                tipo_referencia='Vehiculo')
        db.session.commit()

        movimientos = bloques([persona], dia, dia)[0]['movimientos']
        assert len(movimientos) == 1
        assert movimientos[0]['entrada'].hour == 7

    def test_los_accesos_no_se_cruzan_entre_personas(self, app, crear_usuario):
        ana = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz',
                            documento='111111')
        luis = crear_usuario(correo='luis@sena.edu.co', cargo='Aprendiz',
                             documento='222222')
        dia = get_colombia_time().date()
        base = datetime.combine(dia, datetime.min.time())
        acceso(ana.id, 'Entrada', base.replace(hour=7))
        acceso(luis.id, 'Entrada', base.replace(hour=8))
        acceso(luis.id, 'Salida', base.replace(hour=10))
        db.session.commit()

        datos = {b['persona'].id: b for b in bloques([ana, luis], dia, dia)}
        assert datos[ana.id]['movimientos'][0]['salida'] is None
        assert datos[luis.id]['movimientos'][0]['permanencia_minutos'] == 120


class TestCortesDelRango:
    """El filtro de fechas no puede fabricar anomalias de la persona."""

    def test_entrada_el_ultimo_dia_conserva_su_salida(self, app, crear_usuario):
        celador = crear_usuario(correo='noct@sena.edu.co', cargo='Celador',
                                documento='777001')
        acceso(celador.id, 'Entrada', datetime(2026, 8, 7, 22, 0))
        acceso(celador.id, 'Salida', datetime(2026, 8, 8, 6, 0))
        db.session.commit()

        bloque = bloques([celador], date(2026, 8, 3), date(2026, 8, 7),
                          hoy=HOY)[0]
        movimiento = bloque['movimientos'][0]
        assert movimiento['salida'] is not None
        assert movimiento['permanencia_minutos'] == 480
        assert movimiento['salida_posterior_al_rango'] is True
        # La anomalia "sin salida registrada" la fabricaba el corte del rango.
        assert bloque['resumen']['sin_salida'] == 0

    def test_salida_el_primer_dia_conserva_su_entrada(self, app, crear_usuario):
        celador = crear_usuario(correo='noct@sena.edu.co', cargo='Celador',
                                documento='777001')
        acceso(celador.id, 'Entrada', datetime(2026, 8, 2, 22, 0))
        acceso(celador.id, 'Salida', datetime(2026, 8, 3, 6, 0))
        db.session.commit()

        movimiento = bloques([celador], date(2026, 8, 3), date(2026, 8, 7),
                              hoy=HOY)[0]['movimientos'][0]
        assert movimiento['entrada'] is not None
        assert movimiento['entrada_fuera_de_ventana'] is False
        assert movimiento['entrada_previa_al_rango'] is True

    def test_movimiento_totalmente_fuera_del_rango_no_se_cuela(
            self, app, crear_usuario):
        """El margen sirve para emparejar, no para ampliar lo que se muestra."""
        persona = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz')
        jornada(persona.id, date(2026, 8, 8))  # un dia despues del rango
        db.session.commit()

        bloque = bloques([persona], date(2026, 8, 3), date(2026, 8, 7),
                          hoy=HOY)[0]
        assert bloque['movimientos'] == []


class TestTopesDeCarga:
    """El contenedor tiene 1 GB y un solo proceso: una consulta no puede tumbarlo."""

    def test_rango_demasiado_amplio_se_recorta_y_se_avisa(self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        entrar(client, celador)
        respuesta = client.get(
            f'{RUTA_API}?usuario_id={celador.id}'
            '&fecha_inicio=2025-01-01&fecha_fin=2026-08-28')
        assert respuesta.status_code == 200
        cuerpo = respuesta.get_json()
        assert cuerpo['rango_recortado'] is True
        inicio = date.fromisoformat(cuerpo['fecha_inicio'])
        fin = date.fromisoformat(cuerpo['fecha_fin'])
        assert (fin - inicio).days + 1 == modulo.MAXIMO_DIAS_RANGO

    def test_rango_normal_no_se_recorta(self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        entrar(client, celador)
        respuesta = client.get(
            f'{RUTA_API}?usuario_id={celador.id}'
            '&fecha_inicio=2026-08-01&fecha_fin=2026-08-28')
        assert respuesta.get_json()['rango_recortado'] is False

    def test_exceso_de_accesos_deja_personas_fuera_en_vez_de_traerlas_a_medias(
            self, app, crear_usuario, monkeypatch):
        monkeypatch.setattr(modulo, 'MAXIMO_ACCESOS', 2)
        ana = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz',
                            documento='111111', nombre='Ana')
        luis = crear_usuario(correo='luis@sena.edu.co', cargo='Aprendiz',
                             documento='222222', nombre='Luis')
        jornada(ana.id, date(2026, 8, 3))
        jornada(luis.id, date(2026, 8, 3))
        db.session.commit()

        historial = construir_historial([ana, luis], date(2026, 8, 3),
                                        date(2026, 8, 7), hoy=HOY)
        assert historial['truncado'] is True
        assert [p.id for p in historial['omitidas']] == [luis.id]
        assert [b['persona'].id for b in historial['bloques']] == [ana.id]


class TestVista:
    def test_sin_filtros_muestra_el_formulario_vacio(self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        entrar(client, celador)
        respuesta = client.get(RUTA)
        assert respuesta.status_code == 200
        assert 'Historial de ingresos' in respuesta.get_data(as_text=True)

    def test_la_pagina_muestra_el_nombre_y_los_equipos(self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        ana = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz',
                            documento='111111', nombre='Ana Rodriguez')
        equipo = Equipo(nombre='Portatil Dell', usuario_id=ana.id)
        db.session.add(equipo)
        db.session.commit()

        base = datetime.combine(date(2026, 8, 3), datetime.min.time())
        acceso(ana.id, 'Entrada', base.replace(hour=7),
                equipos_str=str(equipo.id))
        acceso(ana.id, 'Salida', base.replace(hour=12))
        db.session.commit()

        entrar(client, celador)
        html = client.get(f'{RUTA}?usuario_id={ana.id}'
                          '&fecha_inicio=2026-08-03&fecha_fin=2026-08-07').get_data(as_text=True)
        assert 'Ana Rodriguez' in html
        assert 'Portatil Dell' in html
        assert 'Periodo evaluado para esta persona' in html

    def test_la_pagina_no_pinta_un_porcentaje_sin_dias_exigibles(
            self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        ana = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz',
                            documento='111111', nombre='Ana Rodriguez')
        jornada(ana.id, get_colombia_time().date())
        db.session.commit()

        entrar(client, celador)
        futuro = get_colombia_time().date() + timedelta(days=10)
        html = client.get(
            f'{RUTA}?usuario_id={ana.id}'
            f'&fecha_inicio={futuro.isoformat()}'
            f'&fecha_fin={(futuro + timedelta(days=4)).isoformat()}'
        ).get_data(as_text=True)
        assert 'Sin días exigibles en el periodo' in html

    def test_la_pagina_explica_el_empate_en_vez_de_afirmar_un_dia(
            self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        ana = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz',
                            documento='111111', nombre='Ana Rodriguez')
        anclar_vinculacion(ana.id)
        db.session.commit()

        entrar(client, celador)
        html = client.get(f'{RUTA}?usuario_id={ana.id}'
                          '&fecha_inicio=2026-08-03&fecha_fin=2026-08-21'
                          ).get_data(as_text=True)
        assert 'Sin día destacado: empatan' in html

    def test_la_pagina_avisa_cuando_recorta_el_rango(self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        entrar(client, celador)
        html = client.get(f'{RUTA}?usuario_id={celador.id}'
                          '&fecha_inicio=2025-01-01&fecha_fin=2026-08-28'
                          ).get_data(as_text=True)
        assert f'se limitó a {modulo.MAXIMO_DIAS_RANGO} días' in html

    def test_la_pagina_avisa_de_las_personas_no_analizadas(
            self, client, crear_usuario, monkeypatch):
        monkeypatch.setattr(modulo, 'MAXIMO_ACCESOS', 2)
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        ana = crear_usuario(correo='ana@sena.edu.co', cargo='Aprendiz',
                            documento='111111', nombre='Ana Rodriguez',
                            ficha='2758899')
        luis = crear_usuario(correo='luis@sena.edu.co', cargo='Aprendiz',
                             documento='222222', nombre='Luis Perez',
                             ficha='2758899')
        jornada(ana.id, get_colombia_time().date())
        jornada(luis.id, get_colombia_time().date())
        db.session.commit()

        entrar(client, celador)
        html = client.get(f'{RUTA}?ficha=2758899').get_data(as_text=True)
        assert 'quedaron sin analizar' in html
        assert 'Luis Perez' in html

    def test_rango_de_fechas_invertido_no_rompe_la_vista(self, client, crear_usuario):
        celador = crear_usuario(correo='celador@sena.edu.co', cargo='Celador',
                                documento='777777')
        entrar(client, celador)
        respuesta = client.get(
            f'{RUTA_API}?usuario_id={celador.id}'
            '&fecha_inicio=2026-08-30&fecha_fin=2026-08-01')
        assert respuesta.status_code == 200
        cuerpo = respuesta.get_json()
        assert cuerpo['fecha_inicio'] == '2026-08-01'
        assert cuerpo['fecha_fin'] == '2026-08-30'
