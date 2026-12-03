"""Analiza una URL real y exporta una alerta para revisión, sin publicar ni tocar el historial."""

import argparse
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from google import genai
from PIL import Image

from app import config
from app.analizador import analizar_noticia, RevisionEditorialRequerida
from app.generador import generar_imagenes_carrusel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="Artículo HTTPS; se descarga con http_seguro")
    parser.add_argument("--title", required=True, help="Título real del artículo")
    parser.add_argument("--source-text", type=Path, help="Texto fuente local para una prueba aislada; no cambia la lista de fuentes del bot")
    parser.add_argument('--publication-date', default='', help='Fecha ISO verificada en los metadatos del artículo local')
    args = parser.parse_args()
    if urlsplit(args.url).scheme != "https":
        parser.error("La fuente debe usar HTTPS")
    if not config.GEMINI_API_KEY:
        parser.error("Falta GEMINI_API_KEY; no se ha llamado a la API")
    # Este módulo no importa publicadores, almacenamiento R2 ni historial_db.
    # No se inicia el centinela ni se lee/reserva una entrada RSS.
    config.DRY_RUN = True
    config.PUBLICAR_EN_X = False
    config.ALERTAS_VARIANTE = "clara"
    previous_dir = config.IMAGENES_DIR
    output = Path(__file__).resolve().parents[1] / "media/revision-alertas" / datetime.now(
        timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output.mkdir(parents=True, exist_ok=False)
    config.IMAGENES_DIR = output
    auditoria = []
    try:
        noticia = {"title": args.title, "link": args.url, "summary": ""}
        if args.publication_date:
            noticia['fecha_publicacion'] = args.publication_date
        if args.source_text:
            noticia["summary"] = args.source_text.read_text(encoding="utf-8")
        with genai.Client(api_key=config.GEMINI_API_KEY) as client:
            try:
                data = analizar_noticia(client, noticia, modelo=config.GEMINI_MODEL, auditoria=auditoria)
            except RevisionEditorialRequerida as exc:
                data = exc.borrador
                logging.warning("Borrador pendiente de revisión; exportación no publicable: %s", exc)
        data["meta"]["revision_exportada"] = True
        (output / "validacion.json").write_text(json.dumps({
            "requiere_revision": data["meta"].get("requiere_revision", False),
            "motivos": data["meta"].get("motivos_revision", [])}, ensure_ascii=False, indent=2), encoding="utf-8")
        (output / "analisis.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        paths = generar_imagenes_carrusel(data, variante_alerta="clara")
        if len(paths) not in (3, 4):
            raise RuntimeError("La revisión requiere tres o cuatro imágenes")
        sheet = Image.new("RGB", (1080, 1350), "#080f20")
        for index, path in enumerate(paths):
            with Image.open(path) as rendered:
                if rendered.size != (1080, 1350):
                    raise RuntimeError("Dimensiones incorrectas")
                sheet.paste(rendered.resize((540, 675), Image.Resampling.LANCZOS),
                            (index % 2 * 540, index // 2 * 675))
        sheet.save(output / "carousel.png")
        print("Revisión generada (sin publicar):", output)
        print("Visual:", data["meta"].get("visual_apoyo", {}).get("tipo", "ninguno"))
    finally:
        config.IMAGENES_DIR = previous_dir
        (output / "intentos.json").write_text(
            json.dumps(auditoria, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
