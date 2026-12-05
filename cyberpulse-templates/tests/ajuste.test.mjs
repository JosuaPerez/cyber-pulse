import test from 'node:test';
import assert from 'node:assert/strict';
import { PASOS_AJUSTE, desborda, elegirAjuste } from '../src/ajuste.js';
import { preguntaCierre, readEditorial } from '../src/alert-support-data.js';

const caja = (scroll, client) => ({ scrollHeight: scroll, clientHeight: client, scrollWidth: 10, clientWidth: 10 });

test('el autoajuste elige el primer paso que cabe y nunca baja del mínimo', () => {
  assert.equal(elegirAjuste(PASOS_AJUSTE, () => true), 1);
  assert.equal(elegirAjuste(PASOS_AJUSTE, paso => paso <= 0.9), 0.9);
  assert.equal(elegirAjuste(PASOS_AJUSTE, () => false), 0.8);
  assert.ok(Math.min(...PASOS_AJUSTE) >= 0.8);
});

test('desborde mira la lámina y el contenido con un píxel de margen', () => {
  assert.equal(desborda(caja(1350, 1350), caja(801, 800)), false);
  assert.equal(desborda(caja(1350, 1350), caja(803, 800)), true);
  assert.equal(desborda(caja(1400, 1350), null), true);
});

test('la pregunta de cierre solo se usa si es una pregunta breve', () => {
  assert.equal(preguntaCierre('¿Tu servidor ya está en 2026.3?'), '¿Tu servidor ya está en 2026.3?');
  assert.equal(preguntaCierre('Guárdalo.'), '');
  assert.equal(preguntaCierre(`¿${'a'.repeat(120)}?`), '');
  const editorial = readEditorial(JSON.stringify({ audiencia: 'administradores', temporalidad: 'vigencia_no_confirmada',
    limite: 'No sabemos cuántos servidores siguen expuestos.', pregunta_cierre: '¿Ya actualizaste?' }));
  assert.equal(editorial.pregunta_cierre, '¿Ya actualizaste?');
});
