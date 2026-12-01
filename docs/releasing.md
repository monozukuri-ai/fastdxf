# Releasing fastdxf

The Release workflow tests CPython 3.12 wheels on Linux x86-64, Windows x86-64 and macOS arm64 and rebuilds the source distribution on Linux. It checks the four package files with Twine and produces a downloadable `release-bundle` containing `dist/` and `SHA256SUMS`. Pull requests and manual runs stop at this step. [Release workflow](../.github/workflows/release.yml)

## First PyPI release

Register a pending Trusted Publisher in your PyPI account for project `fastdxf`, owner `monozukuri-ai`, repository `fastdxf`, workflow filename `release.yml` and environment `pypi`. For an existing project, use its Publishing settings. The tagged job exchanges its GitHub OIDC identity for a short-lived upload token. [PyPI setup for a new project](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) · [Existing project setup](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)

## Rehearse and publish

1. Set `workspace.package.version` in `Cargo.toml` and update `Cargo.lock` with `cargo update --workspace`. Merge the intended release changes.
2. To rehearse on demand, run `gh workflow run release.yml --ref main` and inspect the bundle in that run. To verify downloaded files, run `sha256sum -c ../SHA256SUMS` from its `dist/` directory.
3. Tag the intended commit with `v` followed by the exact Cargo version. For the current candidate, the Git tag is `v0.1.0-rc.1` and the Python version is `0.1.0rc1`.

```bash
git tag -a v0.1.0-rc.1 <release-commit> -m "fastdxf 0.1.0rc1"
git push origin refs/tags/v0.1.0-rc.1
```

The tag run builds and tests its own distributions, uploads them to PyPI, verifies their published SHA-256 digests, then attaches the same four files and `SHA256SUMS` to a GitHub Release. Candidates are marked as prereleases. After a partial upload, use **Re-run failed jobs** on the original run to reuse the qualified bytes. The workflow resumes missing uploads and stops on conflicting digests.
