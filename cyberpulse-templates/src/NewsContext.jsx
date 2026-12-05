import './news-context.css';
import { useLayoutEffect, useRef, useState } from 'react';
import useAjuste from './useAjuste';
import { attributedItems, attributionFor, attributionGroups, chooseChipLayout, contextChips, contextDiagram, coverHeadline, withoutLeadingAttribution, displayReportedAmount, displayWeekday, editorialClosing, organizationName, readNewsContext, safeSourceUrl, sourceDisplay, sourceLine } from './news-context-data';

function Brand() {
  return <div className="news-brand"><svg viewBox="0 0 60 60" aria-hidden="true"><path d="M2 30h12l8-18 13 36 8-18h15" /></svg><span>CyberPulse</span></div>;
}

function Headline({ text, amount }) {
  if (!amount || !text.includes(amount)) return text;
  const [before, after] = text.split(amount);
  return <>{before}<span className="news-amount">{amount}</span>{after}</>;
}

function ContextDiagram({ data }) {
  const diagram = contextDiagram(data);
  return <figure className="news-diagram"><figcaption>{diagram.label}</figcaption><div className="news-nodes">
    {diagram.nodes.map((node, i) => <div className="news-node-group" key={node}><div className="news-node"><svg viewBox="0 0 56 56" aria-hidden="true">{i === 0 ? <><circle cx="28" cy="18" r="8"/><path d="M12 45v-5a16 16 0 0 1 32 0v5"/></> : i === 1 ? <><rect x="9" y="10" width="38" height="36" rx="5"/><path d="M9 27h38 M17 19h2 M17 36h2 M27 36h12"/></> : <><path d="M11 46V13h34v33 M7 46h42 M20 22h3 M33 22h3 M20 31h3 M33 31h3 M24 46V37h8v9"/></>}</svg><span>{node}</span></div>{i < 2 && <svg className="news-arrow" viewBox="0 0 48 24" aria-hidden="true"><path d="M2 12h40 M32 3l10 9-10 9"/></svg>}</div>)}
  </div></figure>;
}

function InfoCard({ label, children, className = '' }) {
  return <article className={`news-card ${className}`}>{label && <h2>{label}</h2>}{children}</article>;
}

function ContextChips({ chips, sourceName, estimate }) {
  const ref = useRef(null);
  const [layout, setLayout] = useState(null);
  const signature = JSON.stringify(chips);
  useLayoutEffect(() => {
    let active = true;
    const canvas = document.createElement('canvas');
    const context = canvas.getContext('2d');
    const update = () => {
      if (!active || !ref.current || !context) return;
      const next = chooseChipLayout(JSON.parse(signature), ref.current.clientWidth, (text, size) => {
        context.font = `400 ${size}px "Space Grotesk"`;
        return context.measureText(text).width;
      }, sourceName ? `Medio: ${sourceName}` : 'Medio no indicado');
      setLayout(previous => JSON.stringify(previous) === JSON.stringify(next) ? previous : next);
    };
    const observer = new ResizeObserver(update);
    observer.observe(ref.current);
    document.fonts.load('400 28px "Space Grotesk"').then(update);
    return () => { active = false; observer.disconnect(); };
  }, [signature, sourceName]);
  const current = layout || { items: chips, columns: chips.length, fontSize: 28 };
  return <div ref={ref} className="news-chips" data-measured={Boolean(layout)}
    style={{ gridTemplateColumns: `repeat(${current.columns}, minmax(0, 1fr))`, fontSize: current.fontSize }}>
    {current.items.map(chip => <span key={chip} className={chip === estimate ? 'news-estimate-chip' : ''}>{chip}</span>)}
  </div>;
}

function KnowledgeColumn({ uncertain, items }) {
  return <div className="news-knowledge-column">{attributionGroups(items).map(group => <InfoCard key={group.attribution} className={uncertain ? 'news-unknown' : 'news-known'} label={uncertain ? '? NO SABEMOS' : '✓ SABEMOS'}><ul>{group.items.map((item, i) => <li key={i}><span className="news-item-icon" aria-hidden="true">{uncertain ? '?' : '✓'}</span><div className="news-claim"><span>{group.attribution ? withoutLeadingAttribution(item.text) : item.text}</span></div></li>)}</ul>{group.attribution && <CardAttribution text={group.attribution}/>}</InfoCard>)}</div>;
}

function CardAttribution({ text }) {
  return text ? <small className="news-attribution">{text}</small> : null;
}

function EditorialClosing({ reading, question }) {
  return <>
    {reading && <aside className="news-opinion"><h2>Lectura CyberPulse</h2><span className="news-opinion-kind">OPINIÓN, NO DE LA FUENTE</span><p>{reading}</p></aside>}
    {question && <p className="news-closing-question">{question}</p>}
  </>;
}

function Attribution({ data, field }) {
  const attribution = attributionFor(data, field);
  return <CardAttribution text={attribution}/>;
}

function Progress({ current, total }) {
  return <div className="news-progress" aria-label={`Lámina ${current} de ${total}`}>{Array.from({ length: total }, (_, i) => <span key={i} className={i + 1 === current ? 'is-active' : ''} />)}</div>;
}

export default function NewsContext({ type, title, description, summary = [], currentSlide = 1, totalSlides = 4, editorialData = '{}', sourceName = '', sourceUrl = '', sourceDate = '', preparedOn = '', alertTheme = '' }) {
  const data = readNewsContext(editorialData);
  const plan = data.distribucion_contexto;
  const closing = editorialClosing(data);
  const last = currentSlide === totalSlides;
  const actions = Array.isArray(data.acciones) ? data.acciones.filter(a => typeof a.texto === 'string').slice(0, 3) : [];
  const followups = Array.isArray(summary) ? summary.filter(s => typeof s === 'string').slice(0, 3) : [];
  const url = safeSourceUrl(sourceUrl);
  const estimate = data.cifra_reportada ? `${data.cifra_reportada.confirmada ? 'Cifra' : 'Est.'} ${displayReportedAmount(data.cifra_reportada.valor, data.cifra_reportada.confirmada)}${data.cifra_reportada.confirmada ? '' : ' · sin confirmar'}` : '';
  const chips = [...contextChips(data, sourceDate), ...(!plan && estimate ? [estimate] : [])];
  const diagram = contextDiagram(data);
  const ref = useRef(null);
  useAjuste(ref);
  return <main ref={ref} className={`daily-alert news-context news-${type}${data.afirmaciones?.length ? ' news-traced' : ''}${type === 'mitigation' && (closing.reading || closing.question) ? ' news-with-editorial' : ''}${alertTheme === 'nocturna' ? ' tema-nocturna' : ''}`}>
    <header className="news-header"><Brand/><span>NOTICIAS EN CONTEXTO</span></header>
    <div className="daily-content news-main">
      {type === 'cover' && !(plan && data.cifra_reportada) && <p className="news-subject">{organizationName(data, title)}</p>}
      <h1>{type === 'cover' ? <Headline text={coverHeadline(data, title)} amount={plan && data.cifra_reportada ? displayReportedAmount(data.cifra_reportada.valor, data.cifra_reportada.confirmada) : ''}/> : title}</h1>
      {type === 'cover' ? <>
        <div><p className="news-lead">{plan && data.cifra_reportada ? data.cifra_reportada.atribucion.replaceAll(organizationName(data, title), 'la entidad') : description}</p>{!plan && <Attribution data={data} field="resumen_hallazgo"/>}</div>
        {diagram.mechanism && <ContextDiagram data={data}/>}
        {chips.length > 0 && <ContextChips chips={chips} sourceName={sourceName} estimate={!data.cifra_reportada?.confirmada ? estimate : ''}/>}
        {data.fecha_reporte && <small className="news-attribution news-report-origin">{data.fecha_reporte.tipo === 'independiente' ? 'Primer reporte independiente' : data.fecha_reporte.tipo === 'oficial' ? 'Reporte oficial' : 'Primer reporte'}: {data.fecha_reporte.quien_reporto}{!plan && displayWeekday(data.fecha_reporte.fecha) ? ` · ${displayWeekday(data.fecha_reporte.fecha)}` : ''}</small>}
      </> : type === 'scope' ? <div className="news-stack">
        {plan ? plan.scope.map((item, i) => <InfoCard key={i} label={i === 0 ? '✓ SABEMOS · CLIENTES' : 'ACTIVOS CONGELADOS'}><p>{item.text}</p><CardAttribution text={item.attribution}/></InfoCard>) : <><InfoCard label="EL HECHO REPORTADO"><p>{description}</p><Attribution data={data} field="hecho_documentado"/></InfoCard><InfoCard label="A QUIÉN LE CONCIERNE"><p>{data.a_quien_concierne || data.alcance || ''}</p><Attribution data={data} field="a_quien_concierne"/></InfoCard></>}
      </div> : type === 'context_risks' ? <div className="news-knowledge" data-density={plan && Math.max(plan.known.length, plan.unknown.length) > 2 ? 'dense' : 'normal'}>
        <KnowledgeColumn items={plan ? plan.known : attributedItems(data, description)}/>
        <KnowledgeColumn uncertain items={plan ? plan.unknown : attributedItems(data, data.lo_que_no_podemos_concluir || data.limite, true)}/>
      </div> : <div className="news-stack">
        <p className="news-intro">{description}</p>
        {plan?.followup.map((item, i) => <InfoCard key={i} label={item.field === 'activos_recuperados' ? 'ACTIVOS' : 'INVESTIGACIÓN'}><p>{item.text}</p><CardAttribution text={item.attribution}/></InfoCard>)}
        {(actions.length > 0 || followups.length > 0) && <InfoCard label={actions.length ? 'ACCIONES DEL AVISO' : 'SEGUIMIENTO'}><ul className="news-checklist">{(actions.length ? actions.map(a => a.texto) : followups).map((text, i) => <li key={i}><span className="news-item-icon" aria-hidden="true">{actions.length ? '✓' : '→'}</span><span>{text}</span></li>)}</ul></InfoCard>}
        <EditorialClosing {...closing}/>
        {!closing.question && <div className="news-cta"><svg viewBox="0 0 36 36" aria-hidden="true"><path d="M9 4h18v28l-9-7-9 7Z"/></svg><p>Guárdalo y compártelo con su contexto</p></div>}
      </div>}
    </div>
    <div className="news-bottom"><p className="news-source-line">{sourceLine(sourceName, sourceDate, preparedOn)}</p>{last && url && <a className="news-source-url" href={url} title={url}>{sourceDisplay(url)}</a>}<footer className="news-footer"><span>@cyberpulse89</span><Progress current={currentSlide} total={totalSlides}/><strong>{last ? 'Sigue la fuente original →' : 'Continúa →'}</strong></footer></div>
  </main>;
}
