"""Fechas, atribuciones y distribución: sin servicios ni publicaciones."""
import copy
import pytest

from app.fechas_noticias import fecha_absoluta, normalizar_fechas_publicas, preparar_fechas, publicacion_html
from app.noticias_contexto import plan_contexto, slides_contexto
from app.trazabilidad_noticias import errores_trazabilidad
from test_trazabilidad_noticias import trazada, FUENTE


@pytest.mark.parametrize('referencia,publicacion,esperado', [
    ('Monday', '2026-11-04', '2 de noviembre de 2026'),
    ('Wednesday', '2026-11-04', '4 de noviembre de 2026'),
    ('ayer', '2026-01-01', '31 de diciembre de 2025'),
    ('lunes', '2026-03-01', '23 de febrero de 2026'),
    ('Monday', '', ''),
])
def test_fecha_solo_con_publicacion(referencia, publicacion, esperado):
    assert fecha_absoluta(referencia, publicacion) == esperado


def test_fecha_ambigua_se_omite_y_deja_log(caplog):
    fuente = preparar_fechas('The report was released last Monday.', '2026-11-04')
    assert 'FECHA_DERIVADA:' not in fuente
    data = normalizar_fechas_publicas({'fecha_reporte': {'fecha': 'Monday'}}, fuente)
    assert data['fecha_reporte'] is None
    assert 'ambigua' in caplog.text and 'no resuelta' in caplog.text


def test_fecha_derivada_guarda_evidencia_y_no_cambia_citas():
    fuente = preparar_fechas(FUENTE, '2026-11-04')
    original = {'fecha_reporte': {'fecha': 'Monday'}, 'afirmaciones': [
        {'texto': 'Comunicado del Wednesday', 'cita_literal_de_la_fuente': 'statement Wednesday'}]}
    salida = normalizar_fechas_publicas(copy.deepcopy(original), fuente)
    assert salida['fecha_reporte']['fecha'] == '2 de noviembre de 2026'
    assert '4 de noviembre' in salida['afirmaciones'][0]['texto']
    assert salida['afirmaciones'][0]['cita_literal_de_la_fuente'] == 'statement Wednesday'


def test_fecha_inventada_no_pasa_por_tener_numeros_presentes():
    data = trazada()
    data['fecha_reporte'] = {'fecha': '4 de diciembre de 2026', 'quien_reporto': 'ZachXBT'}
    errors = errores_trazabilidad(data, preparar_fechas(FUENTE, '2026-11-04'))
    assert any('fecha 4 de diciembre' in e for e in errors)


def test_declaracion_de_perdida_no_es_estimacion():
    data = trazada()
    data['afirmaciones'].append({'campo': 'lo_que_no_podemos_concluir',
        'texto': 'No está establecida la pérdida final.', 'atribucion': 'estimación de la fuente',
        'cita_literal_de_la_fuente': 'It said the ultimate loss wasn’t established', 'estado': 'no_confirmado'})
    assert any('declaración de la entidad' in e for e in errores_trazabilidad(data, FUENTE))


def test_impacto_primero_y_cada_hecho_una_vez():
    data = {'portada_titulo': 'Acme: incidente', 'resumen_hallazgo': 'Resumen del incidente',
            'detalle_analisis': 'Detalles del incidente', 'impacto_declarado': 'Cuentas no afectadas.',
            'afirmaciones': [{'campo': field, 'texto': text, 'atribucion': 'según el banco'} for field, text in [
                ('impacto_declarado', 'Cuentas no afectadas.'), ('comunicado_oficial', 'Comunicado el 4 de noviembre.'),
                ('hecho_documentado', 'Acceso por plataforma.'), ('detalle_analisis', 'Transferencias desde la cuenta propia.'),
                ('activos_recuperados', 'Activos congelados.'), ('colaboracion_autoridades', 'Colaboración judicial.')]]}
    plan = plan_contexto(data)
    assert plan['scope'][0]['text'] == data['impacto_declarado']
    all_text = [item['text'] for group in ('scope', 'known', 'unknown', 'followup') for item in plan[group]]
    assert len(all_text) == len(set(all_text))
    assert len(slides_contexto(data)) == 4
    data['impacto_declarado'] = ''
    assert len(slides_contexto(data)) == 3
    assert 'no declara' in plan_contexto(data)['unknown'][0]['text']


def test_publicacion_no_es_fecha_modificada():
    assert publicacion_html('<script type="application/ld+json">{"@type":"Article","dateModified":"2026-11-08", "datePublished":"2026-11-04T19:01:55.193Z"}</script>') == '2026-11-04'
    assert publicacion_html('{"dateModified":"2026-11-08"}') == ''


def test_impacto_ausente_con_fuente_explicita_se_bloquea():
    data = trazada()
    errors = errores_trazabilidad(data, FUENTE + ' The statement stressed customer accounts were not accessed.')
    assert any('no omitas impacto_declarado' in e for e in errors)


def test_no_toma_fechas_de_json_en_texto_sin_metadata_de_articulo():
    assert publicacion_html('{"datePublished":"2026-11-04"}') == ''


def test_fecha_de_reporte_no_es_estimacion_del_investigador():
    data = trazada()
    claim = next(c for c in data['afirmaciones'] if c['campo'] == 'nota_vigencia')
    claim['atribucion'] = 'estimación de ZachXBT'
    assert any('no es estimación' in e for e in errores_trazabilidad(data, FUENTE))


def test_no_hay_tarjeta_vacia_de_comunicado_y_se_reutilizan_hechos():
    data = {'portada_titulo':'Acme: incidente', 'resumen_hallazgo':'Resumen del incidente', 'detalle_analisis':'Detalle',
            'impacto_declarado':'Sin impacto en cuentas.', 'afirmaciones':[
            {'campo':'impacto_declarado','texto':'Sin impacto en cuentas.','atribucion':'según el banco'},
            {'campo':'comunicado_oficial','texto':'Comunicado el 4 de noviembre.','atribucion':'según la fuente'},
            {'campo':'activos_recuperados','texto':'Activos congelados.','atribucion':'según el banco'}]}
    plan=plan_contexto(data)
    assert plan['scope'][1]['text']=='Activos congelados.'
    assert plan['scope'][1]['attribution']=='según el banco'
    assert not plan['followup']
    assert not any('Comunicado' in i['text'] for group in ('scope','known','unknown','followup') for i in plan[group])
    data['afirmaciones'].pop()
    assert len(slides_contexto(data))==3
    assert plan_contexto(data)['known'][0]['text']=='Sin impacto en cuentas.'


def test_cierre_editorial_opcional_no_cambia_registros_anteriores():
    from app.alertas_v3 import AnalisisAlerta, a_datos_publicacion
    from test_noticias_informativas import informativa
    old=AnalisisAlerta(**informativa())
    assert old.lectura_cyberpulse=='' and old.pregunta_cierre==''
    assert 'lectura_cyberpulse' not in a_datos_publicacion(old,'Acme','https://example.org')['alerta']
    new=AnalisisAlerta(**informativa(),lectura_cyberpulse='Mi lectura.',pregunta_cierre='¿Qué opinas?')
    assert a_datos_publicacion(new,'Acme','https://example.org')['alerta']['pregunta_cierre']=='¿Qué opinas?'
