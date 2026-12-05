import { useLayoutEffect } from 'react';
import { PASOS_AJUSTE, desborda, elegirAjuste } from './ajuste';

// Aplica --ajuste a la lámina y marca data-ajustado cuando termina, para que el
// generador capture la imagen después del último ajuste (fuentes y chips medidos).
export default function useAjuste(ref) {
  useLayoutEffect(() => {
    const root = ref.current;
    if (!root) return undefined;
    let activo = true;
    let espera;
    const ajustar = final => {
      if (!activo) return;
      const body = root.querySelector('.daily-content');
      const escala = elegirAjuste(PASOS_AJUSTE, paso => {
        root.style.setProperty('--ajuste', String(paso));
        return !desborda(root, body);
      });
      root.style.setProperty('--ajuste', String(escala));
      root.dataset.ajuste = String(escala);
      if (final) root.dataset.ajustado = 'true';
    };
    ajustar(false);
    document.fonts.ready.then(() => {
      ajustar(false);
      espera = setTimeout(() => ajustar(true), 150);
    });
    return () => { activo = false; clearTimeout(espera); };
  });
}
