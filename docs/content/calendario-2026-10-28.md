# CyberPulse · calendario operativo · 28 octubre–8 noviembre 2026

Actualizado: 27/10/2026. Horas de República Dominicana, America/Santo_Domingo (UTC−4).
Sustituye la planificación futura del calendario del 26/10. Solo Target y su historia están programados en Meta; el resto son propuestas pendientes de producir, revisar y programar.

## Calendario

| Fecha | Hora RD | Contenido | Estado |
| --- | --- | --- | --- |
| Mié 28/10 | 12:00 | Reel Caso real 01: Target 2013, voz Charon | Programado en Meta |
| Mié 28/10 | 12:15 | Historia independiente con la portada de Target | Programada en Meta; no es un enlace al reel |
| Jue 29/10 | 19:00 | Carrusel útil: «¿Un proveedor puede entrar a toda tu red?»; tres preguntas sobre accesos, doble factor y alertas | Por producir; derivado del caso, con fuentes y medidas verificadas |
| Jue 29/10 | 19:15 | Historia que invite a revisar la guía; encuesta si el editor lo permite | Pendiente |
| Vie 30/10 | 19:00 | Reel educativo: «Te llaman del banco y saben tu nombre. ¿Es suficiente?»; demostración ficticia y verificación por canal conocido | Guion pendiente de investigación y aprobación |
| Vie 30/10 | 19:15 | Historia de apoyo al reel | Pendiente |
| Sáb 31/10 | 12:00 | Historia: cómo verificamos una noticia, sin datos privados | Opcional, por preparar |
| Dom 01/11 | — | Revisar métricas y producir el siguiente lote | Sin obligación de publicar |
| Mar 03/11 | 19:00 | Reel demostración: «Borré una clave del archivo. ¿Ya desapareció?»; repositorio local y secreto ficticio | Pendiente; no reutilizar montaje anterior sin revisión |
| Jue 05/11 | 19:00 | Carrusel útil: «¿Pegas documentos del trabajo en una IA?»; qué revisar antes y cómo consultar la política interna | Pendiente; investigar controles y evitar promesas por tipo de plan |
| Vie 06/11 | 19:00 | Reel educativo: «Ese QR te pide iniciar sesión. Haz esta comprobación»; dominio de ejemplo y verificación independiente | Pendiente |
| Sáb 07/11 | 12:00 | Historias: respuesta a una pregunta recibida; si no hay, ejemplo identificado como ficticio | Opcional |
| Dom 08/11 | — | Revisión del piloto y siguiente lote | Completar 72 h del reel del viernes el lunes 09/11 |

Historias de apoyo a las piezas del 03, 05 y 06/11: 19:15 RD si están preparadas. No asumir que están programadas.

19:00 es una ventana de prueba: Meta mostró una recomendación de actividad a esa hora para el 28/10, no evidencia de una hora óptima universal. Mantener Target a las 12:00 acordadas. Comparar piezas a 24 h, 72 h y 7 días; temas y formatos distintos impiden atribuir diferencias solo al horario.

Desde el 01/11, si Meta sigue en America/New_York, 19:00 RD corresponde a 18:00 en ese selector. Confirmar siempre la zona del compositor.

## Noticias puntuales y activación gradual

1. Generar candidatos para revisión sin publicar. Existe `cyberpulse-bot/app/revisar_alerta.py`, que fuerza DRY_RUN y exporta una URL para revisión sin tocar el historial. No implica que todo el servicio esté configurado así.
2. Seleccionar por actualidad, audiencia identificable y acción útil respaldada por fuente primaria. Revisar identidad, versiones, explotación, medidas, duplicados y render. Un análisis válido de esquema no demuestra veracidad.
3. Piloto propuesto: como máximo una noticia seleccionada al día; cero si ninguna aporta. Este límite es editorial, todavía no está configurado ni comprobado en el servicio. Una alerta urgente puede desplazar una pieza planificada.
4. Primera etapa: aprobación humana de cada noticia y publicación individual. Antes de habilitar autonomía, comprobar en código y pruebas el límite diario, horarios, rechazo de evidencia insuficiente, duplicados, resultados ambiguos de Meta y parada operativa. No usar `reanudar_publicacion` como aprobación sin revisar su flujo real.
5. Activar después un piloto autónomo acotado, con registro de resultados y revisión diaria. Definir duración y criterios de salida antes del arranque; no prometer selección editorial automática si aún falta implementarla.

No se arrancó Docker ni se modificó .env, programación o publicación. La configuración actual tiene un intervalo predeterminado de ciclo de 900 s; eso no es un límite diario de publicaciones. El publicador Meta documenta cinco imágenes en un documento anterior, mientras el exportador de revisión exige cuatro: comprobar el contrato activo antes de publicar alertas nuevas.

## TikTok: piloto propuesto

Reutilizar dos vídeos originales por semana durante cuatro semanas, empezando por Target. Exportar el máster sin marcas de otra plataforma; revisar encuadre, subtítulos, caption y portada en TikTok. Mantener Charon para continuidad. No crear una segunda cadena de producción ni automatizar aún los envíos.

Usar voz original o música autorizada para TikTok; una licencia de Instagram no se presupone válida allí. Para uso comercial, consultar la Commercial Music Library y sus condiciones por región/uso: https://ads.tiktok.com/resources/help/article/how-to-use-the-commercial-music-library?lang=en-GB (consulta 27/10/2026).

Medir tiempo medio visto, finalización si está disponible, compartidos, visitas al perfil y seguidores atribuidos; comparar dentro de cada plataforma, sin equiparar sus vistas. Registrar minutos adicionales de trabajo. Decidir al cierre si la respuesta y el esfuerzo justifican continuar. La cuenta y las publicaciones de TikTok todavía no se crearon.

## Siguiente entrega

Preparar primero el carrusel de proveedores del 29/10 y el guion de la llamada del 30/10, con caption, hashtags pertinentes y ficha de audio. El carrusel debe ser una guía visual breve, no una transcripción del reel. Programar únicamente cuando los archivos finales estén revisados.
