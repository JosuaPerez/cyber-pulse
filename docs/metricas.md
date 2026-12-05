# Métricas de publicaciones

`app/metricas.py` mide cada publicación de la cola **a las 24 horas y a las 72 horas** de salir. Guarda el alcance, los me gusta, los comentarios, los guardados, los compartidos y las interacciones totales. Además escribe un **informe semanal** en `data/informes/semana-AAAA-SS.md`, con el alcance medio y la mejor publicación de la semana.

Para elegir la mejor publicación, los guardados y los compartidos cuentan ×3, los comentarios ×2 y los me gusta ×1, porque guardar o compartir indica que el contenido fue útil.

## Estado: desactivado

La Graph API exige el permiso `instagram_manage_insights`. El token actual tiene `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments` y los permisos de página, pero no ese. Por eso `METRICAS_ACTIVAS=false` es el valor por defecto.

## Activar

1. En Meta for Developers, genera un token nuevo que incluya `instagram_manage_insights`, además de los permisos actuales.
2. Pon el token en `META_ACCESS_TOKEN` y `METRICAS_ACTIVAS=true` en `cyberpulse-bot/.env`.
3. Reinicia el bot reconstruyendo la imagen:

   ```bash
   docker compose up -d --build
   ```

4. Comprueba el token:

   ```bash
   docker compose exec bot-python python -m app.meta_graph check-token
   ```

   Si falta el permiso, avisa.

Una vez activado, el centinela captura en cada ciclo las mediciones que toquen y escribe el informe de la semana si aún no existe. Las métricas se leen de Meta, no se publica nada, así que funciona también con `DRY_RUN=true`. Aun así, solo hay métricas de lo que de verdad se publicó.

## Comandos

```bash
python -m app.metricas capturar          # captura ahora las mediciones pendientes
python -m app.metricas informe --dias 7  # escribe el informe y muestra su ruta
```

## Migración y rollback

- **SQLite:** es una migración aditiva. Al primer uso se crea la tabla `metricas_publicacion` con `CREATE TABLE IF NOT EXISTS`. No se modifica ninguna tabla existente.
- **Configuración:** hay una variable nueva y opcional, `METRICAS_ACTIVAS`, que por defecto vale `false`.
- **Rollback:** haz `git revert` y reconstruye la imagen. La tabla queda inerte. Si quieres, puedes borrarla con `DROP TABLE metricas_publicacion;`.
