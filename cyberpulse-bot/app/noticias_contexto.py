"""Distribución de hechos; compartida por exportación y comprobación visual."""
import logging

LOG = logging.getLogger(__name__)


def plan_contexto(data):
    try:
        claims = {c['campo']: c for c in data.get('afirmaciones', []) if c.get('campo')}
        def items(fields):
            seen = set()
            result = []
            for field in fields:
                claim = claims.get(field)
                if claim and claim['texto'].casefold() not in seen:
                    seen.add(claim['texto'].casefold())
                    texto = claim['texto']
                    result.append({'text': texto[:1].upper() + texto[1:], 'attribution': claim['atribucion'], 'field': field})
            return result
        impact = items(['impacto_declarado']) if data.get('impacto_declarado') else []
        # Solo datos sustantivos con evidencia ya disponible, nunca tarjetas de fecha.
        replacement = items(['activos_recuperados'])[:1]
        scope = impact + replacement if impact and replacement else []
        known = ([] if scope else impact) + items(['hecho_documentado', 'detalle_analisis'])
        unknown = items(['desmentido', 'lo_que_no_podemos_concluir'])
        if not impact:
            unknown.insert(0, {'text': 'La fuente no declara el impacto sobre clientes o usuarios.',
                              'attribution': 'No consta en el texto fuente'})
        followup = items(['activos_recuperados', 'colaboracion_autoridades'])
        # Una afirmación puede ser citada por varios campos; nunca se dibuja dos veces.
        used = set()
        for group in (scope, known, unknown, followup):
            unique = []
            for item in group:
                key = item['text'].casefold()
                if key not in used:
                    used.add(key)
                    unique.append(item)
            group[:] = unique
        return {'scope': scope, 'known': known[:3], 'unknown': unknown[:3], 'followup': followup,
                'mostrar_alcance': bool(scope)}
    except (KeyError, TypeError, AttributeError):
        LOG.exception('No se pudo distribuir el contexto; requiere revisión')
        raise


def slides_contexto(data):
    plan = plan_contexto(data)
    slides = [{'type': 'card_lo_esencial', 'title': data['portada_titulo'], 'description': data['resumen_hallazgo']}]
    if plan['mostrar_alcance']:
        slides.append({'type': 'card_te_afecta', 'title': 'El impacto declarado', 'description': data['impacto_declarado']})
    slides.extend([
        {'type': 'card_contexto', 'title': 'Qué sabemos y qué no', 'description': data['detalle_analisis']},
        {'type': 'card_que_hacer', 'title': 'Cómo sigue este caso', 'description': 'Actuaciones comunicadas por la entidad' if plan['followup'] else 'Consulta las actualizaciones de la fuente original.', 'summary': []},
    ])
    return slides
