# Trazabilidad de Noticias en contexto

Este cambio solo aplica al análisis `enfoque=informativo`. No añade tablas ni
columnas SQLite, ni cambia RSS, renderizadores de reels, Meta o los controles de
publicación ambigua. El orquestador solo incorpora la salida «requiere revisión».

## Contrato compatible

- `cifra_reportada`: `null` por defecto; `{valor, atribucion, confirmada}`.
- `fecha_reporte`: `null` por defecto; `{fecha, quien_reporto, tipo?}`. `tipo`
  admite `independiente`, `oficial` o `no_especificado` (predeterminado).
- `afirmaciones`: `[]` por defecto; `{texto, atribucion,
  cita_literal_de_la_fuente, campo?, estado?}`. Estado predeterminado:
  `no_confirmado`; también admite `confirmado`, `estimacion`, `disputado`.
- `organizacion`: `""` por defecto, para la identificación visual literal.

Los JSON anteriores siguen siendo legibles. Los campos nuevos vacíos no se
añaden a la serialización histórica. Una generación informativa nueva debe
aportar la trazabilidad: los valores por defecto no autorizan una noticia nueva.

`campo` vincula explícitamente el texto público con su cita y su autor. Al
resolver el resultado, se conserva una única redacción de ese campo: `texto`
refleja el valor público; la respuesta original de Gemini permanece en auditoría.
No se altera ni inventa la cita. La cifra se presenta en formato compacto, sin
cambiar su valor, autor o carácter de estimación. Las fechas relativas de la
fuente no se convierten en fechas numéricas calculadas.

## Bloqueos

La comprobación local no llama a otra IA. Rechaza citas ausentes, cifras y
candidatos a nombres no encontrados, falta de cobertura, advertencias de
phishing sin fuente, estimaciones omitidas/convertidas en confirmadas, días sin
cita propia, caracterizaciones como «sofisticado» sin respaldo y desmentidos
omitidos. Las comprobaciones de nombres usan capitalización, incluidas marcas
como eMudhra, y exclusiones de palabras editoriales: son conservadoras, no NER
perfecto ni una prueba semántica universal. Los casos ambiguos necesitan revisión.

Tras los intentos de corrección, `RevisionEditorialRequerida` conserva el borrador
con `requiere_revision=true`, `revision_manual=true`, motivos y validación pendiente.
El orquestador registra el motivo y la revisión en SQLite y no llega al publicador.
`validar_paquete_publicacion` rechaza esa marca. El exportador de revisión puede
guardar y renderizar el borrador, lo que no autoriza su publicación.

## Prueba The Record

Fuente: https://therecord.media/french-bank-confirms-cyber-heist

Se descargó explícitamente el texto de esta URL para la prueba, sin modificar la
lista de hosts ni fuentes RSS del bot. `app.revisar_alerta --source-text` utiliza
ese texto guardado como entrada; nunca modifica el historial ni publica.

Artefactos locales: `cyberpulse-bot/media/traceability-record/`. Incluyen la
fuente exacta, respuestas/auditoría, JSON final, comprobaciones de contenido,
capturas y diff contra el checkpoint previo a esta ronda. La prueba usó el
modelo de respaldo ya configurado, sin modificar el modelo guardado en `.env`.
