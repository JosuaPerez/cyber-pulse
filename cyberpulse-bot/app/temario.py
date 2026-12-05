"""Temario de los reels «CyberPulse en 2 minutos».

Cada tema es una pieza autocontenida para un público mixto: quien empieza entiende el
concepto y quien ya sabe se lleva el detalle técnico. Los ataques se explican siempre en
un laboratorio (CTF, DVWA, Web Security Academy, máquinas propias) y cada reel termina
con la defensa. El orden alterna categorías y niveles para que el perfil no repita tema.

Campos: id (clave estable, se marca como `reel:<id>` al usarse), titulo, serie (rótulo
corto de la cabecera), categoria, nivel (basico, intermedio, avanzado) y brief.
"""

CATEGORIAS = ("web", "redes", "sistemas", "osint", "cripto", "defensa", "herramientas")
NIVELES = ("basico", "intermedio", "avanzado")


def _t(id, titulo, serie, categoria, nivel, brief):
    return {"id": id, "titulo": titulo, "serie": serie, "categoria": categoria,
            "nivel": nivel, "brief": brief}


TEMARIO_REELS = [
    _t("nmap-reconocimiento-basico", "Nmap: tu primer escaneo", "NMAP", "herramientas", "basico",
       "Qué es un puerto y un servicio; nmap -sV contra una máquina de laboratorio (10.10.10.5); "
       "cómo leer la salida (PORT, STATE, SERVICE, VERSION) y por qué solo se escanea con permiso."),
    _t("filtros-wireshark-esenciales", "Wireshark: 5 filtros que usarás siempre", "WIRESHARK",
       "herramientas", "basico",
       "Filtros de visualización: http, dns, ip.addr==, tcp.port==, tcp.flags.syn==1 && "
       "tcp.flags.ack==0. Qué patrón sospechoso ayuda a ver cada uno en una captura de práctica."),
    _t("sqli-login-bypass", "Inyección SQL en un login", "SQLi", "web", "basico",
       "Consulta construida concatenando texto; payload ' OR 1=1 -- - en un laboratorio; por qué "
       "la condición siempre es verdadera; defensa con consultas parametrizadas."),
    _t("nosql-injection-operadores", "Inyección NoSQL con operadores", "NoSQL", "web", "intermedio",
       "MongoDB recibe JSON; si la app acepta objetos del usuario, {\"$ne\": \"x\"} cambia la "
       "consulta de login; extracción con $regex carácter a carácter; defensa: tipar y validar "
       "la entrada y rechazar claves que empiecen por $."),
    _t("xss-reflejado", "XSS reflejado", "XSS", "web", "basico",
       "Un parámetro de búsqueda que se pinta sin escapar; <script> frente a un atributo "
       "onerror; qué puede hacer el script (leer el DOM, actuar como la víctima); defensa: "
       "escapar según el contexto, CSP y cookies HttpOnly."),
    _t("idor-cambiar-un-id", "IDOR: cambia un número, ve otra cuenta", "IDOR", "web", "basico",
       "GET /api/facturas/1001 → 1002 devuelve datos de otro usuario; por qué falla la "
       "autorización a nivel de objeto (OWASP API1); defensa: comprobar propiedad en el servidor."),
    _t("hashes-no-son-cifrado", "Hash no es cifrado", "HASHES", "cripto", "basico",
       "Diferencia entre hash (una vía) y cifrado (reversible con clave); por qué MD5/SHA1 "
       "sin sal se rompen con diccionarios; bcrypt/argon2 con sal y coste."),
    _t("puertos-y-servicios-comunes", "Los puertos que más verás", "PUERTOS", "redes", "basico",
       "22 SSH, 53 DNS, 80/443 HTTP(S), 445 SMB, 3389 RDP, 3306 MySQL: qué hay detrás de cada "
       "uno y cuáles nunca deberían quedar abiertos a internet."),
    _t("ssrf-servidor-que-pide", "SSRF: el servidor hace la petición por ti", "SSRF", "web",
       "intermedio",
       "Una función que descarga una URL; apuntarla a http://169.254.169.254/ o a localhost en "
       "un laboratorio; por qué expone servicios internos; defensa: listas de destinos "
       "permitidos y bloquear rangos internos."),
    _t("linux-permisos-suid", "SUID: el permiso que eleva privilegios", "LINUX", "sistemas",
       "intermedio",
       "Qué significa la s en -rwsr-xr-x; find / -perm -4000 2>/dev/null; por qué un binario "
       "SUID mal elegido (GTFOBins) da root en una máquina de práctica; defensa: auditar SUID."),
    _t("osint-metadatos", "Lo que tus fotos dicen de ti", "OSINT", "osint", "basico",
       "Metadatos EXIF (GPS, modelo de cámara, fecha) con exiftool sobre una foto propia; "
       "qué redes los borran y cuáles no; cómo limpiarlos antes de publicar."),
    _t("mfa-tipos", "MFA: no todos los segundos factores valen igual", "MFA", "defensa", "basico",
       "SMS, app TOTP, notificación push y llave FIDO2; ataques de SIM swapping y fatiga de MFA; "
       "por qué las passkeys y FIDO2 resisten el phishing."),
    _t("path-traversal", "Path traversal: ../../ hasta el sistema", "TRAVERSAL", "web", "basico",
       "Un parámetro file=informe.pdf cambiado por ../../../../etc/passwd en un laboratorio; "
       "codificaciones típicas; defensa: no construir rutas con la entrada, usar identificadores."),
    _t("reverse-shell-explicada", "Qué es una reverse shell", "SHELLS", "sistemas", "intermedio",
       "Bind shell frente a reverse shell; nc -lvnp 4444 en la máquina atacante del laboratorio; "
       "por qué atraviesa cortafuegos de salida; cómo se detecta (conexiones salientes raras)."),
    _t("jwt-alg-none", "JWT: cuando la firma no se comprueba", "JWT", "web", "avanzado",
       "Estructura header.payload.firma; ataque alg:none y confusión de algoritmos en un "
       "laboratorio; defensa: fijar el algoritmo esperado y validar siempre la firma."),
    _t("dns-como-funciona", "DNS: la agenda de internet", "DNS", "redes", "basico",
       "Resolución de nombres con dig ejemplo.com; registros A, MX, TXT y CNAME; por qué el "
       "DNS es un objetivo (suplantación, subdominios olvidados)."),
    _t("fuerza-bruta-hydra", "Fuerza bruta contra un login", "BRUTEFORCE", "herramientas",
       "intermedio",
       "Diccionarios frente a fuerza bruta pura; hydra contra un SSH de laboratorio; qué deja "
       "en los logs; defensa: bloqueo progresivo, MFA y claves SSH en lugar de contraseñas."),
    _t("csrf-peticion-ajena", "CSRF: una petición que no enviaste tú", "CSRF", "web", "intermedio",
       "Un formulario oculto que envía POST /cambiar-email aprovechando la sesión; por qué "
       "SameSite=Lax mitiga gran parte; tokens anti-CSRF."),
    _t("phishing-cabeceras", "Lee las cabeceras de un correo", "PHISHING", "defensa", "intermedio",
       "From frente a Return-Path; resultados SPF, DKIM y DMARC en Authentication-Results; "
       "cómo detectar un dominio parecido; qué hacer con un correo sospechoso."),
    _t("google-dorks", "Google dorks: buscar como un analista", "DORKS", "osint", "basico",
       "Operadores site:, filetype:, intitle:, inurl:; ejemplos sobre tu propio dominio para "
       "encontrar documentos expuestos; límites legales y éticos."),
    _t("cifrado-simetrico-asimetrico", "Simétrico frente a asimétrico", "CIFRADO", "cripto",
       "basico",
       "AES con una clave compartida frente a RSA/ECC con par de claves; cómo HTTPS combina "
       "ambos; por qué la clave privada nunca sale del servidor."),
    _t("command-injection", "Inyección de comandos", "CMDi", "web", "intermedio",
       "Una función de ping que concatena la IP en un comando del sistema; payload ; id en un "
       "laboratorio; separadores ; | && y $( ); defensa: no invocar la shell y usar listas de "
       "argumentos."),
    _t("subdominios-olvidados", "Subdominios olvidados", "RECON", "osint", "intermedio",
       "Enumeración pasiva con certificados (crt.sh) sobre un dominio propio; por qué un "
       "subdominio antiguo apuntando a un servicio dado de baja permite un takeover; defensa."),
    _t("windows-kerberoasting", "Kerberoasting en 2 minutos", "AD", "sistemas", "avanzado",
       "Cuentas de servicio con SPN en Active Directory; cualquier usuario del dominio puede "
       "pedir su ticket TGS y crackearlo offline en un laboratorio; defensa: contraseñas largas "
       "en cuentas de servicio, gMSA y AES."),
    _t("burp-suite-proxy", "Burp Suite: intercepta tu primera petición", "BURP", "herramientas",
       "basico",
       "Proxy entre navegador y servidor; interceptar, modificar y reenviar una petición en un "
       "laboratorio; Repeater para probar cambios; por qué es la base del pentesting web."),
    _t("xxe-entidades-externas", "XXE: cuando el XML lee tus archivos", "XXE", "web", "avanzado",
       "Entidades externas <!ENTITY x SYSTEM \"file:///etc/passwd\"> en un parser vulnerable de "
       "laboratorio; defensa: desactivar DTD y entidades externas en el parser."),
    _t("firewall-reglas-basicas", "Reglas de firewall que sí protegen", "FIREWALL", "defensa",
       "basico",
       "Denegar por defecto y permitir lo necesario; ejemplo con ufw (allow 22 desde una IP de "
       "gestión, deny incoming); por qué exponer RDP o bases de datos es un error común."),
    _t("linux-sudo-mal-configurado", "sudo -l: el primer comando tras entrar", "LINUX",
       "sistemas", "basico",
       "Qué muestra sudo -l; una regla NOPASSWD sobre vim, find o less en una máquina de "
       "práctica permite abrir una shell de root; defensa: mínimos privilegios en sudoers."),
    _t("deserializacion-insegura", "Deserialización insegura", "DESERIALIZACIÓN", "web",
       "avanzado",
       "Serializar objetos y confiar en datos del cliente; por qué pickle o ObjectInputStream "
       "con datos externos ejecutan código; defensa: formatos de datos simples y firma."),
    _t("vpn-que-protege", "Qué protege una VPN y qué no", "VPN", "defensa", "basico",
       "Cifra el tramo hasta el servidor VPN y oculta tu IP al destino; no te protege de "
       "phishing, malware ni rastreo por cuenta; cuándo tiene sentido usarla."),
    _t("arp-spoofing", "ARP spoofing: el intermediario en tu red", "ARP", "redes", "intermedio",
       "Cómo ARP asocia IP y MAC sin autenticación; envenenamiento de caché en un laboratorio "
       "para hacer de intermediario; defensa: HTTPS, inspección dinámica de ARP y segmentación."),
    _t("passwords-cracking-hashcat", "Cómo se crackea una contraseña", "HASHCAT", "cripto",
       "intermedio",
       "Hashcat con diccionario (rockyou) y reglas sobre hashes de laboratorio; por qué una "
       "frase larga resiste más que P@ssw0rd!; qué hace la sal y un algoritmo lento."),
    _t("ransomware-como-entra", "Cómo entra un ransomware", "RANSOMWARE", "defensa", "basico",
       "Vías habituales: RDP expuesto, phishing con adjunto, VPN sin parche; doble extorsión; "
       "la regla de copias 3-2-1 con una copia sin conexión."),
    _t("cors-mal-configurado", "CORS mal configurado", "CORS", "web", "avanzado",
       "Access-Control-Allow-Origin reflejando cualquier origen con credenciales; una web "
       "maliciosa de laboratorio leyendo datos de la víctima; defensa: lista fija de orígenes."),
    _t("wifi-wpa2-handshake", "WPA2: por qué tu clave Wi-Fi importa", "WIFI", "redes",
       "intermedio",
       "Captura del handshake de 4 vías en tu propia red y ataque de diccionario offline; por "
       "qué una clave larga lo hace inviable; WPA3 y desactivar WPS."),
    _t("logs-linux-auth", "Lee auth.log como un analista", "LOGS", "defensa", "intermedio",
       "Dónde está /var/log/auth.log; líneas de Failed password e Invalid user; cómo contar "
       "intentos por IP con grep y awk; cuándo bloquear con fail2ban."),
    _t("ssti-plantillas", "SSTI: inyección en plantillas", "SSTI", "web", "avanzado",
       "Un motor de plantillas que evalúa la entrada; prueba {{7*7}} → 49 en un laboratorio; "
       "por qué puede acabar en ejecución de código; defensa: no renderizar entrada como "
       "plantilla y usar entornos aislados."),
    _t("privesc-cron", "Tareas cron que dan root", "LINUX", "sistemas", "avanzado",
       "Un script ejecutado por root desde /etc/crontab con permisos de escritura para todos "
       "en una máquina de práctica; cómo detectarlo (pspy, ls -l); defensa: permisos estrictos."),
    _t("pivoting-ssh-tuneles", "Túneles SSH para pivotar", "PIVOTING", "redes", "avanzado",
       "ssh -L y ssh -D para alcanzar una red interna desde una máquina comprometida del "
       "laboratorio; proxychains con nmap -sT; defensa: segmentación y vigilar túneles SSH."),
    _t("ctf-por-donde-empezar", "Cómo empezar en CTF", "CTF", "herramientas", "basico",
       "Qué es un CTF (jeopardy y máquinas); plataformas de práctica legales; metodología: "
       "reconocimiento, enumeración, explotación, escalada y apuntes; por qué es el mejor "
       "camino para empezar."),
]

assert len({t["id"] for t in TEMARIO_REELS}) == len(TEMARIO_REELS), "ids repetidos"
assert all(t["categoria"] in CATEGORIAS and t["nivel"] in NIVELES for t in TEMARIO_REELS)
