<!-- DRAFT for the maintainer. Items marked [CONFIRM] are facts only the maintainer can vouch for; check
     them and remove the marker before publishing. Do NOT add the attribution line until SignPath
     Foundation has approved the project. -->

# Code signing policy

**Status: not signed yet.** The project is preparing an application to the
[SignPath Foundation](https://signpath.org/) open-source programme. Until it is approved, no Nexus Sonda
binary is signed, and Windows may show an "unknown publisher" warning. The only official builds are the
files attached to a [GitHub Release](https://github.com/duck503/nexus-sonda/releases) of this repository and
listed in that release's `SHA256SUMS.txt` (see [SECURITY.md](../SECURITY.md)).

> Attribution (to be enabled only after approval):
> *Free code signing provided by [SignPath.io](https://signpath.io/), certificate by
> [SignPath Foundation](https://signpath.org/).*

## What would be signed

- `nexus-sonda.exe` (graphical) and `nexus-sonda-cli.exe` (console), built from this repository.
- Not covered: the Linux AppImages (they are not Windows binaries; they are built by the same workflow and
  published with checksums and build-provenance attestations instead) and the third-party components bundled inside the executables,
  which are listed with their licences in `share/licenses/`.

## How the binaries are built

Release binaries are built by the [`build` workflow](../.github/workflows/build.yml) on GitHub-hosted
runners, from a tag of this public repository:

- Python and every build dependency are pinned, with hashes, in `packaging/windows/requirements-build.txt`.
- The `.exe` metadata (product name and version) is generated from the `VERSION` file, and the workflow
  refuses to build if the tag and `VERSION` disagree.
- The workflow creates a **draft** release. A maintainer reviews it and publishes it by hand.
- Each release carries `SHA256SUMS.txt` and a GitHub build-provenance attestation. To verify a download:
  `sha256sum -c SHA256SUMS.txt --ignore-missing`, and `gh attestation verify <file> --repo duck503/nexus-sonda`.

## Team and roles

Nexus Sonda is a single-maintainer project.

| Role | Who | Responsibility |
|:--|:--|:--|
| Author (trusted committer) | [duck503](https://github.com/duck503) | Writes and commits the code. |
| Reviewer | [duck503](https://github.com/duck503) | Reviews every change that comes from anyone else before it is merged. |
| Approver | [duck503](https://github.com/duck503) | Approves each signing request by hand, after checking the draft release. |

All team members use multi-factor authentication on GitHub and on SignPath. [CONFIRM]

## Privacy policy

Nexus Sonda collects no personal data and has no telemetry, analytics or accounts.

- **Update check (optional, off by default).** Only if the user turns on *Check for updates on startup*, or
  asks for an update, the program contacts `github.com` to read the latest release information and, when
  the user asks, to download the release file. The download is verified against the SHA-256 published in
  the same release. Like any HTTPS request, this reveals the user's IP address to GitHub. Nothing else is
  sent. [CONFIRM: the default stays off]
- **Diagnostic report (`--diag`).** It is written to a local file only. Nothing is uploaded; the user decides
  whether to share it. Serial numbers are not included and user names in paths are hidden.
- **Linux only:** `--launch-definitive` downloads and runs a script from a third-party repository, and only
  when the user asks for it. It does not exist in the Windows executables. [CONFIRM]

## Changes to the system

- Nexus Sonda is a portable program: it has no installer, no service, no start-up entry, and does not
  modify the Windows registry. Its settings live in `%APPDATA%\nexus-sonda`; removing the program and that
  folder removes everything. [CONFIRM: no registry use outside the settings folder]
- Its purpose is to write a disk image **to a disk the user selects**. It asks for administrator rights
  (UAC), refuses system disks, shows what it is about to overwrite and asks for an explicit confirmation
  before writing. [CONFIRM]

## Reporting a problem

If you think a signed Nexus Sonda binary is misbehaving or was signed by mistake, open an issue on the
repository or follow [SECURITY.md](../SECURITY.md). The maintainer will cooperate with any investigation.
