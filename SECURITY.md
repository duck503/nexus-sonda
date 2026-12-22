# Security Policy / Política de seguridad

## Official builds / Binarios oficiales

Only files attached to a GitHub **Release** of this repository, listed in the release's `SHA256SUMS.txt`, are official Nexus Sonda builds.
Anything else (re-uploads, forks, "cracked" or "portable" repacks, files from other sites) is **not** published or endorsed by the project.

Solo son oficiales los ficheros adjuntos a una **Release** de este repositorio y listados en su `SHA256SUMS.txt`. Cualquier otro origen no está respaldado por el proyecto.

Verify before running / Verifica antes de ejecutar:

- Linux: `sha256sum -c SHA256SUMS.txt --ignore-missing`
- Windows (PowerShell): `Get-FileHash .\nexus-sonda.exe, .\nexus-sonda-cli.exe -Algorithm SHA256` and compare with `SHA256SUMS.txt`.

## What the tool does and does not do / Alcance

Nexus Sonda writes disk images to removable media, so it needs raw-disk access (root on Linux, Administrator on Windows). By design it:

- refuses the system/boot drive and only offers allow-listed removable buses;
- requires explicit confirmation before any destructive write;
- contacts only GitHub (release checks, self-update with SHA-256 verification, image fetching);
- contains no telemetry, persistence, obfuscated code, or `eval`/`exec` of downloaded content.

If you find any behaviour that contradicts the list above, please report it.

## Reporting a vulnerability / Cómo informar

Please **do not open a public issue** for vulnerabilities. Use GitHub's private "Report a vulnerability" (Security tab → Advisories) on this repository. Include version, OS, steps and impact. We aim to acknowledge within 7 days.

No incluyas datos personales ni imágenes con contenido con copyright en el informe.

## Supported versions / Versiones con soporte

The latest release of each published line receives security fixes. Windows builds are pre-release until stated otherwise in `docs/WINDOWS.md`.

## Building from source / Compilar desde fuente

Build steps are public (`packaging/`). A binary you compile yourself will not match official hashes and is your own responsibility; the project cannot vouch for third-party builds.
