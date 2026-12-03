# CyberPulse · Piloto educativo de inyección SQL

- ID: `sqli-001`. Revisión: `1`.
- Estado: guion contrastado con la ficha, render exportado y cinco escenas revisadas por muestreo. Pendiente de aprobación en el móvil y publicación.
- Formato: reel vertical de 1080 × 1920, objetivo de 34 s, rango de 30–40 s.
- Público: principiantes con interés en seguridad y desarrolladores que revisan consultas.
- Objetivo: entender cómo una entrada puede alterar una consulta mal construida y recordar la defensa principal.
- Escena ficticia: buscador de una tienda inventada. Mostrar tarjetas con etiquetas, sin código de ataque ni datos reales.

| ID | Afirmación autorizada para el guion | Evidencia y alcance |
|---|---|---|
| A1 | Si una aplicación incorpora entrada externa al texto SQL de forma insegura, la base de datos puede interpretar parte de esa entrada como instrucción. | [MITRE CWE-89, Description](https://cwe.mitre.org/data/definitions/89.html). La condición es la construcción insegura de la consulta. |
| A2 | Una consulta alterada puede devolver datos que la aplicación no debía mostrar. | [MITRE CWE-89, Common Consequences](https://cwe.mitre.org/data/definitions/89.html). Es una consecuencia posible, sujeta a la consulta y a los permisos de la aplicación. |
| A3 | Mantén fija la estructura de la consulta y pasa el valor de búsqueda como parámetro. | [OWASP SQL Injection Prevention, Primary Defenses](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html). El ejemplo se limita a un valor de búsqueda. |

## Traspaso al guion

| Tiempo | Escena | Evidencia |
|---|---|---|
| 0–5 s | Gancho: «¿Puede una búsqueda cambiar una consulta?» Entra un buscador ficticio. | A1 |
| 5–12 s | Una tarjeta «Dato de búsqueda» se mezcla con «Instrucción SQL». Rotular «Ejemplo ficticio». | A1 |
| 12–21 s | La consulta alterada puede devolver datos fuera del resultado previsto. Usar registros sin información personal. | A2 |
| 21–30 s | Mostrar dos carriles etiquetados: «Consulta fija» y «Valor como parámetro». | A3 |
| 30–34 s | Cierre: «Guárdalo para tu próxima revisión de código». | — |

Para pasar al montaje, el revisor debe comprobar que la consecuencia se presenta como posible, que la defensa aparece en pantalla y que el ejemplo se entiende sin instrucciones de ataque. Para entregar el piloto, comprobar el MP4 con voz y subtítulos en el móvil, duración real entre 30 y 40 s y legibilidad. La aprobación de la pieza final corresponde al responsable de CyberPulse.

El MP4 local está en `cyberpulse-bot/media/reels/sqli-001/`. La exportación verificó 34 s, 1080 × 1920, 30 fps, H.264 y decodificación completa con audio. La locución usa Charon y los subtítulos se muestran por escena.
