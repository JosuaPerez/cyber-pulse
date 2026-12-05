// Autoajuste: si el texto no cabe, la lámina reduce su contenido por pasos hasta
// un mínimo legible (80 %: un cuerpo de 28 px queda en ~22 px). Solo si ni así
// cabe, el generador lo marca como desborde y el borrador vuelve a redacción.
export const PASOS_AJUSTE = [1, 0.95, 0.9, 0.85, 0.8];

export function desborda(root, body) {
  const pasa = el => el && (el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1);
  return Boolean(pasa(root) || pasa(body));
}

// Devuelve el primer paso con el que la lámina cabe, o el último si ninguno cabe.
export function elegirAjuste(pasos, cabe) {
  for (const paso of pasos) {
    if (cabe(paso)) return paso;
  }
  return pasos.at(-1);
}
