"""Captura y comprueba tres o cuatro láminas, sin IA ni publicación."""
import argparse
import importlib.util
import json
import logging
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
LOG = logging.getLogger(__name__)


def slides_from_data(data):
    """Usa títulos de slides si están presentes; compatibilidad con JSON canónico."""
    if data.get("slides"):
        return data["slides"]
    a = data["alerta"]
    if "impacto_declarado" in a:
        spec = importlib.util.spec_from_file_location("noticias_contexto", ROOT / "cyberpulse-bot/app/noticias_contexto.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        a["distribucion_contexto"] = module.plan_contexto(a)
        return module.slides_contexto(a)
    return [
        {"type":"card_lo_esencial", "title":a["portada_titulo"], "description":a["resumen_hallazgo"]},
        {"type":"card_te_afecta", "title":"A quién le concierne", "description":a["hecho_documentado"]},
        {"type":"card_contexto", "title":"Qué sabemos y qué no", "description":a["detalle_analisis"]},
        {"type":"card_que_hacer", "title":"Cómo seguir este caso",
         "description":"Este resumen no incluye medidas de remediación verificadas.",
         "summary":["Consulta las actualizaciones de la fuente original.",
                    "Comparte el caso conservando su contexto y sus límites."]},
    ]


def inspect_layout(page, title, cover):
    return page.evaluate("""({title, cover}) => {
        const root = document.querySelector('.news-context');
        const main = root.querySelector('.news-main');
        const heading = root.querySelector('h1');
        const hs = getComputedStyle(heading);
        const box = root.getBoundingClientRect();
        const problems = [];
        if (!cover && heading.textContent !== title) problems.push('Título modificado');
        if (heading.clientHeight - parseFloat(hs.paddingBottom) > parseFloat(hs.lineHeight) * (cover ? 4 : 2) + 2)
            problems.push('Título supera el máximo de líneas');
        if (cover && parseFloat(hs.fontSize) < 72) problems.push('Titular menor de 72px');
        for (const node of root.querySelectorAll('h1,h2,p,li,figcaption,.news-chips span,.news-node span,.news-header,.news-footer,.news-source-full')) {
            const b = node.getBoundingClientRect();
            if (b.left < box.left + 71 || b.right > box.right - 71 || b.top < box.top + 71 || b.bottom > box.bottom - 71)
                problems.push('Fuera del margen: ' + node.className);
            if (node.scrollWidth > node.clientWidth + 2 || node.scrollHeight > node.clientHeight + 2)
                problems.push('Desbordamiento: ' + node.tagName + '.' + node.className + ' ' + node.scrollWidth + 'x' + node.scrollHeight + '/' + node.clientWidth + 'x' + node.clientHeight);
        }
        const footer = root.querySelector('.news-bottom').getBoundingClientRect();
        if (main.getBoundingClientRect().bottom > footer.top + 1 || main.scrollHeight > main.clientHeight + 2)
            problems.push('Contenido desborda o invade el pie');
        const mainBox = main.getBoundingClientRect();
        const lastContent = main.lastElementChild.getBoundingClientRect();
        const bottomBlankRatio = Math.max(0, mainBox.bottom-lastContent.bottom) / box.height;
        if(bottomBlankRatio > .20) problems.push('Más de 20% de espacio inferior vacío');
        for (const card of root.querySelectorAll('.news-card'))
            if(card.querySelectorAll('.news-attribution').length > 1) problems.push('Más de una atribución por tarjeta');
        const cards = [...root.querySelectorAll('.news-card')].map(card => {
            const style = getComputedStyle(card);
            const padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
            return {height:card.clientHeight, paddingRatio:padding/card.clientHeight};
        });
        if(cards.some(c => c.paddingRatio > .20)) problems.push('Tarjeta con más de 20% de relleno vertical');
        const gaps = [];
        for (const container of root.querySelectorAll('.news-main,.news-stack,.news-known,.news-unknown,.news-known ul,.news-unknown ul')) {
            const parent = container.getBoundingClientRect();
            let end = parent.top;
            let largest = 0;
            for (const child of container.children) {
                const b = child.getBoundingClientRect();
                largest = Math.max(largest,b.top-end);
                end = b.bottom;
            }
            // The latest layout intentionally keeps spare column space below
            // the text rather than enlarging its type or spreading the items.
            const column = container.matches('.news-known,.news-unknown');
            const bottomPadding = parent.bottom-end;
            if (!column) largest = Math.max(largest,bottomPadding);
            const ratio = largest / parent.height;
            gaps.push({container:container.className,largest,ratio,bottomPadding,column});
            if(ratio > .20) problems.push('Hueco vertical mayor de 20%: ' + container.className);
        }
        const columns = [...root.querySelectorAll('.news-knowledge-column')].map(n => n.getBoundingClientRect().height);
        if (columns.length && Math.abs(columns[0]-columns[1]) > 1) problems.push('Columnas de diferente altura');
        const columnFonts = [...root.querySelectorAll('.news-knowledge .news-card li:first-child')].map(n => getComputedStyle(n).fontSize);
        if(columnFonts.length && columnFonts[0] !== columnFonts[1]) problems.push('Tipografía desigual entre columnas');
        for (const column of root.querySelectorAll('.news-knowledge ul')) {
            if (column.children.length > 3) problems.push('Más de tres ítems');
            for (const item of column.querySelectorAll('li>span:last-child'))
                if (item.textContent[0] !== item.textContent[0].toLocaleUpperCase('es')) problems.push('Ítem sin mayúscula inicial');
        }
        for (const chip of root.querySelectorAll('.news-chips span')) {
            if (chip.clientHeight-24 > parseFloat(getComputedStyle(chip).lineHeight)+2) problems.push('Chip con más de una línea');
        }
        const chipRows = new Map();
        for (const chip of root.querySelectorAll('.news-chips span')) {
            const top = Math.round(chip.getBoundingClientRect().top);
            chipRows.set(top,(chipRows.get(top)||0)+1);
        }
        if(chipRows.size > 1 && [...chipRows.values()].some(count => count !== 2)) problems.push('Fila de chips incompleta');
        if (cover) {
            const subject = root.querySelector('.news-subject');
            if (subject && parseFloat(getComputedStyle(subject).fontSize) < 48) problems.push('Organización menor de 48px');
            if(!subject && !heading.textContent.includes('Ciberataque a ')) problems.push('Portada sin organización ni hecho');
            for (const icon of root.querySelectorAll('.news-node svg'))
                if (icon.getBoundingClientRect().width < 64 || icon.getBoundingClientRect().height < 64) problems.push('Icono menor de 64px');
        }
        if (root.querySelector('.news-source-full')) problems.push('Fuente duplicada');
        const sourceUrl = root.querySelector('.news-source-url');
        if (sourceUrl && sourceUrl.clientHeight > parseFloat(getComputedStyle(sourceUrl).lineHeight)+2) problems.push('URL con más de una línea');
        const cta = root.querySelector('.news-cta p');
        if(cta && cta.textContent !== 'Guárdalo y compártelo con su contexto') problems.push('CTA incorrecto');
        const intro = root.querySelector('.news-intro');
        const subtitleGap = intro ? intro.getBoundingClientRect().top-heading.getBoundingClientRect().bottom : null;
        if(subtitleGap !== null && subtitleGap > 20) problems.push('Hueco excesivo entre título y subtítulo');
        const rgb = color => (color.match(/[\\d.]+/g) || []).slice(0,3).map(Number);
        const luminance = values => values.map(v => v / 255).map(v => v <= .04045 ? v / 12.92 : ((v+.055)/1.055)**2.4)
            .reduce((sum,v,i) => sum+v*[.2126,.7152,.0722][i],0);
        let minContrast = Infinity;
        for (const node of root.querySelectorAll('*')) {
            if (![...node.childNodes].some(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim())) continue;
            const style = getComputedStyle(node);
            const minimum = node.matches('.news-source-url,.news-attribution,.news-opinion-kind') ? 20 : node.closest('.news-chips') ? 22 : 28;
            if (parseFloat(style.fontSize) < minimum || parseFloat(style.fontWeight) < 400)
                problems.push('Texto menor de 28px o peso 400: ' + node.className);
            let ancestor = node;
            while (ancestor && getComputedStyle(ancestor).backgroundColor === 'rgba(0, 0, 0, 0)') ancestor = ancestor.parentElement;
            const bg = getComputedStyle(ancestor || root).backgroundColor;
            const l1 = luminance(rgb(style.color)), l2 = luminance(rgb(bg));
            const ratio = (Math.max(l1,l2)+.05)/(Math.min(l1,l2)+.05);
            minContrast = Math.min(minContrast,ratio);
            if (ratio < 4.5) problems.push('Contraste menor de 4.5:1: ' + node.className);
        }
        return {problems, bottomBlankRatio, cards, gaps, columns, columnFonts, chipRows:[...chipRows.values()],
          titleTop:heading.getBoundingClientRect().top-box.top, subtitleGap, minContrast, fonts: ['Space Grotesk', 'JetBrains Mono'].map(f =>
            ({family:f,loaded:document.fonts.check('400 28px "' + f + '"')})), titleSize:hs.fontSize};
    }""", {"title": title, "cover": cover})


def render(args):
    host = urlsplit(args.url)
    if host.scheme != "http" or host.hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("La vista previa debe ser local")
    data = json.loads(args.input.read_text(encoding="utf-8"))
    slides = slides_from_data(data)
    if len(slides) not in (3, 4):
        raise ValueError("Se requieren tres o cuatro láminas")
    args.output.mkdir(parents=True, exist_ok=True)
    meta = data.get("meta", {})
    reports = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page(viewport={"width":1080,"height":1350}, device_scale_factor=1)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", lambda route: route.continue_()
                       if urlsplit(route.request.url).hostname == host.hostname else route.abort())
            for index, slide in enumerate(slides, 1):
                params = dict(slide, familia="alerta", alertVariant="clara", currentSlide=index, totalSlides=len(slides),
                              editorialData=json.dumps(data["alerta"], ensure_ascii=False),
                              sourceName=meta.get("fuente_nombre", ""), sourceUrl=meta.get("fuente_url", ""),
                              sourceDate=meta.get("fecha_fuente", meta.get("fuente_fecha", "")), preparedOn=args.prepared_on)
                params["summary"] = json.dumps(slide.get("summary", []), ensure_ascii=False)
                page.goto(args.url.rstrip("/") + "/?" + urlencode(params), wait_until="networkidle")
                page.locator('.news-context').wait_for()
                page.evaluate("async () => { await Promise.all([document.fonts.load('400 28px \"JetBrains Mono\"'), document.fonts.load('700 78px \"Space Grotesk\"')]); await document.fonts.ready; }")
                if index == 1:
                    page.locator('.news-chips[data-measured="true"]').wait_for()
                report = inspect_layout(page, slide["title"], index == 1)
                if errors or report["problems"] or not all(f["loaded"] for f in report["fonts"]):
                    page.screenshot(path=str(args.output / f"diagnostico_{index}.png"))
                    raise RuntimeError(f"Lámina {index}: {report}, errores: {errors}")
                page.screenshot(path=str(args.output / f"slide_{index}.png"))
                reports.append(report)
        finally:
            browser.close()
    (args.output / "verificacion.json").write_text(json.dumps(reports, ensure_ascii=False, indent=2), encoding="utf-8")
    sheet = Image.new("RGB", (1080,1350), "#080f20")
    for index in range(len(slides)):
        with Image.open(args.output / f"slide_{index+1}.png") as image:
            if image.size != (1080,1350):
                raise ValueError("Dimensiones incorrectas")
            sheet.paste(image.resize((540,675),Image.Resampling.LANCZOS), (index%2*540,index//2*675))
    sheet.save(args.output / "carousel.png")
    LOG.info("Láminas verificadas: %s", args.output.resolve())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5181")
    parser.add_argument("--input", type=Path, default=ROOT / "cyberpulse-templates/src/content/news-context-arkea.json")
    parser.add_argument("--output", type=Path, default=ROOT / "cyberpulse-bot/media/news-context-redesign")
    parser.add_argument("--prepared-on", default="", help="Fecha de preparación; nunca sustituye la fecha del medio")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    try:
        render(args)
    except Exception:
        LOG.exception("No se pudo verificar el carrusel; no se publicó nada")
        raise


if __name__ == "__main__":
    main()
