// Presentation only: preserve supplied titles and facts; never infer a mechanism
// from a brand name, or turn a preparation date into a source publication date.
export function readNewsContext(value) {
  try {
    const data = typeof value === 'string' ? JSON.parse(value) : value;
    return data && typeof data === 'object' && !Array.isArray(data) ? data : {};
  } catch { return {}; }
}

export function factItems(value = '') {
  const sentences = String(value).match(/[^.!?]+(?:[.!?]+|$)/g) || [];
  const items = sentences.map(s => s.trim()).filter(Boolean);
  // Preserve overflow text in the third item instead of silently truncating it.
  return items.length > 3 ? [...items.slice(0, 2), items.slice(2).join(' ')] : items;
}

export function unknownItems(value = '') {
  const text = String(value).trim();
  if (/^No se ha confirmado\s/i.test(text) && /\sni\s/i.test(text)) {
    return text.replace(/^No se ha confirmado\s/i, '').split(/\sni\s/i).slice(0, 3)
      .map(item => `No se ha confirmado ${item}`);
  }
  return factItems(text).map(capitalize);
}

function capitalize(text) {
  return text ? text.charAt(0).toLocaleUpperCase('es') + text.slice(1) : text;
}

export function organizationName(data, title) {
  return typeof data.organizacion === 'string' && data.organizacion.trim()
    ? data.organizacion.trim()
    : title.replace(/^Incidente en\s+/i, '').replace(/:\s*¿Qué ocurrió\?$/i, '').split(':')[0];
}

export function coverHeadline(data, fallback) {
  if (data.cifra_reportada && data.distribucion_contexto) {
    return `Ciberataque a ${organizationName(data, fallback)}: robo ${data.cifra_reportada.confirmada ? 'reportado' : 'estimado'} en ${displayReportedAmount(data.cifra_reportada.valor, data.cifra_reportada.confirmada)}${data.cifra_reportada.confirmada ? '' : ' (sin confirmar)'}`;
  }
  // A generic question can yield to the supplied key fact; no generated copy.
  if (/¿Qué ocurrió\?/i.test(fallback) && data.hecho_documentado) {
    const clause = data.hecho_documentado.split(/\s+y\s+/i)[0].replace(/[.!?]+$/, '');
    if (clause.length >= 15 && clause.length <= 90) return clause;
  }
  return fallback;
}

export function knowledgeItems(value = '') {
  // Split an explicit contrast into separate statements without losing either
  // the institution's attribution or the uncertainty in the original wording.
  const items = factItems(value).flatMap(sentence => {
    const [first, ...rest] = sentence.split(/,\s+aunque\s+/i);
    const subject = sentence.match(/^(El banco|La entidad|La empresa|La compañía)\b/i)?.[1];
    return [rest.length ? `${first.replace(/[.!?]+$/, '')}.` : first,
      ...rest.map(clause => subject ? `${subject} ${clause}` : clause)];
  }).map(capitalize);
  return items.length > 3 ? [...items.slice(0, 2), items.slice(2).join(' ')] : items;
}

export function sourceDisplay(value) {
  try {
    const url = new URL(value);
    if (!['https:', 'http:'].includes(url.protocol)) return '';
    const slug = url.pathname.split('/').filter(Boolean).at(-1) || '';
    const host = url.hostname.replace(/^www\./, '');
    const room = Math.max(12, 61 - host.length - 3);
    const short = slug.length > room ? `${slug.slice(0, room - 1)}…` : slug;
    return slug ? `${host}/…/${short}` : host;
  } catch { return ''; }
}

export function contextDiagram(data) {
  const facts = `${data.hecho_documentado || ''} ${data.detalle_analisis || ''}`;
  const uncertain = /posible|sospech\w*|desconoc\w*|no se (?:ha |han )?confirm\w*/i.test(facts);
  if (!uncertain && /proveedor/i.test(facts) && /acceso|acced\w*/i.test(facts)) {
    return { label: 'VÍA DESCRITA EN EL REPORTE', nodes: ['Atacante', 'Proveedor', 'Organización'], mechanism: true };
  }
  return { label: 'MAPA DE LECTURA · NO ES UNA CADENA DE ATAQUE', nodes: ['Hecho', 'Alcance', 'Contexto'], mechanism: false };
}

export function contextChips(data, sourceDate = '') {
  const facts = `${data.resumen_hallazgo || ''} ${data.hecho_documentado || ''} ${data.a_quien_concierne || ''}`;
  // Solo datos presentes en los hechos: un chip de «no indicado» no informa de nada.
  const sector = /banco francés/i.test(facts) ? 'Francia · Banca' : /banco|bancari/i.test(facts) ? 'Sector bancario' : '';
  const route = /proveedor/i.test(facts) ? 'Vía proveedor' : /nube/i.test(facts) ? 'Vía nube' : '';
  const reported = (data.nota_vigencia || '').match(/(?:reportad\w*|divulgad\w*|comunicad\w*)[^.]{0,25}?(\d{1,2} de [a-záéíóú]+(?: de \d{4})?)/i)?.[1];
  const fecha = data.fecha_reporte?.fecha || reported || sourceDate;
  const shortDate = displayWeekday(String(fecha || '')).replace(/ de /g, ' ').replace(/noviembre/gi, 'nov').replace(/octubre/gi, 'oct');
  return [sector, route, fecha ? `Reporte: ${shortDate}` : ''].filter(Boolean);
}

// La tarjeta ya muestra la atribución al pie; repetirla al inicio de cada punto sobra.
export function withoutLeadingAttribution(text = '') {
  const rest = String(text).replace(/^según\s+[^,.;:]{2,60},\s*/i, '');
  return rest.length >= 8 ? capitalize(rest) : text;
}

export function attributionFor(data, campo) {
  return data.afirmaciones?.find(a => a.campo === campo)?.atribucion || '';
}

export function attributionGroups(items = []) {
  const groups = new Map();
  for (const item of items) {
    const attribution = item.attribution || '';
    if (!groups.has(attribution)) groups.set(attribution, []);
    groups.get(attribution).push(item);
  }
  return [...groups].map(([attribution, facts]) => ({ attribution, items: facts }));
}

export function editorialClosing(data) {
  return {
    reading: typeof data.lectura_cyberpulse === 'string' ? data.lectura_cyberpulse.trim() : '',
    question: typeof data.pregunta_cierre === 'string' ? data.pregunta_cierre.trim() : '',
  };
}

export function displayWeekday(value) {
  // El cálculo pertenece al analizador, nunca al reloj del navegador.
  return /\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|lunes|martes|miércoles|jueves|viernes|sábado|domingo|ayer|yesterday)\b/i.test(value) ? '' : value;
}

export function displayReportedAmount(value, confirmed) {
  const compact = value.replace(/^más de\s+/i, '>').replace(/\$\s*([\d.,]+)\s*(?:million|millones)\b/i, '$1 M USD');
  return !confirmed && !/[~≈><]/.test(compact) ? `~${compact}` : compact;
}

export function attributedItems(data, fallback, uncertain = false) {
  if (!Array.isArray(data.afirmaciones) || !data.afirmaciones.length) {
    return (uncertain ? unknownItems(fallback) : knowledgeItems(fallback)).map(text => ({ text, attribution: '' }));
  }
  const dispute = data.afirmaciones.some(a => a.campo === 'detalle_analisis' && a.estado === 'disputado');
  const fields = uncertain ? ['cifra_reportada', ...(data.afirmaciones.some(a => a.campo === 'desmentido') ? ['desmentido'] : dispute ? ['detalle_analisis'] : []), 'lo_que_no_podemos_concluir'] :
    data.afirmaciones.some(a => a.campo === 'comunicado_oficial') ? ['hecho_documentado', 'comunicado_oficial'] : ['hecho_documentado', 'detalle_analisis'];
  return fields.map(field => data.afirmaciones.find(a => a.campo === field)).filter(Boolean).slice(0, 3)
    .map(a => ({ text: a.campo === 'cifra_reportada' && data.cifra_reportada ?
      `${displayReportedAmount(data.cifra_reportada.valor, data.cifra_reportada.confirmada)} · ${data.cifra_reportada.confirmada ? 'cifra reportada' : 'estimación no confirmada'}` : a.texto,
      attribution: `${a.estado === 'disputado' ? 'Desmentido · ' : ''}${a.atribucion}` }));
}

export function sourceLine(name, sourceDate, preparedOn) {
  const date = sourceDate || (preparedOn ? `preparado ${preparedOn}` : 'fecha no indicada');
  return `Fuente: ${name || 'No indicada'} · ${date}`;
}

export function chooseChipLayout(chips, width, measure, fallbackChip) {
  const fits = (items, columns, size) => items.every(text =>
    measure(text, size) + 30 <= (width - (columns - 1) * 16) / columns);
  for (const size of [28, 26, 24, 22]) {
    if (fits(chips, chips.length, size)) return { items: chips, columns: chips.length, fontSize: size };
  }
  // Three source chips need a fourth, factual metadata chip for a balanced 2x2.
  const items = chips.length === 3 ? [...chips, fallbackChip] : chips;
  const fontSize = [28, 26, 24, 22].find(size => fits(items, 2, size)) || 22;
  return { items, columns: 2, fontSize };
}

export function safeSourceUrl(value) {
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : '';
  } catch { return ''; }
}
