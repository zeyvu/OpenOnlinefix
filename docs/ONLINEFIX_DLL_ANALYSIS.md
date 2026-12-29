# Informe: las DLL de D:\ooo

Fecha: 2026-12-12. Análisis estático con IDA Pro 9.3 y Ghidra 12.2. No se ejecutó ninguna de las DLL analizadas.

## 1. Veredicto

| DLL | Autor | Firma | ¿Legítima? | Función |
|---|---|---|---|---|
| `steam_api64.dll` | Valve | **Válida** (Valve Corp.) | **Sí**, original y sin modificar | Conecta el juego con Steam |
| `winmm.dll` | Online-Fix.Me | No | **No.** Usa el nombre de una DLL de Windows | Carga las otras dos |
| `SteamOverlay64.dll` | Online-Fix.Me | No | **No es de Valve**, aunque el nombre lo sugiera | Carga el overlay oficial de Steam |
| `OnlineFix64.dll` | Online-Fix.Me | No | **No.** Se hace pasar por el cliente de Steam ante el juego | Emula parte de Steam |

"No legítima" significa aquí que no es del fabricante que aparenta ni está autorizada por Valve. **No equivale a virus:** en el código legible no encontré comportamiento de malware (sección 7).

La `winmm.dll` auténtica está en `C:\Windows\System32`, firmada por Microsoft, y no está modificada. Ocupa 236.760 bytes; la de esta carpeta, 502.272.

### Huellas SHA-256

| DLL | SHA-256 |
|---|---|
| `steam_api64.dll` | `670d654aa3255c5061cf0236a1cdbb2f5076cbd5ae44f613b6f4921558e83e2d` |
| `winmm.dll` | `063a8d5e57cd760a8eafb3573146cc97e18180412a5a0efc23614e23dc1a2568` |
| `SteamOverlay64.dll` | `f784b4b85b627c7ea541bd2a90c9fc6e9736a0731707c31265aa86fe684dc2df` |
| `OnlineFix64.dll` | `9de5b13972a09cfc5b058a2f0dba37a3627b31169632603ca819d1f1c5f56036` |

## 2. Cómo trabajan juntas

```
1. El juego arranca y pide "winmm.dll" (audio y temporizadores de Windows)
2. Windows busca primero en la carpeta del juego y carga la de Online-Fix
3. Esa winmm.dll:
     a) carga la winmm.dll real y le reenvía todas las llamadas
     b) lee dlllist.txt y carga SteamOverlay64.dll y OnlineFix64.dll
4. SteamOverlay64.dll carga el overlay oficial de Steam
5. OnlineFix64.dll queda a la espera de que el juego busque a Steam
6. steam_api64.dll (la original) pregunta al registro dónde está Steam
7. OnlineFix64.dll altera la respuesta y recibe ella las llamadas
8. Responde unas por su cuenta y pasa el resto al Steam real
```

El punto clave es que `steam_api64.dll` **no se modifica**: su firma sigue siendo válida. Se la engaña desde fuera.

## 3. winmm.dll: el cargador

Versión 1.0.1.2, "DllLoader", compilada el 2026-05-11. Sin empaquetar. 1976 funciones decompiladas, en su mayoría de la biblioteca de C++.

- **Disfraz.** Exporta las 192 funciones de la original y las reenvía, así el juego suena y funciona normal. Añade una función vacía, `OnlineFix`, como marca.
- **Arranque** (`0x1800042F0`). Carga la DLL real, se salta los procesos auxiliares (como `UnityCrashHandler`) y lee `dlllist.txt`.
- **Tratamiento de cada línea de la lista:**

| La línea contiene | Qué hace |
|---|---|
| `mono` | Carga el motor Mono de Unity y engancha su inicialización |
| `.net` | La reserva para cargarla como código .NET cuando arranque Mono |
| Otra cosa | La carga directamente. **Es tu caso** |

- **Errores.** Si algo falla, muestra un mensaje y cierra el juego.
- **Alcance.** No usa red ni registro, y no lanza programas.

## 4. SteamOverlay64.dll: el overlay

Versión 1.0.0.1, compilada el 2023-09-04. Sin empaquetar. 472 funciones decompiladas; toda la lógica propia está en `DllMain` (`0x180001340`).

1. Lee en el registro la ruta del Steam abierto.
2. Cambia el nombre de archivo por `GameOverlayRenderer64.dll`.
3. Carga esa DLL oficial, que muestra el overlay (Mayús+Tab).

Es la más simple: no escribe en el registro, no usa red ni modifica otros archivos.

## 5. steam_api64.dll: la original de Valve

Versión 09.31.86.04, compilada el 2024-11-05. 1087 funciones decompiladas y 1089 exportadas. Es la biblioteca que Valve entrega a los desarrolladores.

- `SteamAPI_IsSteamRunning`: lee en el registro el identificador del proceso de Steam y comprueba que siga vivo.
- `SteamAPI_Init`: localiza el cliente de Steam, lo carga y abre la sesión.
- `SteamAPI_RestartAppIfNecessary`: si el juego no se abrió desde Steam, lo relanza desde allí. No lo hace si existe la variable `SteamAppId`, que es una de las que fija `OnlineFix64.dll`.
- `SteamInternal_CreateInterface`: entrega al juego las interfaces (amigos, logros, red...).

Confía en la ruta que le da el registro. Por eso basta con alterar esa respuesta.

## 6. OnlineFix64.dll: funcionamiento interno

Versión 1.3.4.4, compilada el 2026-11-04. Protegida y con algunas funciones virtualizadas que no se pudieron leer.

### Arranque
1. Lee `OnlineFix.ini` y prepara la carpeta de datos.
2. Descarga de la API oficial de Steam la lista de logros, en segundo plano.
3. Engancha en memoria `RegQueryValueExA/W`, la función de Windows que lee el registro.

### Cuando el juego conecta
4. Comprueba que Steam esté abierto y carga el cliente real.
5. Devuelve su propia ruta en lugar de la de Steam.
6. Envuelve cada interfaz: guarda la real y entrega al juego una propia con la misma forma. Incluye 117 variantes para cubrir juegos de distintas épocas.

### Doble identidad
Steam ve la app 480 (Spacewar, la de pruebas de Valve). El juego ve la suya, 4218620.

### Reparto de las llamadas

| Responde ella | Pasa a Steam |
|---|---|
| Propiedad del juego y DLC | Amigos e invitaciones |
| Logros y estadísticas (locales) | Sesión e identidad del usuario |
| Inventario y Workshop (locales) | Red y partidas |
| Guardado en la nube (en disco) | Resto de consultas |

Para las respuestas asíncronas usa una cola propia: cuando el juego pide novedades a Steam, entrega primero las suyas y después las reales.

Opciones del `.ini`, rutas y conexiones en detalle: `REPORTE_ONLINEFIX64.md`.

## 7. Riesgos

| DLL | Riesgo |
|---|---|
| `steam_api64.dll` | Ninguno destacable |
| `SteamOverlay64.dll` | Bajo. Sin firma, pero legible por completo y coherente |
| `winmm.dll` | **Medio.** Carga cualquier DLL que figure en `dlllist.txt`: quien edite ese archivo ejecuta código en el juego |
| `OnlineFix64.dll` | **Medio-alto.** Partes ilegibles, HTTPS sin verificar certificados y librerías de 2018-2019. Con `EmulateTicket=true`, además, descarga datos de un servidor de online-fix |

- **No encontré** en el código legible: robo de datos, persistencia, escritura en el registro, inyección en otros procesos ni descarga de programas.
- **No es una garantía**, por las partes virtualizadas de `OnlineFix64.dll`.
- Malwarebytes detecta `OnlineFix64.dll` como `RiskWare.GameHack`: herramienta de manipulación de juegos, no troyano.
- Usarlas contraviene las condiciones de Steam y puede acarrear sanciones a la cuenta.

## 8. Código decompilado

| DLL | Archivo en `decompiled\` |
|---|---|
| `winmm.dll` | `winmm\winmm_ida_decompiled.c` |
| `SteamOverlay64.dll` | `steamoverlay\SteamOverlay64_ida_decompiled.c` |
| `steam_api64.dll` | `steam_api64\steam_api64_ida_decompiled.c` |
| `OnlineFix64.dll` | **No se incluye.** Solo se documenta su comportamiento |

En `onlinefix\`, `OnlineFix64_decompiled.c` y `OnlineFix64_full_disassembly.asm` (248 MB) son la salida antigua del protector, sin valor.
