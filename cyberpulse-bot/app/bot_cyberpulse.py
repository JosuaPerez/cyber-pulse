import logging
import argparse
import json
import signal
import threading
import time
from enum import Enum

import requests
from google import genai

from app import borradores, cola, config, metricas, reels_programados
from app.almacenamiento_r2 import subir_imagen_publica
from app.analizador import (ErrorAnalisis, NoticiaDescartada, analizar_noticia,
                            ServicioIATemporalmenteNoDisponible, RevisionEditorialRequerida)
from app.alertas_v3 import validar_paquete_publicacion
from app.historial_db import (
    actualizar_estado,
    inicializar_db,
    marcar_revision_manual,
    posponer_por_servicio_ia,
    registrar_fallo,
    registrar_publicacion_ambigua,
)
from app.lector_rss import obtener_noticia_nueva
from app.generador import (DesbordeDiapositiva, cantidad_imagenes_esperada,
                           generar_imagenes_carrusel, preparar_carpeta_ejecucion)
from app.meta_graph import MetaError, leer_respuesta, registrar_estado_token
from app.publicador_x import publicar_hilo_x
from app.revision_local import guardar_revision

logger = logging.getLogger(__name__)


def configurar_logging():
    """Solo en el punto de entrada: importar el módulo no debe reconfigurar el logging."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


class ResultadoPublicacion(Enum):
    PUBLICADA = "publicada"
    FALLIDA = "fallida"
    AMBIGUA = "ambigua"

class CyberPulseBot:
    def __init__(self):
        config.validar_config_publicacion()
        self.access_token = config.META_ACCESS_TOKEN
        self.ig_user_id = config.IG_USER_ID
        self.meta_base_url = (
            f"https://graph.facebook.com/{config.META_GRAPH_VERSION}"
        )
        self.gemini_client = (genai.Client(api_key=config.GEMINI_API_KEY)
                              if config.IA_PROVEEDOR == "gemini" else None)
        self.session = requests.Session()
        if self.access_token:
            self.session.headers.update(
                {"Authorization": f"Bearer {self.access_token}"}
            )
        self.ultimo_meta_post_id = None

    def analizar_noticia_con_ia(self, noticia_rss):
        """Procesa una noticia nueva en el contrato validado de cuatro diapositivas."""
        logger.info("Procesando noticia con Gemini: %s", noticia_rss["title"])
        try:
            return analizar_noticia(
                self.gemini_client,
                noticia_rss,
                modelo=config.GEMINI_MODEL,
            )
        except NoticiaDescartada as exc:
            clave = noticia_rss.get("clave_historial", noticia_rss["title"])
            actualizar_estado(clave, "descartada", ultimo_error=str(exc))
            logger.info("Noticia descartada: %s", exc)
            return None
        except ServicioIATemporalmenteNoDisponible:
            clave = noticia_rss.get("clave_historial", noticia_rss["title"])
            guardada = posponer_por_servicio_ia(clave)
            logger.warning(
                "Gemini no pudo responder. No se publicó nada. %s",
                "Noticia aplazada; --once termina aquí. El próximo ciclo podrá reintentar."
                if guardada else "No se modificó la noticia: conserva su bloqueo o estado previo.",
            )
            return None
        except RevisionEditorialRequerida as exc:
            clave = noticia_rss.get("clave_historial", noticia_rss["title"])
            actualizar_estado(clave, "fallida", ultimo_error=str(exc))
            marcar_revision_manual(clave)
            logger.error("Noticia bloqueada; requiere revisión, sin publicar: %s", exc)
            return None
        except ErrorAnalisis as exc:
            clave = noticia_rss.get("clave_historial", noticia_rss["title"])
            requiere_revision = registrar_fallo(clave, str(exc))
            logger.error("No se pudo analizar la noticia: %s", exc)
            if requiere_revision:
                logger.error(
                    "La noticia alcanzo el maximo de intentos y requiere revision manual"
                )
            return None

    def _respuesta_json(self, response, operacion):
        """JSON de Meta o None; registra el código de error real (190, 4, 36003...)."""
        try:
            return leer_respuesta(response)
        except MetaError as exc:
            if exc.token_invalido:
                logger.critical(
                    "Token de Meta inválido o caducado durante %s: %s. "
                    "Renueva META_ACCESS_TOKEN; no se publicará nada hasta entonces.",
                    operacion, exc.resumen(),
                )
            elif exc.limite_de_uso:
                logger.error("Límite de uso de Meta durante %s: %s", operacion, exc.resumen())
            else:
                logger.error("Error en respuesta de Meta durante %s: %s", operacion, exc.resumen())
            return None

    def crear_item_carrusel(self, image_url):
        """Inyecta la URL pública en Meta para crear un contenedor individual."""
        url = f"{self.meta_base_url}/{self.ig_user_id}/media"
        payload = {
            'image_url': image_url, 
            'is_carousel_item': 'true',
        }
        try:
            response = self.session.post(url, data=payload, timeout=config.HTTP_TIMEOUT)
        except requests.RequestException as exc:
            logger.error("Error de red al crear item de carrusel: %s", exc)
            return None

        res = self._respuesta_json(response, "crear item de carrusel")
        if res is None:
            return None
        
        if 'id' not in res:
            logger.error("Meta rechazo la imagen %s: %s", image_url, res)
            return None
            
        return res.get('id')

    def esperar_contenedor_finalizado(self, container_id, timeout=None):
        """Espera hasta que Meta termine de procesar un contenedor.

        FIX 3: registra progreso periódicamente para que quede claro que el
        proceso sigue vivo durante el sondeo (antes se quedaba en silencio
        hasta 90s, lo que hacía parecer que el bot estaba trabado).
        """
        url = f"{self.meta_base_url}/{container_id}"
        limite = timeout or config.META_POLL_TIMEOUT
        inicio = time.monotonic()
        espera = config.META_POLL_INTERVAL
        espera_maxima = config.META_POLL_INTERVAL * 4

        while True:
            transcurrido = time.monotonic() - inicio
            if transcurrido >= limite:
                break

            try:
                response = self.session.get(
                    url,
                    params={
                        "fields": "status_code",
                    },
                    timeout=config.HTTP_TIMEOUT,
                )
            except requests.RequestException as exc:
                # El mensaje de requests puede incluir la URL; solo se registra el tipo.
                logger.error("Error de red consultando el contenedor Meta %s: %s",
                             container_id, type(exc).__name__)
                return False

            estado = self._respuesta_json(response, "consultar estado del contenedor")
            if estado is None:
                return False

            status_code = estado.get("status_code")
            if status_code in {"FINISHED", "PUBLISHED"}:
                return True
            if status_code in {"ERROR", "EXPIRED"}:
                logger.error("Meta marco el contenedor %s como %s", container_id, status_code)
                return False

            logger.info(
                "Esperando a que Meta procese el contenedor %s... "
                "(%.0fs transcurridos de %s maximo, estado actual: %s) "
                "NO cancelar, esto es normal.",
                container_id,
                transcurrido,
                limite,
                status_code,
            )
            time.sleep(espera)
            espera = min(espera * 2, espera_maxima)

        logger.error(
            "Timeout esperando el contenedor Meta %s tras %s segundos",
            container_id,
            limite,
        )
        return False

    def publicar_carrusel_local(self, rutas_imagenes, caption, clave_historial=None, *, cantidad_esperada=5):
        """Orquesta la subida, ensamblaje y publicación del carrusel completo.

        FIX 1: en cuanto Meta confirma la publicación, se escribe
        inmediatamente el estado "publicada_meta" en SQLite, en la misma
        función y sin ninguna otra operación de por medio. Así, si el
        proceso se interrumpe justo después, el post ya queda registrado
        como publicado y no se vuelve a publicar en el siguiente ciclo.
        """
        # Se reinicia en cada llamada: si esta publicación no llega a
        # confirmarse, ultimo_meta_post_id debe quedar en None, no arrastrar
        # el id de una noticia anterior.
        self.ultimo_meta_post_id = None

        if not clave_historial:
            raise ValueError(
                "clave_historial es obligatoria para publicar de forma reconciliable"
            )

        if cantidad_esperada not in {3, 4, 5}:
            raise ValueError("La cantidad esperada debe ser 3, 4 o 5")
        if len(rutas_imagenes) != cantidad_esperada:
            logger.error(
                "Se requieren exactamente %d imagenes para publicar; se recibieron %d",
                cantidad_esperada,
                len(rutas_imagenes),
            )
            return ResultadoPublicacion.FALLIDA

        item_ids = []
        for indice, ruta in enumerate(rutas_imagenes, 1):
            url_publica = subir_imagen_publica(ruta)
            item_id = self.crear_item_carrusel(url_publica) if url_publica else None
            # Cada hijo debe estar FINISHED antes de ensamblar el carrusel; si no,
            # Meta puede rechazar o dejar en ERROR el contenedor padre.
            if not item_id or not self.esperar_contenedor_finalizado(item_id):
                logger.error(
                    "No se publicara un carrusel incompleto: fallo en la imagen %d/%d "
                    "(items creados que Meta descartará al caducar: %s)",
                    indice,
                    len(rutas_imagenes),
                    ", ".join(item_ids) or "ninguno",
                )
                return ResultadoPublicacion.FALLIDA
            item_ids.append(item_id)

        logger.info("Ensamblando estructura del carrusel en Meta")
        url_carousel = f"{self.meta_base_url}/{self.ig_user_id}/media"
        payload_carousel = {
            'media_type': 'CAROUSEL',
            'children': ','.join(item_ids),
            'caption': caption,
        }
        try:
            response_carousel = self.session.post(
                url_carousel,
                data=payload_carousel,
                timeout=config.HTTP_TIMEOUT,
            )
        except requests.RequestException as exc:
            logger.error("Error de red al ensamblar el carrusel: %s", exc)
            return ResultadoPublicacion.FALLIDA

        res_carousel = self._respuesta_json(response_carousel, "ensamblar carrusel")
        if res_carousel is None:
            return ResultadoPublicacion.FALLIDA
        
        if 'id' not in res_carousel:
            logger.error("Error al ensamblar el carrusel en Meta: %s", res_carousel)
            return ResultadoPublicacion.FALLIDA
            
        creation_id = res_carousel['id']

        if not self.esperar_contenedor_finalizado(creation_id):
            return ResultadoPublicacion.FALLIDA

        return self._publicar_contenedor(creation_id, clave_historial)

    def publicar_reel_local(self, ruta_video, caption):
        """Sube el MP4 a R2, crea un contenedor REELS y lo publica.

        Los reels no tienen fila en `publicaciones`: su estado vive en la cola.
        """
        self.ultimo_meta_post_id = None
        url_publica = subir_imagen_publica(ruta_video)
        if not url_publica:
            return ResultadoPublicacion.FALLIDA
        try:
            response = self.session.post(
                f"{self.meta_base_url}/{self.ig_user_id}/media",
                data={"media_type": "REELS", "video_url": url_publica,
                      "caption": caption, "share_to_feed": "true"},
                timeout=config.HTTP_TIMEOUT,
            )
        except requests.RequestException as exc:
            logger.error("Error de red al crear el contenedor del reel: %s", type(exc).__name__)
            return ResultadoPublicacion.FALLIDA
        res = self._respuesta_json(response, "crear contenedor de reel")
        if not res or "id" not in res:
            return ResultadoPublicacion.FALLIDA
        creation_id = res["id"]
        if not self.esperar_contenedor_finalizado(creation_id, timeout=config.META_REEL_POLL_TIMEOUT):
            return ResultadoPublicacion.FALLIDA
        return self._publicar_contenedor(creation_id, None)

    def _publicar_contenedor(self, creation_id, clave_historial):
        """media_publish de un contenedor ya FINISHED. Sin clave, no toca `publicaciones`."""
        if clave_historial:
            actualizar_estado(
                clave_historial,
                "renderizada",
                meta_creation_id=creation_id,
                meta_publicacion_pendiente=1,
            )

        logger.info("Enviando orden de publicacion final a Meta")
        url_publish = f"{self.meta_base_url}/{self.ig_user_id}/media_publish"
        try:
            response_final = self.session.post(
                url_publish,
                data={
                    'creation_id': creation_id,
                },
                timeout=config.HTTP_TIMEOUT,
            )
        except requests.RequestException as exc:
            logger.critical(
                "Resultado ambiguo al publicar el carrusel %s: %s",
                creation_id,
                exc,
            )
            if clave_historial:
                registrar_publicacion_ambigua(
                    clave_historial,
                    creation_id,
                    f"Respuesta de media_publish no confirmada: {exc}",
                )
            return ResultadoPublicacion.AMBIGUA

        res_final = self._respuesta_json(response_final, "publicar carrusel")
        if res_final is None:
            if clave_historial:
                registrar_publicacion_ambigua(
                    clave_historial,
                    creation_id,
                    "Meta devolvio una respuesta HTTP o JSON no verificable",
                )
            return ResultadoPublicacion.AMBIGUA

        if 'id' not in res_final:
            logger.error("Error en la publicacion final del carrusel: %s", res_final)
            if clave_historial:
                actualizar_estado(
                    clave_historial,
                    "renderizada",
                    meta_publicacion_pendiente=0,
                    ultimo_error=f"Meta rechazo media_publish: {res_final}",
                )
            return ResultadoPublicacion.FALLIDA

        # === A partir de aquí, Meta YA confirmó el post. ===
        # Ninguna línea de aquí en adelante debe ser una llamada de red
        # bloqueante ni nada que pueda demorar: escribir en SQLite es
        # prácticamente instantáneo, minimizando al máximo la ventana en la
        # que un Ctrl+C podría dejar el post publicado sin registrar.
        self.ultimo_meta_post_id = res_final['id']
        logger.info("Carrusel publicado. ID de post: %s", res_final['id'])

        try:
            if clave_historial:
                actualizar_estado(
                    clave_historial,
                    "publicada_meta",
                    meta_post_id=res_final['id'],
                )
        except Exception:
            # No relanzamos: el post YA está en Instagram. Si esta escritura
            # falla, procesar_una_noticia tiene un intento de respaldo usando
            # el mismo ultimo_meta_post_id.
            logger.exception(
                "El post se publico en Meta (id=%s) pero no se pudo "
                "registrar de inmediato en SQLite; se reintentara.",
                res_final['id'],
            )

        return ResultadoPublicacion.PUBLICADA

INTERVALO_REVISION_TOKEN = 24 * 3600
detener = threading.Event()


def _solicitar_parada(signum, _frame):
    """SIGTERM (docker stop) no interrumpe el ciclo: se termina y luego se sale."""
    if not detener.is_set():
        logger.warning(
            "Señal %s recibida: se terminará el ciclo en curso y el centinela se detendrá.",
            signal.Signals(signum).name,
        )
    detener.set()


def instalar_manejador_parada():
    signal.signal(signal.SIGTERM, _solicitar_parada)


def comprobar_token(bot):
    """Avisa en el log si el token caduca pronto. Solo aplica si se va a publicar."""
    if config.DRY_RUN or not bot.access_token:
        return None
    return registrar_estado_token(bot.session)


def ejecutar_modo_centinela():
    inicializar_db()
    bot = CyberPulseBot()
    logger.info("CyberPulse Centinela iniciado")
    ultima_revision_token = None

    while not detener.is_set():
        ahora = time.monotonic()
        if (ultima_revision_token is None
                or ahora - ultima_revision_token >= INTERVALO_REVISION_TOKEN):
            comprobar_token(bot)
            ultima_revision_token = ahora
        try:
            publicar_desde_cola(bot)
            metricas.capturar_si_activas()
            reels_programados.ciclo()
            procesar_una_noticia(bot)
        except KeyboardInterrupt:
            logger.critical("Interrupcion manual (Ctrl+C) recibida. Deteniendo el centinela.")
            raise
        except Exception:
            logger.exception("Fallo no controlado al procesar una noticia")

        if detener.is_set():
            break
        logger.info(
            "Proximo escaneo en %s segundos",
            config.INTERVALO_CICLO_SEGUNDOS,
        )
        detener.wait(config.INTERVALO_CICLO_SEGUNDOS)

    logger.info("Centinela detenido de forma ordenada")


def publicador_para(bot):
    """Adapta publicar_carrusel_local a la firma que espera app.cola."""
    def publicar(item, rutas, caption, datos):
        bot.ultimo_meta_post_id = None
        if item.get("tipo") == "reel":
            resultado = bot.publicar_reel_local(str(rutas[0]), caption)
            return resultado.value, bot.ultimo_meta_post_id
        resultado = bot.publicar_carrusel_local(
            [str(r) for r in rutas], caption,
            clave_historial=item["clave_historial"], cantidad_esperada=len(rutas),
        )
        post_id = bot.ultimo_meta_post_id
        if resultado is ResultadoPublicacion.PUBLICADA:
            if post_id:
                # Respaldo idempotente por si la escritura inmediata falló.
                actualizar_estado(item["clave_historial"], "publicada_meta", meta_post_id=post_id)
            hilo_x = datos.get("hilo_x")
            if config.PUBLICAR_EN_X and hilo_x:
                try:
                    publicar_hilo_x([str(r) for r in rutas], datos)
                except Exception:
                    logger.exception("Fallo al publicar el hilo en X")
        return resultado.value, post_id
    return publicar


def publicar_desde_cola(bot):
    """Publica como máximo un paquete aprobado cuya franja haya llegado."""
    try:
        cola.avisar_pendientes()
        return cola.publicar_pendientes(publicador_para(bot))
    except Exception:
        # La cola no debe impedir que el ciclo siga generando borradores.
        logger.exception("Fallo al procesar la cola de publicación")
        return None


def siguiente_de_cola():
    """Modo claude_code: abre solicitudes y devuelve (noticia, datos) del primer borrador válido."""
    cola = borradores.rutas()
    for ident in borradores.expirar_solicitudes(cola):
        logger.warning("Solicitud de borrador %s expirada sin respuesta", ident)
    try:
        creadas = borradores.preparar_solicitudes(cola)
        if creadas:
            logger.info("Solicitudes nuevas para Claude Code: %s",
                        ", ".join(s["id"] for s in creadas))
    except Exception:
        # Un fallo de RSS no debe impedir publicar un borrador ya validado.
        logger.exception("No se pudieron preparar solicitudes nuevas")

    resultado = borradores.siguiente_borrador_valido(cola)
    if resultado is None:
        logger.info("Sin borradores validados pendientes")
        return None, None
    logger.info("Borrador %s validado: %s", resultado.id, resultado.noticia.get("title"))
    return resultado.noticia, resultado.datos


def procesar_una_noticia(bot):
    """Procesa como maximo una noticia y deja el estado en el historial si publica."""
    noticia = None
    # Nunca se debe heredar el ID confirmado de una noticia anterior. Si la
    # siguiente falla antes de llegar a Meta, conservarlo marcaría la noticia
    # equivocada como publicada.
    bot.ultimo_meta_post_id = None
    try:
        if config.IA_PROVEEDOR == "claude_code":
            noticia, datos_procesados = siguiente_de_cola()
            if not noticia:
                return
        else:
            noticia = obtener_noticia_nueva()
            if not noticia:
                logger.info("Sin amenazas nuevas")
                return

            datos_procesados = bot.analizar_noticia_con_ia(noticia)
            if not datos_procesados:
                return

        validar_paquete_publicacion(datos_procesados)

        clave = noticia["clave_historial"]
        meta = datos_procesados.get("meta", {})
        actualizar_estado(
            clave,
            "analizada",
            cves=meta.get("cves", []),
            severidad=meta.get("severidad"),
        )

        logger.info("Generando carrusel")
        try:
            rutas_carrusel = generar_imagenes_carrusel(
                datos_procesados, destino=preparar_carpeta_ejecucion(clave)
            )
        except DesbordeDiapositiva as exc:
            if config.IA_PROVEEDOR != "claude_code":
                raise
            # El borrador es válido pero no cabe: vuelve al redactor con la corrección
            # exacta en lugar de perder la noticia (cuenta como intento).
            borradores.reabrir_por_desborde(noticia, datos_procesados, exc.indice, exc.tipo)
            return
        if not rutas_carrusel:
            raise RuntimeError("No se generaron imagenes para el carrusel")
        esperadas = cantidad_imagenes_esperada(meta)
        if len(rutas_carrusel) != esperadas:
            raise RuntimeError(f"Carrusel incompleto: {len(rutas_carrusel)}/{esperadas}")
        actualizar_estado(clave, "renderizada")

        caption = datos_procesados.get("caption", "")
        hilo_x = datos_procesados.get("hilo_x")

        # Nada se publica en este ciclo: el paquete entra en la cola y sale en su
        # franja (tras aprobarse en MODO_PUBLICACION=revision). Así se publica
        # exactamente lo que se revisó y se respeta el tope diario.
        paquete = guardar_revision(datos_procesados, rutas_carrusel, clave)
        item = cola.encolar(clave, noticia.get("title", ""), datos_procesados, paquete)
        marcar_revision_manual(clave)
        if item["estado"] == "aprobada":
            logger.info("Cola #%s programada para %s UTC: %s", item["id"],
                        item["programada_para"], noticia.get("title"))
        else:
            logger.info("Cola #%s espera revisión: python -m app.cola ver %s",
                        item["id"], item["id"])

        if config.DRY_RUN:
            logger.info("DRY_RUN activo. Meta del analisis: %s", meta)
            logger.info("DRY_RUN activo. Caption completo: %s", caption)
            if hilo_x:
                logger.info("DRY_RUN activo. Hilo de X: %s", hilo_x)

            archivo_pendiente = config.IMAGENES_DIR.parent / "post_pendiente.txt"
            (config.IMAGENES_DIR.parent / "analisis_pendiente.json").write_text(
                json.dumps(datos_procesados, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (config.IMAGENES_DIR.parent / "referencia_tecnica.txt").write_text(
                f"Fuente: {meta.get('fuente_url', '')}\n\n"
                f"{datos_procesados.get('alerta', {}).get('detalle_analisis', '')}\n\n"
                "Material técnico para revisión; no implica compromiso de un equipo.\n",
                encoding="utf-8",
            )
            with archivo_pendiente.open("w", encoding="utf-8") as archivo:
                archivo.write("CAPTION\n")
                archivo.write(caption)
                archivo.write("\n\n--------------------\n\n")
                for indice, tweet in enumerate(hilo_x or [], 1):
                    archivo.write(f"Tweet {indice}\n{tweet}\n\n")
                archivo.write(
                    f"Severidad: {meta.get('severidad', '')}\n"
                    f"CVEs: {', '.join(meta.get('cves', []))}\n"
                )
                archivo.write(f"\nImágenes del carrusel completo: {esperadas}\n")
                for ruta in rutas_carrusel:
                    archivo.write(f"{ruta}\n")
            logger.info("Post pendiente guardado en: %s", archivo_pendiente)

    except KeyboardInterrupt:
        # FIX 4: si Meta ya habia confirmado el post antes de la
        # interrupcion, lo dejamos registrado como publicada_meta en vez de
        # dejarlo en un estado no terminal que provoque una republicacion.
        if noticia and bot.ultimo_meta_post_id:
            try:
                actualizar_estado(
                    noticia["clave_historial"],
                    "publicada_meta",
                    meta_post_id=bot.ultimo_meta_post_id,
                )
            except Exception:
                logger.exception("No se pudo persistir el estado tras la interrupcion")
            logger.critical(
                "Interrumpido con Ctrl+C, pero Meta ya habia confirmado el "
                "post %s: quedo registrado como publicada_meta. NO se "
                "volvera a publicar.",
                bot.ultimo_meta_post_id,
            )
        elif noticia:
            logger.critical(
                "Interrumpido con Ctrl+C durante el procesamiento de '%s'. "
                "Verifica manualmente en Instagram si el post llego a "
                "publicarse antes de dejar correr el bot de nuevo.",
                noticia.get("title"),
            )
        raise

    except Exception as exc:
        if noticia:
            # FIX 2: si Meta ya habia confirmado el post, nunca lo marcamos
            # como "fallida" (eso causaria una republicacion). Lo dejamos
            # como publicada_meta, aunque algo posterior (por ejemplo,
            # publicar en X) haya fallado.
            if bot.ultimo_meta_post_id:
                try:
                    actualizar_estado(
                        noticia["clave_historial"],
                        "publicada_meta",
                        meta_post_id=bot.ultimo_meta_post_id,
                    )
                except Exception:
                    logger.exception("No se pudo persistir publicada_meta tras el error")
            else:
                registrar_fallo(noticia["clave_historial"], str(exc))
        raise

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CyberPulse: ciclo de noticias y revisión")
    parser.add_argument("--once", action="store_true", help="Procesar como máximo una noticia y salir")
    args = parser.parse_args()
    configurar_logging()
    instalar_manejador_parada()
    if args.once:
        inicializar_db()
        bot = CyberPulseBot()
        comprobar_token(bot)
        publicar_desde_cola(bot)
        procesar_una_noticia(bot)
    else:
        ejecutar_modo_centinela()
