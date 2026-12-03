# Siguiente lote · llamada del supuesto banco

Preparado 02/11/2026. Rama `codex/bank-call-content`. Borradores para revisión; sin publicaciones ni cambios al bot.

## Piezas

- Reel narrado con el perfil central Charon: 31 segundos, cinco escenas. Llamada → petición de código → detenerse → contacto independiente → pregunta final.
- Carrusel de cuatro imágenes 1080×1350: guía breve de actuación, incluyendo qué hacer si ya se compartieron datos.
- Dos historias 1080×1920, sin enlace ni encuesta incrustados. Se pueden añadir nativamente cuando se programe.
- Caption con fuentes y cinco hashtags temáticos para reel y carrusel. Voz limpia, sin música ajena.

Fuentes y atribuciones: `cyberpulse-bot/content/reels/bank-call/fuentes.md`. No se usa una campaña real ni una entidad concreta. La petición de códigos se enmarca en llamadas inesperadas.

## Regeneración aislada

Desde `cyberpulse-bot`, con el entorno instalado y la clave del proveedor ya configurada:

```powershell
python -m app.reels.bank_call
# Solo imágenes, sin llamadas de voz:
python -m app.reels.bank_call --stills-only
```

No inicia Docker, compose, scheduler ni publicadores. Reutiliza la caché de voz existente. Salida: `cyberpulse-bot/media/reels/bank-call-charon/`. El render comparte el exportador verificado de Target; se renombra el archivo final para distinguir el contenido. Los límites del reel anterior de 19 s no se aplican. La comprobación de zonas seguras muestrea el texto principal de las cinco escenas, no certifica toda la animación.

## Orden de publicación propuesto

Primero revisar reel completo con sonido. Después elegir fecha futura y programar reel + historia de apoyo; publicar el carrusel al día siguiente o posterior, no los tres simultáneamente. El calendario de octubre no constituye una programación válida para noviembre. Confirmar hora dominicana; desde el 01/11 Nueva York está una hora detrás.

## Limpieza del perfil

Primero terminar y revisar las piezas nuevas. Después inventariar alertas por enlace, fecha, vistas/alcance, guardados, compartidos, utilidad vigente y posibles correcciones. No convertir métrica ausente en cero ni usar las capturas históricas como cifras actuales.

Priorizar para archivo reversible: avisos repetidos reemplazados por una versión mejor; noticias caducadas sin valor práctico; contenido con errores que podría inducir decisiones equivocadas. Las pocas vistas ayudan a ordenar la revisión, no bastan por sí solas. Conservar contenido útil, guías y publicaciones con valor de consulta. No hay evidencia aquí de que archivar provoque más distribución.

No se borró ni archivó ninguna publicación en esta preparación. Proponer un primer lote pequeño con sus enlaces y razón antes de una limpieza extensa. No borrar permanentemente sin confirmar el lote exacto.
