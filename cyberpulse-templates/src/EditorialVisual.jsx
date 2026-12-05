export default function EditorialVisual({ visual, policy = false, informative = false }) {
  if (informative) {
    return <figure className="editorial-visual editorial-policy"><small>UN INCIDENTE REPORTADO NO DEFINE TU SITUACIÓN</small><div className="editorial-nodes"><div><b>01</b><span>Hechos atribuidos</span></div><div><b>02</b><span>Alcance reportado</span></div><div><b>03</b><span>Límites conocidos</span></div></div><figcaption>Lee el contexto antes de asumir que tus datos están incluidos.</figcaption></figure>;
  }
  if (policy) {
    return <figure className="editorial-visual editorial-policy"><small>EL PUNTO DE REVISIÓN ES LA ORGANIZACIÓN</small><div className="editorial-nodes"><div><b>01</b><span>Personas</span></div><div><b>02</b><span>Herramientas</span></div><div><b>03</b><span>Políticas de uso</span></div></div><figcaption>Ámbitos para revisar, no una cadena de ataque ni evidencia de una brecha.</figcaption></figure>;
  }
  if (visual && ['cadena', 'comparacion'].includes(visual.clase)) {
    return <figure className="editorial-visual"><small>{visual.clase === 'cadena' ? 'CÓMO OCURRIÓ · ESQUEMA' : 'ELEMENTOS DEL CASO · COMPARACIÓN'}</small><div className="editorial-nodes">{visual.nodos.map((node, i) => <div key={i}><b>{String(i + 1).padStart(2, '0')}</b><span>{node}</span>{i < visual.nodos.length - 1 && <em aria-hidden="true">{visual.clase === 'cadena' ? '→' : '↔'}</em>}</div>)}</div><figcaption>Ilustración del caso descrito, no una prueba sobre tu dispositivo.</figcaption></figure>;
  }
  // Sin esquema propio no se dibuja nada: el mapa genérico repetía el resumen de la portada.
  return null;
}

