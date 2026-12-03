"""Fechas derivadas exclusivamente de la publicación y una referencia explícita."""
import logging
import re
import json
from datetime import date, timedelta

LOG = logging.getLogger(__name__)
DIAS = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
ESP = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
MESES = 'enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre'.split()
PATRON = r'\b(?:' + '|'.join((*DIAS, *ESP, 'ayer', 'yesterday')) + r')\b'


def publicacion_html(html):
    """Lee datePublished explícito, no fecha modificada ni heurísticas del reloj."""
    try:
        bloques = re.findall(r'<script[^>]*type=[\x22\x27]application/ld\+json[\x22\x27][^>]*>(.*?)</script>', html, re.S | re.I)
        publicaciones = set()
        for bloque in bloques:
            documento = json.loads(bloque)
            nodos = documento if isinstance(documento, list) else documento.get('@graph', [documento])
            for nodo in nodos:
                if nodo.get('@type') in {'Article', 'NewsArticle', 'BlogPosting'} and nodo.get('datePublished'):
                    publicaciones.add(date.fromisoformat(nodo['datePublished'][:10]).isoformat())
        if len(publicaciones) == 1:
            return publicaciones.pop()
        LOG.warning('Sin datePublished único de artículo; no se calculan días relativos')
        return ''
    except (ValueError, TypeError, AttributeError):
        LOG.warning('datePublished inválido; se omite la fecha')
        return ''


def fecha_publicacion_visible(publicacion):
    try:
        fecha = date.fromisoformat(publicacion[:10])
        return f'{fecha.day} de {MESES[fecha.month-1]} de {fecha.year}'
    except (ValueError, TypeError, AttributeError):
        LOG.warning('Fecha de publicación omitida: formato no verificable')
        return ''


def fecha_absoluta(referencia, publicacion):
    """Semana en curso del artículo; nunca usa el reloj del servidor."""
    try:
        fecha = date.fromisoformat(publicacion[:10])
        palabra = referencia.casefold()
        if palabra in {'ayer', 'yesterday'}:
            resultado = fecha - timedelta(days=1)
        else:
            dia = DIAS.index(palabra) if palabra in DIAS else ESP.index(palabra)
            resultado = fecha - timedelta(days=(fecha.weekday() - dia) % 7)
        return f'{resultado.day} de {MESES[resultado.month-1]} de {resultado.year}'
    except (ValueError, TypeError, AttributeError):
        LOG.warning('Fecha omitida: referencia %r sin publicación verificable', referencia)
        return ''


def preparar_fechas(fuente, publicacion=''):
    """Anexa evidencia de cálculo sin sustituir ni traducir la fuente original.

    No resuelve referencias ambiguas (next/last, citas antiguas o varios días
    iguales); se omiten. El registro conserva la publicación y palabra original.
    """
    try:
        if not publicacion:
            match = re.search(r'PUBLICACION_ARTICULO: (\d{4}-\d{2}-\d{2})', fuente)
            publicacion = match.group(1) if match else ''
        evidencias = []
        for match in re.finditer(PATRON, fuente, re.I):
            contexto = fuente[max(0, match.start()-35):match.end()+25]
            ambigua = re.search(r'\b(last|next|previous|following|pasado|próximo|anterior)\b', contexto, re.I)
            if ambigua:
                LOG.warning('Fecha omitida por referencia temporal ambigua: %s', match.group())
                continue
            absoluta = fecha_absoluta(match.group(), publicacion)
            if absoluta:
                evidencia = f"FECHA_DERIVADA: {match.group()} = {absoluta}; publicación {publicacion[:10]}"
                if evidencia not in evidencias:
                    evidencias.append(evidencia)
                    LOG.info('%s', evidencia)
        prefijo = f'PUBLICACION_ARTICULO: {publicacion[:10]}\n' if publicacion and 'PUBLICACION_ARTICULO:' not in fuente else ''
        return prefijo + fuente + ('\n\n' + '\n'.join(evidencias) if evidencias else '')
    except Exception:
        LOG.exception('No se pudieron resolver fechas; se conserva la fuente sin fechas derivadas')
        return fuente


def normalizar_fechas_publicas(data, fuente):
    """Solo admite las equivalencias respaldadas por el cálculo registrado."""
    try:
        equivalencias = {m.group(1).casefold(): m.group(2) for m in re.finditer(
            r'FECHA_DERIVADA: (\w+) = (\d{1,2} de \w+ de \d{4});', fuente)}
        def reemplazar(match):
            valor = equivalencias.get(match.group().casefold(), '')
            if not valor:
                LOG.warning('Se omite referencia relativa no resuelta: %s', match.group())
            return valor
        campos = ('portada_titulo', 'resumen_hallazgo', 'nota_vigencia', 'hecho_documentado',
                  'a_quien_concierne', 'detalle_analisis', 'lo_que_no_podemos_concluir', 'caption', 'impacto_declarado')
        for campo in campos:
            if isinstance(data.get(campo), str):
                data[campo] = re.sub(PATRON, reemplazar, data[campo], flags=re.I).strip()
        for afirmacion in data.get('afirmaciones', []):
            afirmacion['texto'] = re.sub(PATRON, reemplazar, afirmacion['texto'], flags=re.I).strip()
        if data.get('fecha_reporte'):
            fecha = re.sub(PATRON, reemplazar, data['fecha_reporte']['fecha'], flags=re.I).strip()
            data['fecha_reporte'] = {**data['fecha_reporte'], 'fecha': fecha} if fecha else None
        return data
    except Exception:
        LOG.exception('Error al normalizar fechas públicas; la validación debe bloquear el borrador')
        raise
