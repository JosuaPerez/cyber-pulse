# Caso real 01: Target (2013)

Diseño y animaciones procedentes del ZIP `cyberpulse_caso_real_01_fuentes.zip`
proporcionado por Josua (generado con Claude). Se conserva su composición;
se importa solo la plantilla, sin ejecutar los scripts ni el build.sh del archivo.
Fuentes Oswald, Space Grotesk y JetBrains Mono con licencias OFL incluidas.

## Preparación editorial (26 de octubre de 2026)

Caso histórico, no alerta actual. Revisión manual, no validación automática de noticias.

- [Informe del Senado, 26 de marzo de 2014](https://www.commerce.senate.gov/wp-content/uploads/media/doc/2014%200325%20Target%20Kill%20Chain%20Analysis.pdf): acceso mediante proveedor de climatización, malware en puntos de venta, alertas no atendidas; el propio informe recoge prensa y análisis y no se presenta como una investigación forense definitiva.
- [Comunicado inicial de Target, 19 de diciembre de 2013](https://corporate.target.com/news-features/article/2013/12/target-confirms-unauthorized-access-to-payment-car): aproximadamente 40 millones de cuentas de tarjetas, ventana inicial 27 de noviembre–15 de diciembre. Informes posteriores amplían esa ventana; el reel atribuye expresamente la inicial.
- [Actualización de Target, 10 de enero de 2014](https://corporate.target.com/press/release/2014/01/target-provides-update-on-data-breach-and-financial-performance): hasta 70 millones de personas con datos personales. No se suman a las cuentas de tarjetas.
- [Resultados de Target, 26 de febrero de 2014](https://corporate.target.com/press/release/2014/02/target-reports-fourth-quarter-and-full-year-2013-earnings): 61 millones de dólares de gastos brutos, 44 millones de seguro reconocido, 17 millones netos en el cuarto trimestre fiscal de 2013. No es el coste total histórico.

Correcciones frente al ZIP: primeras detecciones 28–30 NOV (no 15–28), confirmación pública
19 DIC (no 15), se elimina la cifra de 1,6 M$ no corroborada aquí por fuente primaria;
gastos brutos y magnitudes diferenciadas. Las preguntas finales son orientación editorial.

## Regenerar

Desde `cyberpulse-bot`, con las dependencias del runtime de reels y `GEMINI_API_KEY`
en el entorno o en `.env` (se carga solo para la voz, sin arrancar el bot):

```powershell
python -m app.reels.case_real --effects-video C:/Users/josua/Downloads/cyberpulse_caso_real_01.mp4
```

El MP4 local es opcional: únicamente aporta sus efectos originales, atenuados al 20 %.
Sin `--effects-video`, se genera voz sin esos efectos. No se descarga música.
No uses este argumento con un archivo que ya contenga narración.

Docker aislado, desde `cyberpulse-bot` (sin iniciar compose ni el bot):

```powershell
docker build -f Dockerfile.reels -t cyberpulse-reels:local .
docker run --rm --init --entrypoint python --mount "type=bind,source=$((Get-Location).Path)/media,target=/bot/media" cyberpulse-reels:local -m app.reels.case_real
```

Para Docker, pasa la clave como variable de entorno (`-e GEMINI_API_KEY`, cargada
previamente en la sesión; no escribas su valor en comandos ni logs).
Para conservar los efectos en Docker, monta también el MP4 original como archivo de solo lectura
y pásalo con `--effects-video /ruta/montada/original.mp4`.

Escenas y locución se editan en `content/reels/target-2013/case.json`. El reloj visual
de 50 segundos se mapea a una línea de tiempo más larga cuando una frase lo necesita.
No se acelera la voz. El mismo mapeo gobierna subtítulos, animaciones y efectos.
No aplica el límite de 21 segundos del piloto Mito vs. mecanismo.

El perfil de voz se guarda en `content/reels/voice-profile.json`: Gemini, Charon,
modelo y estilo del reel anterior de contraseñas. Se reutiliza la caché por texto,
voz, modelo y estilo. No hay cambio automático a Edge si Gemini falla. La generación
consume la cuota configurada del proveedor. `--voice` permite una modificación explícita.
El perfil queda también registrado junto al video. Otros generadores existentes
no cambian automáticamente de proveedor con este ajuste.
El 27/10/2026 se comprobó que los seis hashes de audio del piloto anterior
coinciden con este proveedor, voz, modelo y estilo. Ante HTTP 429 se permiten
cuatro intentos con esperas de 30/60/60 segundos, reutilizando los fragmentos
ya generados. Otros errores detienen la preparación.

Salida en `media/reels/target-2013-charon`: MP4 narrado 1080×1920 a 30 fps, H.264 a 5 Mbps,
AAC, portada, audio, SRT, vista previa HTML y tiempos. `verification.json` confirma
decodificación completa, dimensiones, duración, códec, audio y faststart. La revisión
estética/editorial final sigue siendo humana. No publica ni programa nada.
La versión anterior con Emilio se conserva en `media/reels/target-2013`.

## Caption

Una cuenta de proveedor puede abrir más puertas de las que imaginas.

El caso de Target en 2013 deja tres preguntas para tu equipo: ¿qué puede tocar cada
proveedor?, ¿cómo se protege su acceso?, ¿quién responde a las alertas?

Guárdalo para revisarlo esta semana.

Caso histórico. Diagramas ilustrativos. Las cifras de cuentas de tarjetas y personas
no deben sumarse; los 61 M$ son gastos brutos del cuarto trimestre fiscal de 2013,
antes del seguro. Fuentes y fechas: los cuatro documentos enlazados arriba.

#Ciberseguridad #SeguridadEmpresarial #GestionDeProveedores #CyberPulse
