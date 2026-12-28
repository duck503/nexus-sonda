# Releasing Nexus Sonda

Official release binaries (the Windows executables and the two Linux AppImages) come from the
[`build` workflow](../.github/workflows/build.yml), not from a maintainer's computer. Local builds
(`packaging/windows/build.bat`, `build-from-linux.sh`, `packaging/linux/build-appimage.sh`, or the
maintainer's own packaging script) are for development only and must not be uploaded as release assets.

## One-time repository settings (GitHub)

- Turn on two-factor authentication for every account with write access.
- Protect the tag pattern `v*` (Settings -> Rules -> Rulesets) so tags cannot be moved or deleted.
- Protect `main`: pull requests required, the `tests` checks must pass.
- Actions permissions: "Read repository contents" by default. The workflow asks for more per job.

## Cutting a release

1. Update `VERSION` (for example `0.5.0-rc3 | Iris Tribute`) and `CHANGELOG.md`; merge to `main`.
2. Wait for the `tests` jobs on `main` to pass (Linux and Windows).
3. Tag the commit and push the tag: `git tag v0.5.0-rc3 && git push origin v0.5.0-rc3`.
   The workflow refuses to build if the tag does not match `VERSION`.
4. The workflow builds the executables and creates a **draft** release with `SHA256SUMS.txt` and a
   provenance attestation.
5. **Re-test the CI-built binaries.** A new build is a new binary: download the draft's `.exe`, check
   `nexus-sonda-cli.exe --version`, and repeat the affected tests from `testkit/` on sacrificable media
   (always check the disk number with `Get-Disk` before confirming).
6. Edit the release notes and publish. Tick *pre-release* only for a release candidate (`-rc.N`, `-beta.N`, `-alpha.N`);
   a stable release (`v0.5.0`) is published as **Latest**, because the self-update only offers a stable version
   to users of a stable version.

## Withdrawing a bad release

If a published release turns out to be bad (data loss, wrong disk, an image that does not boot):

1. Edit the release and tick *pre-release* (or turn it back into a draft). Users of a stable version stop being offered it.
2. Say so at the top of the release notes, with what is affected and what to do.
3. Fix it in a new patch version (`v0.5.1`), never by moving or re-using the tag. Tags are protected for that reason.

## Verifying a download

```
sha256sum -c SHA256SUMS.txt --ignore-missing
gh attestation verify Nexus-Sonda-v0.5.0-rc3-windows-x86_64.zip --repo duck503/nexus-sonda
```

## The AppImages

`packaging/linux/build-appimage.sh system|portable` builds them. It produces the same AppDir, `.desktop` file
and `AppRun` as the maintainer's earlier interactive script, but every downloaded tool is pinned and
checked against a SHA-256 (appimagetool 1.9.1, type2-runtime 20251108, micromamba 2.10.0-1). The
Portable Python comes from `packaging/linux/portable-python.lock`, an explicit conda lock that reproduces
the packages of the published v0.5.0-rc2 Portable AppImage, except that Tk is now the real Xft build (rc2 shipped the `noxft` one by mistake) and three runtime libraries are newer.

AppImages are not Windows binaries, so SignPath does not sign them. They are published with
`SHA256SUMS.txt` and a build-provenance attestation.

To refresh the lock: create the environment (`micromamba create -p env -c conda-forge python=3.12
"tk=*=xft_*"` or whatever is wanted), run `micromamba env export -p ./env --explicit --md5 > packaging/linux/portable-python.lock`,
review the diff and re-test the Portable AppImage on real hardware.

## Updating pinned dependencies

`packaging/windows/requirements-build.txt` and `packaging/requirements-test.txt` pin exact versions with
SHA-256 hashes. To update, download the new wheels for the target
(`pip download --platform win_amd64 --python-version 3.12 --implementation cp --abi cp312
--only-binary=:all: <packages>`), regenerate the hashes, review the diff, and re-run the full tests. The
GitHub Actions are pinned by commit SHA (the version is in the comment next to each one).

## Adding SignPath code signing (after approval)

Do this only once SignPath Foundation has accepted the project.

1. On SignPath: create the organisation and project, add GitHub as a trusted build system, link it to the
   project, and write the artifact configuration for the zip uploaded as `windows-unsigned` (two files,
   `nexus-sonda.exe` and `nexus-sonda-cli.exe`, Authenticode). Create a *test-signing* policy first and a
   *release-signing* policy that requires manual approval.
2. On GitHub: install the SignPath GitHub App for this repository and store the CI token as the repository
   secret `SIGNPATH_API_TOKEN`. Put the organisation id and project slug in the workflow, not in secrets.
3. In `build.yml`, add a `sign-windows` job after `build-windows`. Use SignPath's
   `signpath/github-action-submit-signing-request`, pinned by commit SHA, with the artifact id of the
   `windows-unsigned` upload, and upload the result as `windows-signed`. Check the action's current
   documentation for the exact inputs: <https://docs.signpath.io/trusted-build-systems/github>.
   SignPath requires every job before the signing request to run on GitHub-hosted runners.
4. Make `package-windows` depend on `sign-windows` and download `windows-signed` instead of
   `windows-unsigned`.
5. Run it first with the test-signing policy on a throw-away tag, check the signature
   (`Get-AuthenticodeSignature`), run the `.exe` once, and only then switch to release signing.
6. Add the attribution line to `docs/CODE_SIGNING_POLICY.md` and to the download page.
