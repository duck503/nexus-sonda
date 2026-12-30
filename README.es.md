<p align="center"><img src="Nexus-Sonda/share/icons/nexus-sonda-icon.png" alt="Nexus Sonda" width="180" /></p>

<p align="center">🌐 <a href="README.md">English</a> · <b>Español</b> · <a href="README.pt.md">Português</a></p>

> La versión en inglés ([README.md](README.md)) es la de referencia. Si hay alguna diferencia, vale la inglesa.

# 🚀 Nexus Sonda

**Utilidad multiplataforma (GUI + CLI) para descargar, verificar, flashear, actualizar sin destruir y mantener unidades PSBBN —APA o APA+exFAT— en microSD, USB, SSD y HDD.**

| Plataforma                                             | Estado                                                                    |
|:------------------------------------------------------ |:------------------------------------------------------------------------- |
| 🐧 **Linux** (basadas en Debian y distribuciones estándar) | **Estable** — plataforma de referencia                                |
| 🪟 **Windows 11** (x86-64)                              | **Vista previa experimental** — ver [Estado y seguridad en Windows](Nexus-Sonda/docs/WINDOWS.md) |

> [!IMPORTANT]
> **Windows es una vista previa experimental.** La ruta de escritura se ha validado en hardware real (varios adaptadores USB, tres tarjetas microSD, dos HDD mecánicos y un SSD), pero **no** con toda la variedad de puentes USB/SD ni de unidades de estado sólido. Flashear **borra el dispositivo de destino**: haz copia de tus datos y prueba antes con una **tarjeta o disco de sacrificio**. Por favor, cuenta tus resultados con un [Informe de hardware](../../issues/new/choose). Ver [Estado y seguridad en Windows](Nexus-Sonda/docs/WINDOWS.md).

**Nexus Sonda** da prioridad a la portabilidad, la sencillez y la compatibilidad, y honra con el debido respeto las fuentes originales y los proyectos de la comunidad en los que se apoya. Su lema resume esa filosofía:

> *"If I have learned anything today, it is because I have stood on the shoulders of Giants."*
> — *Nexus Sonda variant on `newton/gravity` (`v0.9.8-rc3`)*

---

## 🎯 Objetivo del proyecto

Preparar tarjetas microSD, SSD y HDD internos o externos para PSBBN (validado originalmente en una PS2 Slim con una modificación IDE/ATA a microSD, y también en PS2 Fat), con protección de la unidad del sistema en varias capas, actualizaciones del sistema sin destruir datos, limpieza automática de `.Trash-*` y conversión de carátulas — y ofrecer el mismo motor como un **backend abierto y programable** para herramientas de terceros.

> ⚠️ **Flashear un disco en bruto borra la unidad seleccionada.** Sonda bloquea las unidades del sistema y verifica cada escritura, pero el destino lo eliges tú. En Windows, lee antes [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md) y ensaya con un disco virtual.

---

## ✨ Características principales

- **Flasheo universal de PSBBN (con Iris):**
  - **PSBBN Nexus** — descarga las últimas ediciones oficiales desde GitHub, verifica SHA-256, flashea, expande la partición de datos `exFAT` (clúster de `32K`, etiqueta `nexus`) al 100 % de la capacidad, crea las carpetas de OPL/PS1 (`DVD`, `CD`, `POPS`, `VCD`, `ART/PSBBN`, `ART/SCROLL`, `VMC`) y finaliza la cabecera APA.
  - **PSBBN Definitive** — clona/actualiza y lanza el instalador oficial de CosmicScale en un directorio aislado (Linux).
  - **Imagen local (guiada por Iris)** — procesa `.img`, `.img.xz`, `.zip`, `.7z`, `.tar.gz` con extracción acotada, detección automática de la estructura (`Hybrid APA+exFAT`, `Pure APA Native`) e inspección de solo lectura de la partición 3.
- **Actualizaciones del sistema sin destruir** (`--update-sys`) — reescribe solo la región de sistema de PSBBN en las unidades híbridas; tus juegos `exFAT`, carátulas y tarjetas de memoria virtuales no se tocan.
- **Diagnóstico y recuperación con Iris** (`--detect`, `--inspect`, `--fix-checksum`) — inspección MBR/APA/exFAT de solo lectura, exportación JSON y reparación de la cabecera APA con copia automática del sector 0.
- **Seguridad de la unidad en varias capas y E/S acotada:** bloqueo de la unidad del sistema, comprobaciones de bus y de bloqueo de volumen, vigilancia de desconexión en caliente, escrituras acotadas de `8 MiB` (transferencias de `64 KiB` y vaciado periódico en Windows), reintentos solo ante errores transitorios, sector 0 escrito el último, y verificación SHA-256 posterior `fast` o bit a bit `strict`.
- **Recursos extra y mantenimiento:** **Trash Cleaner** (arreglo de *Games Unavailable*), volumen **PSXCore** y tarjetas de memoria.
- **Interfaz multilingüe y temas:** English, Español, Português · Oscuro/Claro · escala de interfaz ajustable (con soporte de DPI en Windows) · comprobación de actualizaciones opcional verificada con SHA-256.

---

## 🛠️ Inicio rápido

Descarga una compilación desde **[Releases](../../releases)**. Ejecútala como usuario normal: Sonda pide la elevación de privilegios por sí misma cuando una escritura la necesita. Solo son oficiales los archivos adjuntos a una Release y listados en `SHA256SUMS.txt`: verifícalos como se describe en [SECURITY.md](SECURITY.md).

### Linux

1. **AppImage System** (`Nexus-Sonda-vX.Y.Z-System-x86_64.AppImage`) — ligera, usa el Python 3 + Tkinter de tu sistema.
2. **AppImage Portable** (`Nexus-Sonda-vX.Y.Z-Portable-x86_64.AppImage`) — incluye su propio Python.

```bash
chmod +x Nexus-Sonda-v*-x86_64.AppImage        # los navegadores quitan el bit de ejecución
./Nexus-Sonda-v*-x86_64.AppImage
./Nexus-Sonda-v*-x86_64.AppImage --install-desktop   # entrada de menú e icono (opcional)
```

> **Ubuntu 24.04+ / Debian 13+:** si falta `libfuse.so.2`, ejecuta `sudo apt install libfuse2t64` (`libfuse2` en versiones anteriores) o usa `--appimage-extract-and-run`.

### Windows 11 (vista previa experimental)

Las compilaciones de Windows son una **vista previa**: vienen dentro de la release, pero aún no se consideran estables.

1. Descarga `Nexus-Sonda-vX.Y.Z-windows-x86_64.zip` y compáralo con `SHA256SUMS.txt`.
2. Extrae y ejecuta `nexus-sonda.exe` (la elevación UAC se pide automáticamente). `nexus-sonda-cli.exe` es el mismo programa en versión de consola, para terminales y scripts.
3. **Antes de tocar una tarjeta real**, ensaya con un disco virtual (VHD) creado con `diskpart` — ver [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md).

### Línea de comandos

```bash
./bin/nexus-sonda --list-disks --json                                   # ¿dónde puedo escribir?
./bin/nexus-sonda --detect sample.img.xz                                # ¿qué es esta imagen?
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify fast --dry-run --json
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify strict --confirm
```

```powershell
PS> .\nexus-sonda-cli.exe --flash-clean --img .\sample.img --dev \\.\PhysicalDrive3 --dry-run --json
```

Referencia completa: **[docs/CLI.md](Nexus-Sonda/docs/CLI.md)** · Integradores: **[docs/DEVELOPERS.md](Nexus-Sonda/docs/DEVELOPERS.md)**.

### Dependencias

|             | Necesarias                                                                                                              | Opcionales           |
|:----------- |:----------------------------------------------------------------------------------------------------------------------- |:-------------------- |
| **Linux**   | `python3`, `python3-tk`, `git`, `fdisk`/`sfdisk`, `exfatprogs` (`mkfs.exfat`), `parted`, `util-linux` (`lsblk`), `curl` | `p7zip-full` (`.7z`) |
| **Windows** | ninguna (`.exe` autocontenido)                                                                                          | —                    |

---

## 📦 ¿Qué hay dentro?

```text
bin/        nexus-sonda, nexus-sonda.py, nexus-sonda.cmd      puntos de entrada CLI
gui/        Aplicación Tkinter                                launcher.py, app.py, tab_*.py
lib/        goldendisk.py  iris.py  dtr.py  fetch_release.py  motores de flasheo/inspección/verificación/descarga
lib/ssr/    rawdev, mbr, exfat, disks, platform_{posix,win}   biblioteca MIT de E/S en bruto y seguridad
share/      lang/{en,es,pt}.lang  profiles/  icons/           idiomas y perfiles de distribución
docs/       CLI.md  DEVELOPERS.md  WINDOWS.md                 documentación
tests/      suite pytest, simulación Win32                    pruebas sin hardware
devkit/     rex.py                                            herramienta de integradores: recortar una imagen APA+exFAT (Linux)
testkit/    windows/ kit guiado de pruebas de hardware        para probadores de Windows (ver docs/TESTING.md)
```

---

## 🔌 Backend abierto

Más allá de la GUI, Nexus Sonda es un **backend abierto, seguro y reutilizable** para flashear y mantener unidades PSBBN/APA. Ofrece un **Contrato v2** estable (`"schema_version": 2`): JSON determinista en `stdout`, progreso por líneas en `stderr`, códigos de salida fijos (`0, 2, 3, 4, 5, 6`) y fases obligatorias `--dry-run`/`--confirm`. Ver la [Guía para desarrolladores e integradores](Nexus-Sonda/docs/DEVELOPERS.md).

---

## 📜 Hitos de las versiones

- **v0.6.0 — *"LOI Protocol"* (en desarrollo):** Windows hacia estable. Las compilaciones internas alpha y beta no se publican; la primera versión pública de esta línea será `0.6.0-rc.1`. Camino: `alpha` → `beta` (matriz de VHD + prueba con dispositivo de sacrificio idéntica a Linux) → `rc` (≥ 3 modelos de puente USB/SD con resultado OK) → estable. Criterios en [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md#5-promotion-criteria-experimental--beta--stable).

- **v0.5.0 — *"Iris Tribute"*:** Linux estable. Inspector **Iris** unificado, motor de E/S acotada en una sola pasada (`dtr.py`), flujo guiado de imagen local, petición de sudo integrada, diagnóstico de Iris con copia del sector 0, `--update-sys` sin destruir datos.

  **Vista previa de Windows:** E/S Win32 en bruto reforzada (transferencias de 64 KiB, vaciado periódico, reintentos seguros, sector 0 al final), GUI con soporte de DPI, procedimiento de ensayo con VHD y kit guiado de pruebas para probadores. Camino de promoción en [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md#5-promotion-criteria-experimental--beta--stable).

- **v0.4.0 — *"Hello Moon"*:** GUI modular con barra lateral, PSBBN Nexus e imágenes propias, `--update-nexus`, sincronización de carátulas, modo Portable, ExtraLab.

- **v0.3.x-alpha — *"Nexus Inspiration"*:** primer lanzador gráfico, integración con Orbit PS2 Manager (AppImage y Wine), soporte PS1 (`PSXCore`), limpieza automática de `.Trash-*`.

- **v0.2.0-alpha — *"Thx CosmicScale"*:** descarga dinámica de releases de GitHub, protección contra escritura en la unidad del sistema, actualizaciones sin destruir datos gracias a la estructura APA-Jail de **Berion** y al trabajo de **Pink1/Bucanero** sobre el checksum de la cabecera APA.

- **v0.1.0-alpha — *"Hello World!"*:** prototipo inicial en Bash (imagen base con `dd` + `exfat-metadata.bin` estático).

- **v0.0.1-prealpha — *"Emperor Zurg's Broken Window"*:** versión génesis (`sysreq: tea >= 1 | windows_logic == NULL | debian_sanity == true` 🤨).

Detalle de cada versión: [CHANGELOG.md](Nexus-Sonda/CHANGELOG.md).

---

## 🙏 Créditos y agradecimientos al ecosistema

**Nexus Sonda** se apoya en el trabajo de la comunidad de homebrew y preservación de PlayStation 2.

### Agradecimientos especiales

- **[dnunezx](https://github.com/dnunezx)** — Creador de **[PSBBN Nexus](https://github.com/Project-KOVA/psbbn-Nexus)** y **[Orbit LUNA Edition](https://github.com/dnunezx/OrbitPS2-Manager-LUNA-edition)**, por la arquitectura del sistema Nexus y por acoger con amabilidad esta herramienta independiente.
- **[ViZoR RetroGames](https://www.youtube.com/@ViZoRRetrogames)** — Su cobertura de la escena PS2 y sus reportajes dieron la inspiración inicial de esta herramienta y fueron el punto de partida para hacerla multiplataforma (cross-platform).

### Ecosistema y bases fundamentales

- **[CosmicScale](https://github.com/CosmicScale)** — Creador de **[PSBBN Definitive Project](https://github.com/CosmicScale/PSBBN-Definitive-Project)** y de la Art Database.
- **[ReNavi](https://github.com/ReNavi-ps2/renavi)** — Distribución emergente de PS2 broadband/navegación que inspira el futuro soporte multiperfil.
- **Berion** — Desarrolló **[APA-Jail](https://github.com/ps2homebrew/Open-PS2-Loader/issues/519)**, la estructura híbrida que mantiene las particiones de sistema APA nativas y un volumen `exFAT` legible desde un PC en una sola unidad.
- **Pink1 y [Bucanero](https://github.com/bucanero)** — Autores del **[APA Partition Header Checksumer](https://github.com/pink1stools/APA-Partition-Header-Checksumer)** (y su versión para Linux).
- **[Luden02](https://github.com/Luden02)** — Creador de **[OrbitPS2 Manager](https://github.com/Luden02/OrbitPS2-Manager)** (AppImage nativa para Linux).
- **[El_Isra](https://github.com/israpps)** — Desarrollador de **[PS2BBL](https://github.com/israpps/playstation2-basic-bootloader)** y de herramientas esenciales de homebrew para PS2.
- **[hdl_dump](https://github.com/ps2homebrew/hdl-dump)** — de **Bobi B.** y colaboradores. Se consultó como referencia sobre cómo se validan las tablas APA de PS2; no se incluye nada de ella.
- **Equipo FMCB / FHDB** — Creadores y mantenedores de **FreeMcBoot** y **FreeHDBoot**.
- **[uyjulian](https://github.com/uyjulian), [amnemonic](https://github.com/amnemonic), [pcm720](https://github.com/pcm720) y [DanielFergisz](https://github.com/danielFergisz)** — Ingeniería inversa, herramientas de flasheo SPI (`fc1307-tools`) y firmware personalizado que habilita **LBA48** (> 128 GiB) y el soporte de HDD SCE en los adaptadores IDE a microSD **FC1307/FC1307A**.
- **Ecosistema PS2 original** — **[pcm720](https://github.com/pcm720)** (`OSDMenu`), **Matteo Turri** (`open-bn`), **vitas155**, Ifcaro / jimmikaelkael / Polo (**[Open PS2 Loader](https://github.com/ps2homebrew/open-ps2-loader)**), **[Maximus32](https://github.com/ps2max32)** (**[Neutrino](https://github.com/ps2max32/neutrino)**), **OPL Manager** y la comunidad **[PS2DEV](https://github.com/ps2dev)**.

---

## 💬 Comentarios, errores y sugerencias

Los informes de errores, las **notas de compatibilidad de hardware** (adaptadores SD/microSD/USB-SATA — por favor, usa la plantilla de issue *Hardware report*) y las sugerencias son muy bienvenidos en **[GitHub Issues](../../issues)**.

Nexus Sonda es un proyecto comunitario de aficionados, mantenido en ratos libres — gracias por tu paciencia. 🍵

---

## ⚖️ Licencia y aviso legal

- **Nexus Sonda** (este programa): Copyright (C) 2026 duck503 and Nexus Sonda contributors.
  Licenciado bajo la **MIT License** (ver `LICENSE`).
- **PSXCore** (archivos incluidos que se usan para crear las tarjetas de memoria virtuales de PS1 y el volumen PSXCore):
  Copyright (C) 2026 **Danny Nunez (`dnunezx`)**. Licenciado bajo la **Academic Free License v3.0**
  (ver `share/licenses/PSXCore-LICENSE.txt` y `share/licenses/AFL-3.0.txt`).
  Nexus Sonda trabaja con el proyecto **PSBBN Nexus** del mismo autor; no forma parte de ese proyecto.
- **Material de referencia consultado, no distribuido:** las fuentes que leímos para entender los formatos (APA-Jail, exFAT, hdl_dump y otras) están listadas en `share/licenses/THIRD_PARTY_NOTICES.md`. No se incluye nada de ellas.
- **Otros componentes de terceros** (Python, Tcl/Tk, certifi y otros) mantienen sus propias licencias.
  Ver `share/licenses/THIRD_PARTY_NOTICES.md`.
- **Marcas y archivos propietarios:** *PlayStation*, *PlayStation 2* y *PlayStation Broadband Navigator*
  son marcas de Sony Interactive Entertainment Inc. Este es un proyecto comunitario independiente, sin
  relación con Sony ni con la NASA ni respaldo de ellas. Icono inspirado en las misiones Pioneer y Voyager de la NASA.
  Nexus Sonda no aloja ni distribuye archivos propietarios de Sony/PlayStation.
- **Advertencia:** flashear un disco en bruto borra todos los datos de la unidad de destino. Úsalo bajo tu propia responsabilidad.
