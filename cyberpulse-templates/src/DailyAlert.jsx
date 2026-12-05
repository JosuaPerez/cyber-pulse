import './daily-alert.css';
import './alert-series-preview.css';
import './alert-support-visual.css';
import './tema-nocturna.css';
import { AboutFirefoxMockup, ReleaseVisual, ScopeVisual, IsolationVisual, IsolationScope } from './AlertSupportVisual';
import { readSupportVisual, readEditorial, editorialLabels } from './alert-support-data';
import EditorialVisual from './EditorialVisual';
import NewsContext from './NewsContext';
import { useRef } from 'react';
import useAjuste from './useAjuste';

const sections = { cover: 'LO ESENCIAL', scope: '¿TE AFECTA?', context_risks: 'CONTEXTO Y FUENTE', problem: 'QUÉ PASÓ', detail: 'BAJO LA LUPA', impact: 'QUÉ ESTÁ EN RIESGO', mitigation: 'QUÉ HACER' };
const severities = { critical: ['CRÍTICA', '#ff8f93'], high: ['ALTA', '#ffc476'], medium: ['MEDIA', '#c8d4e9'] };
const exploitationLabels = { explotacion_activa: 'Explotación activa reportada', exploit_publico: 'Exploit público reportado', sin_evidencia: 'Sin evidencia reportada de explotación', desconocido: 'Explotación: estado desconocido' };

function Text({ children = '' }) {
  return String(children).split('*').map((part, i) => i % 2 ? <strong key={i}>{part}</strong> : part);
}

function sourceHost(url) {
  try {
    const parsed = new URL(url);
    return ['https:', 'http:'].includes(parsed.protocol) ? parsed.hostname : '';
  } catch { return ''; }
}

function identifiers(value) {
  try {
    const parsed = JSON.parse(value);
    return Array.isArray(parsed) ? parsed.filter(item => typeof item === 'string' && /^CVE-\d{4}-\d{4,7}$/i.test(item)).slice(0, 3) : [];
  } catch { return []; }
}

export default function DailyAlert({ type: cardType, level, title, description, summary = [], currentSlide = 1, totalSlides = 5, sourceName = '', sourceUrl = '', exploitation = 'desconocido', cves = '[]', layout = 'editorial', seriesLabel = 'ALERTAS DIARIAS', coverVisual = null, detailVisual = null, sourceDate = '', statusText = '', reviewLabel = '', preparedOn = '', supportVisual = '{}', editorialData = '{}', alertTheme = '' }) {
  const type = ({ card_lo_esencial: 'cover', card_te_afecta: 'scope', card_contexto: 'context_risks', card_que_hacer: 'mitigation' })[cardType] || cardType;
  const v3 = cardType?.startsWith('card_');
  const severity = Object.hasOwn(severities, level) ? severities[level] : ['SIN CLASIFICAR', '#c8d4e9'];
  const section = Object.hasOwn(sections, type) ? sections[type] : 'EN CONTEXTO';
  const status = statusText || (Object.hasOwn(exploitationLabels, exploitation) ? exploitationLabels[exploitation] : exploitationLabels.desconocido);
  const points = Array.isArray(summary) ? summary.filter(item => typeof item === 'string').slice(0, 3) : [];
  const ids = identifiers(cves);
  const host = sourceHost(sourceUrl);
  const safeLayout = ['update', 'context'].includes(layout) ? layout : 'editorial';
  const candidate = safeLayout === 'update' ? readEditorial(editorialData) : null;
  const compact = safeLayout === 'update' && (totalSlides === 4 || (totalSlides === 3 && candidate?.enfoque === 'informativo'));
  const visual = compact ? readSupportVisual(supportVisual, sourceUrl) : null;
  const editorial = compact ? candidate : null;
  const firefox = !editorial && visual?.tipo === 'firefox_version';
  const isolation = !editorial && visual?.tipo === 'vm_isolation';
  const labels = editorialLabels(editorial);
  const temporal = labels.status;
  const ref = useRef(null);
  useAjuste(ref);
  if (labels.informative) {
    return <NewsContext {...{ type, title, description, summary, currentSlide, totalSlides, sourceName, sourceUrl, sourceDate, preparedOn, editorialData, alertTheme }} />;
  }
  return <main ref={ref} className={`daily-alert daily-alert-${type} daily-layout-${safeLayout}${compact ? ' daily-compact' : ''}${visual ? ' daily-has-visual' : ''}${editorial ? ' daily-universal' : ''}${v3 ? ' daily-v3' : ''}${alertTheme === 'nocturna' ? ' tema-nocturna' : ''}`}>
    <header><div><svg viewBox="0 0 60 60" fill="none" aria-hidden="true"><path d="M2 30h12l8-18 13 36 8-18h15" stroke="currentColor" strokeWidth="4" strokeLinejoin="round" /></svg><span>CyberPulse</span></div><span>{labels.informative ? 'NOTICIAS EN CONTEXTO' : seriesLabel}</span></header>
    <div className="daily-eyebrow"><span className="daily-section">{labels.informative ? (type === 'scope' ? 'ALCANCE REPORTADO' : type === 'mitigation' ? 'SEGUIMIENTO' : section) : labels.policy && type === 'scope' ? '¿EN TU ORGANIZACIÓN?' : section}</span><span className="daily-severity" style={{ color: severity[1] }}>{labels.context || `SEVERIDAD ${severity[0]}`}</span></div>
    <h1><Text>{title}</Text></h1>
    <div className="daily-content">
      {type === 'cover' ? <>
        <article className="daily-paper"><div className="daily-paper-label"><span>{labels.informative ? 'RESUMEN DE LA NOTICIA' : labels.policy ? 'RIESGO Y CONTEXTO' : 'RESUMEN DEL AVISO'}</span><span aria-hidden="true">↗</span></div><p><Text>{description}</Text></p><small>{editorial ? temporal : status}</small></article>
        {editorial && <EditorialVisual visual={visual} policy={labels.policy} informative={labels.informative} />}
        {firefox && <ReleaseVisual version={visual.version} />}
        {isolation && <IsolationVisual />}
        {coverVisual || (safeLayout === 'update' ? <p className="daily-next-step">{labels.informative ? 'Entiende qué se ha comunicado.' : 'Primero revisa si te afecta.'}<br /><strong>{labels.informative ? 'El seguimiento' : 'Las medidas'} {labels.informative ? 'está' : 'están'} en la diapositiva {totalSlides}.</strong></p> : <><div className="daily-guide"><div><b>01</b><span>Entiende<br />lo que pasó</span></div><div><b>02</b><span>Revisa<br />si te afecta</span></div><div><b>03</b><span>Aplica<br />las medidas</span></div></div><p className="daily-prompt">La noticia, su contexto y qué puedes hacer.</p></>)}
      </> : type === 'scope' ? <>
        <article className="daily-paper"><div className="daily-paper-label"><span>{labels.policy ? 'LA PRÁCTICA QUE SE ANALIZA' : editorial ? 'EL HECHO DOCUMENTADO' : 'CONTEXTO Y ALCANCE REPORTADOS'}</span></div><p><Text>{description}</Text></p></article>
        {firefox && <ScopeVisual version={visual.version} />}
        {isolation && <IsolationScope />}
        {editorial && <div className="editorial-audience"><small>A QUIÉN LE SIRVE REVISARLO</small><strong>{editorial.audiencia === 'administradores' ? 'Quienes administran sistemas y redes' : editorial.audiencia === 'mixta' ? 'Personas usuarias y equipos de TI' : 'Personas que quieren protegerse'}</strong><p>{editorial.alcance || temporal}</p></div>}
        <p className="daily-next-step">{editorial ? labels.scopePrompt : 'Comprueba si el producto o la situación coincide con tu caso. Si falta información, consulta la fuente antes de asumir que estás afectado.'}</p>
      </> : type === 'context_risks' ? <>
        <article className="daily-paper daily-technical"><div className="daily-paper-label"><span>DETALLE DEL ANÁLISIS</span></div><p><Text>{description}</Text></p></article>
        {!editorial && <div className="daily-context-risks"><small>RIESGOS DEL ANÁLISIS</small>{points.map((point, index) => <p key={index}><b>{index + 1}</b><span><Text>{point}</Text></span></p>)}</div>}
        {!labels.policy && ids.length > 0 && <p className="daily-cves">{ids.join(' · ')}</p>}
        {editorial && <><div className="editorial-limit"><small>LO QUE NO PODEMOS CONCLUIR</small><p>{editorial.limite}</p></div><p className="editorial-reference">{labels.reference}</p></>}
      </> : type === 'impact' || type === 'mitigation' ? <>
        <p className="daily-intro"><Text>{description}</Text></p>
        {firefox && type === 'mitigation' && <AboutFirefoxMockup version={visual.version} />}
        <div className="daily-points">{points.length ? points.map((point, index) => <article key={index}><b>{type === 'mitigation' && !labels.informative ? '✓' : `0${index + 1}`}</b><p><Text>{point}</Text></p></article>) : <p>Sin puntos disponibles en este análisis.</p>}</div>
        {compact && type === 'mitigation' && (editorial?.pregunta_cierre ? <p className="daily-save-action daily-question">{editorial.pregunta_cierre}</p> : <p className="daily-save-action">{labels.informative ? 'Comparte esta noticia con su contexto y su fuente.' : firefox ? 'Guarda este post hasta confirmar que actualizaste.' : 'Guarda este post hasta revisar y aplicar las medidas.'}</p>)}
      </> : <>
        <article className={`daily-paper ${type === 'detail' ? 'daily-technical' : ''}`}><div className="daily-paper-label"><span>{type === 'detail' ? 'DETALLE DEL ANÁLISIS' : 'CONTEXTO DEL AVISO'}</span><span aria-hidden="true">{type === 'detail' ? '</>' : '↗'}</span></div><p><Text>{description}</Text></p></article>
        {type === 'detail' && (detailVisual || <div className="daily-evidence"><small>REFERENCIAS EN LOS DATOS</small><div>{ids.length ? ids.map(id => <span key={id}>{id}</span>) : <span>Sin identificador CVE aportado</span>}</div><p>{status}</p></div>)}
      </>}
    </div>
    <aside className="daily-source"><span>{reviewLabel || (labels.informative ? 'FUENTE DE LA NOTICIA' : 'FUENTE DEL AVISO')}{preparedOn ? ` · PREPARADO ${preparedOn}` : ''}</span><strong>{sourceName || 'No indicada en los datos'}{sourceDate ? ` · ${sourceDate}` : ''}</strong><small>{host || 'Sin enlace de fuente aportado'}</small></aside>
    <footer><span>@cyberpulse89</span><span>{currentSlide} / {totalSlides}</span><strong className={currentSlide === totalSlides ? 'daily-cta' : undefined}>{labels.informative && currentSlide === totalSlides ? 'SIGUE LA FUENTE ORIGINAL →' : compact && currentSlide === totalSlides ? 'GUÁRDALO PARA REVISAR' : currentSlide === totalSlides ? 'Consulta la fuente →' : 'Continúa →'}</strong></footer>
  </main>;
}
