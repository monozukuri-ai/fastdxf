# Releasing fastdxf

The Release workflow tests CPython 3.12 and 3.13 wheels on Linux x86-64 and arm64, Windows x64 and arm64, and macOS arm64 and rebuilds the source distribution on Linux. It verifies the MIT metadata and license text in all 11 distributions, runs Twine checks and produces a downloadable `release-bundle` containing `dist/` and `SHA256SUMS`. Pull requests and manual runs stop at this step. [Release workflow](../.github/workflows/release.yml)

## First PyPI release

Register a pending Trusted Publisher in your PyPI account for project `fastdxf`, owner `monozukuri-ai`, repository `fastdxf`, workflow filename `release.yml` and environment `pypi`. For an existing project, use its Publishing settings. The tagged job exchanges its GitHub OIDC identity for a short-lived upload token. [PyPI setup for a new project](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) · [Existing project setup](https://docs.pypi.org/trusted-publishers/adding-a-publisher/)

## Rehearse and publish

1. Set `workspace.package.version` in `Cargo.toml` and update `Cargo.lock` with `cargo update --workspace`. Open the release PR. Each wheel job starts a fresh environment and lets pip resolve the wheel's dependencies. The suite exercises both the import alias and the script runner. Linux also uploads the generated LINE and document timings as `benchmark-reports-linux-x86_64`.
2. For real-drawing benchmarks, qualify the CPython 3.12 Linux x86-64 wheel from the candidate's CI run against real drawings A and B using the commands below. Record the commit, run URL, wheel SHA-256 and results in the release PR. After merging, an on-demand rehearsal is available with `gh workflow run release.yml --ref main`.
3. Tag the intended merged commit with `v` followed by the exact Cargo version. For 0.1.1 the Git tag is `v0.1.1` and the Python version is `0.1.1`.

```bash
git tag -a v0.1.1 <release-commit> -m "fastdxf 0.1.1"
git push origin refs/tags/v0.1.1
```

The tag run builds and tests its own distributions, uploads them to PyPI, verifies their published SHA-256 digests, then attaches the same distributions and `SHA256SUMS` to a GitHub Release. Candidates are marked as prereleases. After a partial upload, use **Re-run failed jobs** on the original run to reuse the qualified bytes. The workflow resumes missing uploads and stops on conflicting digests.

## Qualify the candidate on the real drawings

From the candidate checkout on Linux x86-64 with CPython 3.12, download the release bundle from the successful run. Verify its manifest and select the Linux wheel.

```bash
work=$(mktemp -d)
gh run download "$RUN_ID" -n release-bundle -D "$work/bundle"
(cd "$work/bundle/dist" && sha256sum -c ../SHA256SUMS)
mkdir "$work/wheel"
cp "$work"/bundle/dist/*-cp312-cp312-manylinux_2_28_x86_64.whl "$work/wheel/"
OPENBLAS_NUM_THREADS=1 python3.12 scripts/check_wheel.py "$work/wheel" \
    --benchmark /path/to/real-A.dxf /path/to/real-B.dxf --report-dir "$work/reports"
```

Both JSON reports identify the installed wheel by SHA-256. For each real drawing, the thresholds are 1.30× for editable reads and 1.10× for the complete edit/save script in both modes, and 5× for LINE extraction against the faster of the two iterdxf readers. Document checks compare saved bytes and reload the edit in official ezdxf. LINE checks compare ordered endpoint bits. [Benchmark protocol](document-benchmark.ja.md)
