import test from 'node:test';
import assert from 'node:assert/strict';
import { attributedItems, attributionFor, attributionGroups, editorialClosing, chooseChipLayout, contextChips, contextDiagram, coverHeadline, displayReportedAmount, displayWeekday, factItems, knowledgeItems, organizationName, readNewsContext, safeSourceUrl, sourceDisplay, sourceLine, unknownItems, withoutLeadingAttribution } from '../src/news-context-data.js';

test('JSON incompleto usa valores neutrales sin inventar vía ni país', () => {
  assert.deepEqual(readNewsContext('{'), {});
  assert.equal(contextDiagram({}).mechanism, false);
  assert.deepEqual(contextChips({}), []);
  assert.deepEqual(contextChips({ resumen_hallazgo: 'Ataque mediante un proveedor.' }), ['Vía proveedor']);
});

test('diagrama de proveedor requiere acceso explícito en los hechos', () => {
  assert.equal(contextDiagram({ hecho_documentado: 'Se investiga un proveedor.' }).mechanism, false);
  assert.equal(contextDiagram({ hecho_documentado: 'No se ha confirmado el acceso mediante un proveedor.' }).mechanism, false);
  assert.deepEqual(contextDiagram({ hecho_documentado: 'El acceso ocurrió mediante un proveedor.' }).nodes,
    ['Atacante', 'Proveedor', 'Organización']);
});

test('chips conservan la fecha reportada y no usan preparación como publicación', () => {
  const data = { resumen_hallazgo: 'El banco francés sufrió un ataque mediante un proveedor.',
    nota_vigencia: 'El incidente fue reportado inicialmente el 2 de noviembre.' };
  assert.deepEqual(contextChips(data), ['Francia · Banca', 'Vía proveedor', 'Reporte: 2 nov']);
  assert.equal(sourceLine('Medio', '', '08/11/2026'), 'Fuente: Medio · preparado 08/11/2026');
  assert.equal(sourceLine('Medio', '07/11/2026', '08/11/2026'), 'Fuente: Medio · 07/11/2026');
});

test('columnas preservan atribución y no pierden texto al limitar tres ítems', () => {
  assert.equal(factItems('La entidad informó del incidente. No confirmó pérdidas.')[0], 'La entidad informó del incidente.');
  const items = factItems('Uno. Dos. Tres. Cuatro.');
  assert.equal(items.length, 3);
  assert.equal(items[2], 'Tres. Cuatro.');
  assert.deepEqual(unknownItems('No se ha confirmado la cifra exacta ni la identidad de los atacantes.'),
    ['No se ha confirmado la cifra exacta', 'No se ha confirmado la identidad de los atacantes.']);
});

test('la fuente completa solo admite enlaces web', () => {
  assert.equal(safeSourceUrl('javascript:alert(1)'), '');
  assert.equal(safeSourceUrl('https://example.org/report'), 'https://example.org/report');
});

test('gancho usa una cláusula literal y conserva los títulos específicos', () => {
  const data = { hecho_documentado: 'Atacantes accedieron mediante un proveedor y realizaron transacciones.' };
  assert.equal(coverHeadline(data, 'Incidente: ¿Qué ocurrió?'), 'Atacantes accedieron mediante un proveedor');
  assert.equal(coverHeadline(data, 'Un título concreto'), 'Un título concreto');
  assert.deepEqual(knowledgeItems('La entidad confirmó el acceso, aunque advirtió de phishing.'),
    ['La entidad confirmó el acceso.', 'La entidad advirtió de phishing.']);
});

test('organización y atribución se conservan sin añadir hechos', () => {
  assert.equal(organizationName({}, 'Incidente en Crédit Mutuel Arkéa: ¿Qué ocurrió?'), 'Crédit Mutuel Arkéa');
  assert.equal(organizationName({ organizacion: 'Acme' }, 'Un título'), 'Acme');
  assert.deepEqual(knowledgeItems('La empresa confirmó el acceso, aunque advirtió de un riesgo.'),
    ['La empresa confirmó el acceso.', 'La empresa advirtió de un riesgo.']);
});

test('enlace visible compacto conserva dominio y el destino real no cambia', () => {
  const full = 'https://www.example.org/news/a-very-long-slug-about-a-service-provider-security-incident-and-investigation';
  const display = sourceDisplay(full);
  assert.ok(display.startsWith('example.org/…/a-very-long-slug'));
  assert.ok(display.endsWith('…'));
  assert.ok(display.length <= 61);
  assert.equal(safeSourceUrl(full), full);
  assert.equal(sourceDisplay('javascript:alert(1)'), '');
});

test('chips usan una fila siempre que caben a 22px o más', () => {
  const layout = chooseChipLayout(['Uno', 'Dos', 'Tres'], 936, (_text, size) => size * 11, 'Medio: ejemplo');
  assert.equal(layout.columns, 3);
  assert.equal(layout.fontSize, 24);
  assert.equal(layout.items.length, 3);
});

test('chips que no caben forman 2x2 sin dejar un chip aislado', () => {
  const layout = chooseChipLayout(['País y sector', 'Vía del incidente', 'Fecha del reporte'], 936,
    (_text, size) => size * 15, 'Medio: ejemplo');
  assert.equal(layout.columns, 2);
  assert.equal(layout.items.length, 4);
  assert.equal(layout.items[3], 'Medio: ejemplo');
  assert.ok(layout.fontSize >= 22);
});

test('estimación conserva cifra y autor, y los desmentidos se muestran con contexto', () => {
  const data = { cifra_reportada: { valor: 'más de $133 millones', confirmada: false }, afirmaciones: [
    { campo:'cifra_reportada', texto:'Estimación', atribucion:'ZachXBT, no confirmada', estado:'estimacion' },
    { campo:'desmentido', texto:'El banco desmintió la vía Fortuneo.', atribucion:'Según el banco', estado:'disputado' },
    { campo:'comunicado_oficial', texto:'Comunicado oficial del miércoles.', atribucion:'Según el banco', estado:'confirmado' },
    { campo:'hecho_documentado', texto:'El banco declaró el impacto en sus clientes.', atribucion:'Según el banco', estado:'confirmado' },
  ] };
  assert.equal(displayReportedAmount(data.cifra_reportada.valor, false), '>133 M USD');
  const items = attributedItems(data, '', true);
  assert.ok(items[0].text.includes('133 M USD'));
  assert.ok(items[0].attribution.includes('ZachXBT'));
  assert.equal(items[1].attribution, 'Desmentido · Según el banco');
  assert.ok(attributedItems(data, '')[1].text.includes('miércoles'));
  assert.equal(attributionFor(data, 'hecho_documentado'), 'Según el banco');
});


test('portada nueva une hecho, organización y cifra sin duplicar', () => {
  const data = {organizacion:'Acme', distribucion_contexto:{}, cifra_reportada:{valor:'133 M USD',confirmada:false}};
  const title = coverHeadline(data,'Acme confirma un incidente');
  assert.equal(title,'Ciberataque a Acme: robo estimado en ~133 M USD (sin confirmar)');
  assert.equal(title.split('Acme').length - 1, 1);
  assert.equal(displayWeekday('Monday'),'');
  assert.equal(displayWeekday('ayer'),'');
  assert.equal(displayWeekday('2 de noviembre de 2026'),'2 de noviembre de 2026');
});


test('una leyenda por grupo mantiene las atribuciones originales', () => {
 const items=[{text:'Hecho A',attribution:'según el banco'}, {text:'Hecho B',attribution:'según el banco'}, {text:'Estimación',attribution:'estimación de X'}];
 const groups=attributionGroups(items);
 assert.equal(groups.length,2);
 assert.equal(groups[0].attribution,'según el banco');
 assert.equal(groups[0].items.length,2);
 assert.equal(groups[1].attribution,'estimación de X');
 assert.deepEqual(groups.flatMap(g=>g.items),items);
});

test('lectura y pregunta son independientes y opcionales', () => {
 assert.deepEqual(editorialClosing({}),{reading:'',question:''});
 assert.deepEqual(editorialClosing({lectura_cyberpulse:'  Mi lectura.  '}),{reading:'Mi lectura.',question:''});
 assert.deepEqual(editorialClosing({pregunta_cierre:'¿Qué opinas?'}),{reading:'',question:'¿Qué opinas?'});
 assert.deepEqual(editorialClosing({lectura_cyberpulse:[],pregunta_cierre:null}),{reading:'',question:''});
});

test('la atribución al pie no se repite al inicio de cada punto', () => {
  assert.equal(withoutLeadingAttribution('Según la fuente, la empresa confirmó el acceso.'), 'La empresa confirmó el acceso.');
  assert.equal(withoutLeadingAttribution('La empresa confirmó el acceso.'), 'La empresa confirmó el acceso.');
  assert.equal(withoutLeadingAttribution('Según X, sí.'), 'Según X, sí.');
});
