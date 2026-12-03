"""Evidencias y barreras literales de Noticias en contexto, sin llamadas a IA.

No prueba implicación semántica: una duda produce revisión, nunca aprobación.
Las normalizaciones solo admiten formatos numéricos, divisas y fechas traducidas.
"""
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.editorial_alertas import cita_presente


class CifraReportada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    valor: str = Field(min_length=1, max_length=45)
    atribucion: str = Field(min_length=5, max_length=120, description="Autor de la cifra. Si no está confirmada: 'Estimación de [autor], no confirmada por [entidad]'")
    confirmada: bool


class FechaReporte(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    fecha: str = Field(min_length=3, max_length=45)
    quien_reporto: str = Field(min_length=3, max_length=100)
    tipo: Literal["independiente", "oficial", "no_especificado"] = "no_especificado"


class AfirmacionTrazable(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    texto: str = Field(min_length=8, max_length=500, description="COPIA EXACTA EN ESPAÑOL del valor del campo público indicado en campo, NO la frase inglesa de la fuente. La frase original va solamente en cita_literal_de_la_fuente. Para cifra/comunicado: una frase corta en español con atribución")
    atribucion: str = Field(min_length=5, max_length=120)
    cita_literal_de_la_fuente: str = Field(min_length=10, max_length=300, description="ID FUENTE_001 o cita literal original; respalda la redacción de texto, sin traducir la evidencia")
    campo: str = Field(default="", max_length=45, description="Nombre exacto del campo raíz cuyo valor en español has copiado a texto")
    estado: str = Field(default="no_confirmado", pattern="^(confirmado|estimacion|disputado|no_confirmado)$")


CAMPOS = (
    "portada_titulo", "resumen_hallazgo", "nota_vigencia", "hecho_documentado",
    "a_quien_concierne", "detalle_analisis", "lo_que_no_podemos_concluir", "caption",
)
MESES = dict(zip(
    "january february march april may june july august september october november december".split(),
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(), strict=True))
DIAS = dict(zip("monday tuesday wednesday thursday friday saturday sunday".split(),
                "lunes martes miercoles jueves viernes sabado domingo".split(), strict=True))
# Palabras editoriales, no nombres de entidades. Un término ambiguo se revisa.
NO_NOMBRES = set("""El La Los Las Un Una Segun No Se Si Que Como Cual Cuando Donde
    Incidente Reporte Comunicado Estimacion Cifra Fecha Primer Primero Oficial Independiente
    Confirmado Desmentido Buena Practica General Fuente Banco Entidad Empresa
    Atacantes Ataque Detalles Instituciones Reportado Revisa Usaron Clientes Datos
    Posible Posibles Hasta Ademas Aunque Esto Esta Este Reportado Importe Ciberataque Confirman
    Algunos Algunas Firmas Parte Activos Colabora Cooperacion Colaboracion Robo Perdida
    Entidades Equipos Personal""".casefold().split())
VERBOS_PREGUNTA = {"conoces", "revisas", "has", "sabes", "verificas", "entiendes", "compruebas", "afecta", "consideras", "piensas"}


def normalizar(texto):
    texto = ''.join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).casefold()
    for original, traduccion in {**MESES, **DIAS}.items():
        texto = re.sub(r"\b" + original + r"\b", traduccion, texto)
    texto = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", texto)
    texto = texto.replace("$", " usd ")
    texto = re.sub(r"\b(?:dollars?|dolares)\b", "usd", texto)
    texto = re.sub(r"\b(?:millions?|millones)\b", "m", texto)
    return ' '.join(texto.split())


def numeros(texto):
    return {n.replace(',', '.') for n in re.findall(r"(?<!\w)\d+(?:[.,]\d+)*(?!\w)", normalizar(texto))}


def vincular_textos_publicos(data):
    """Una sola redacción por campo: el modelo elige cita/autor, no dos copias.

    No cambia el contenido público ni la cita. La asociación explícita campo→cita
    se conserva en la auditoría original y se somete a las barreras de fuente.
    """
    for claim in data.get("afirmaciones", []):
        campo = claim.get("campo")
        if campo in {*CAMPOS, 'impacto_declarado'} and campo in data:
            claim["texto"] = data[campo]
        elif campo == "cifra_reportada" and data.get("cifra_reportada"):
            cifra = data["cifra_reportada"]
            claim["texto"] = f"{cifra['valor']} · {'cifra reportada' if cifra['confirmada'] else 'estimación no confirmada'}"
        if re.search(r"\b(?:disputed|denied|ruled out)\b", claim["cita_literal_de_la_fuente"], re.I):
            claim["estado"] = "disputado"
    return data


def errores_trazabilidad(data: dict, fuente: str, *, exigir=False) -> list[str]:
    """Rechaza números/nombres ausentes, citas falsas y texto sin cobertura.

    No usa NER de un modelo: capitalización y siglas son candidatos conservadores.
    Los falsos positivos quedan en revisión, sin asumir que un nombre está probado.
    """
    claims = data.get("afirmaciones") or []
    if not claims and not exigir:
        return []  # Historial anterior: sigue siendo legible con campos por defecto.
    errores = []
    if not claims:
        return ["trazabilidad: faltan afirmaciones con atribución y cita literal; requiere revisión"]
    if not data.get('impacto_declarado') and re.search(r'customer accounts were not accessed|customers[’\x27]? assets|cuentas de clientes no', fuente, re.I):
        errores.append('trazabilidad: la fuente declara impacto sobre clientes; no omitas impacto_declarado')
    for campo, patron in [('activos_recuperados', r'assets have been frozen|activos[^.]{0,30}congelados'),
                          ('colaboracion_autoridades', r'judicial and police authorities|autoridades judiciales y policiales')]:
        if re.search(patron, fuente, re.I) and not any(c.get('campo') == campo for c in claims):
            errores.append(f'trazabilidad: conserva {campo} con su atribución y cita')
    ingles = {"the", "bank", "confirms", "confirmed", "after", "following", "suspected", "stolen", "estimated", "heist"}
    if len(set(re.findall(r"\w+", data.get("portada_titulo", "").casefold())) & ingles) >= 2:
        errores.append("trazabilidad: redacta el titular en español, no copies el titular inglés de la fuente")
    for claim in claims:
        if re.search(r'estimaci[oó]n de ', claim['atribucion'], re.I) and claim.get('campo') != 'cifra_reportada' and not (
                re.search(r'estimat', claim['cita_literal_de_la_fuente'], re.I) and re.search(r'estimad|estimaci[oó]n|aproxim', claim['texto'], re.I)):
            errores.append('trazabilidad: atribución de estimación aplicada a un hecho que no es estimación')
        if re.search(r'estimaci[oó]n de la fuente', claim['atribucion'], re.I) and not re.search(r'(?:source|reporter|author)\s+estimat', claim['cita_literal_de_la_fuente'], re.I):
            errores.append('trazabilidad: estimación de la fuente no respaldada; identifica al autor o declaración de la entidad')
        if claim.get('campo') == 'lo_que_no_podemos_concluir' and re.search(r'ultimate loss.*not|ultimate loss.*wasn', claim['cita_literal_de_la_fuente'], re.I) and normalizar(claim['atribucion']) != 'declaracion de la entidad':
            errores.append('trazabilidad: pérdida final no establecida es declaración de la entidad')
        if re.search(r'identidad|implicados', claim['texto'], re.I) and not re.search(r'identity|identities|identified|implicated|identidad', claim['cita_literal_de_la_fuente'], re.I):
            errores.append('trazabilidad: la cita no respalda una afirmación sobre identidad; limita el texto a la pérdida final no establecida')
        if not cita_presente(claim["cita_literal_de_la_fuente"], fuente):
            errores.append("trazabilidad: cita literal ausente de la fuente")
        if claim.get("campo") and claim["campo"] not in {*CAMPOS, "cifra_reportada", "fecha_reporte", "comunicado_oficial", "desmentido", "impacto_declarado", "activos_recuperados", "colaboracion_autoridades"}:
            errores.append("trazabilidad: campo de afirmación desconocido")
        for termino, patron in {
            "sofisticad": r"sophisticat", "controlad": r"under control|contain", "phishing": r"phishing",
        }.items():
            if termino in normalizar(claim["texto"]) and not re.search(patron, claim["cita_literal_de_la_fuente"], re.I):
                errores.append(f"trazabilidad: {claim.get('campo')}: la cita no respalda {termino}")
        for original, traducido in DIAS.items():
            if re.search(r"\b" + traducido + r"\b", normalizar(claim["texto"])) and not re.search(
                    r"\b(?:" + original + '|' + traducido + r")\b", normalizar(claim["cita_literal_de_la_fuente"]), re.I):
                errores.append(f"trazabilidad: {claim.get('campo')}: día {traducido} sin respaldo en su cita")
        if claim.get("campo") == "comunicado_oficial" and not re.search(r"statement|press notice|comunicado", claim["cita_literal_de_la_fuente"], re.I):
            errores.append("trazabilidad: el comunicado oficial necesita una cita del comunicado, no otra declaración")
    for campo in CAMPOS:
        texto = data.get(campo, "")
        if texto and not any(normalizar(texto) == normalizar(c["texto"]) for c in claims):
            errores.append(f"trazabilidad: {campo} no tiene una afirmación completa con atribución")
    textos = [data.get(c, "") for c in (*CAMPOS, "organizacion")]
    if data.get('impacto_declarado'):
        textos.append(data['impacto_declarado'])
        if not any(c.get('campo') == 'impacto_declarado' and c['texto'] == data['impacto_declarado'] for c in claims):
            errores.append('trazabilidad: impacto_declarado necesita atribución y cita propias')
    for claim in claims:
        if re.search(r'estimaci[oó]n de (?:la fuente|la entidad|el banco)', claim['atribucion'], re.I) and not re.search(r'estimat', claim['cita_literal_de_la_fuente'], re.I):
            errores.append('trazabilidad: declaración de la entidad no es una estimación')
        if re.search(r'según el banco|declaración de la entidad', claim['atribucion'], re.I) and not re.search(r'bank|statement|Arkéa|press notice|it said|it added', claim['cita_literal_de_la_fuente'], re.I):
            errores.append('trazabilidad: atribución al banco sin declaración en la cita')
    for claim in claims:
        textos.extend([claim["texto"], claim["atribucion"]])
    for field in ("cifra_reportada", "fecha_reporte"):
        node = data.get(field) or {}
        textos.extend(value for value in node.values() if isinstance(value, str))
    texto = " ".join(textos)
    fuente_normal = normalizar(fuente)
    for fecha_publica in re.findall(r'\d{1,2} de [a-záéíóú]+(?: de \d{4})?', texto, re.I):
        if normalizar(fecha_publica) not in fuente_normal:
            errores.append(f'trazabilidad: fecha {fecha_publica} ausente de la fuente y del cálculo verificable')
    if re.search(r"robo[^.]{0,90}atribuid\w* a (?:los? )?proveedor", normalizar(texto)) and not re.search(
            r"suppliers?[^.]{0,45}(?:stole|responsible|behind the attack)", fuente, re.I):
        errores.append("trazabilidad: proveedor comprometido no equivale a autor del robo; no atribuyas responsabilidad sin fuente")
    for numero in sorted(numeros(texto) - numeros(fuente)):
        errores.append(f"trazabilidad: número {numero} ausente de la fuente")
    nombres = {token for token in re.findall(r"\b[\wÁÉÍÓÚÜÑáéíóúüñ-]+\b", texto)
               if any(char.isupper() for char in token)}
    for nombre in sorted(nombres):
        normal = normalizar(nombre)
        if normal in VERBOS_PREGUNTA and re.search(r"¿\s*" + re.escape(nombre) + r"\b", texto):
            continue  # Un verbo interrogativo no es una entidad nombrada.
        if normal in NO_NOMBRES or normal in {*MESES.values(), *DIAS.values()}:
            continue
        if not re.search(r"(?<!\w)" + re.escape(normal) + r"(?!\w)", fuente_normal):
            errores.append(f"trazabilidad: nombre o término capitalizado {nombre} ausente de la fuente")
    for tema in ("phishing", "ransomware", "malware", "multifactor"):
        if tema in normalizar(texto) and tema not in fuente_normal:
            errores.append(f"trazabilidad: {tema} no aparece en la fuente; no atribuyas esa advertencia")
    cifra = data.get("cifra_reportada")
    if cifra:
        if not any(c.get("campo") == "cifra_reportada" for c in claims):
            errores.append("trazabilidad: la cifra necesita una afirmación y cita propias")
        if not cifra["confirmada"] and not re.search(r"estim\w*|no confirm\w*", cifra["atribucion"], re.I):
            errores.append("trazabilidad: cifra no confirmada requiere atribución de estimación explícita")
        if cifra["confirmada"] and re.search(r"declined to confirm|did not confirm|not confirmed|no confirm", fuente, re.I):
            errores.append("trazabilidad: la fuente no confirma la cifra; no la marques como confirmada")
    if re.search(r"\bestimat\w*[^.]{0,80}\$\s*\d+|\$\s*\d+[^.]{0,50}estimat\w*", fuente, re.I) and not cifra:
        errores.append("trazabilidad: no omitas la cifra estimada de la fuente; inclúyela con atribución y sin confirmar")
    fecha = data.get("fecha_reporte")
    if fecha:
        primer_autor = re.search(r"first\s+reported[^.]{0,100}?\bby\s+([A-Z][\w-]+)", fuente)
        if primer_autor and primer_autor.group(1) not in fecha["quien_reporto"]:
            errores.append("trazabilidad: identifica al autor del primer reporte, no al comunicado posterior")
        cita_fecha = ' '.join(c["cita_literal_de_la_fuente"] for c in claims if c.get("campo") in {"nota_vigencia", "fecha_reporte"})
        if fecha.get("tipo") == "independiente" and not re.search(r"investigator|independent|researcher|reporter|investigador", cita_fecha, re.I):
            errores.append("trazabilidad: reporte independiente necesita evidencia de su origen")
    for campo in ("hecho_documentado", "a_quien_concierne"):
        if normalizar(data.get(campo, "")) == normalizar(data.get("portada_titulo", "")):
            errores.append("trazabilidad: lámina 2 repite el titular; aporta impacto declarado o una desmentida")
    for nombre in re.findall(r"(?:disputed|denied|ruled out)[^.]{0,200}?\b(?:through|via)\s+([A-Z][\w-]+)", fuente):
        disputas = ' '.join(c["texto"] for c in claims if c.get("estado") == "disputado")
        if nombre not in data.get("lo_que_no_podemos_concluir", "") + disputas:
            errores.append(f"trazabilidad: incluye la vía disputada {nombre} con atribución, no la omitas")
    return list(dict.fromkeys(errores))
