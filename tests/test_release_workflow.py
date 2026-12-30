"""Run release selection and Pages preflight scripts with offline GitHub fixtures."""

import os
from pathlib import Path
import subprocess

import pytest
import yaml


WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def _steps(file, job):
    workflow = yaml.safe_load((WORKFLOWS / file).read_text(encoding="utf-8"))
    return workflow["jobs"][job]["steps"]


def _bash(script, path, **env):
    # Git Bash understands the Bash arrays and Linux utilities used by Actions.
    bash = "bash"
    if os.name == "nt":
        bash = str(Path(os.environ["ProgramFiles"]) / "Git" / "bin" / "bash.exe")
    return subprocess.run(
        [bash, "--noprofile", "--norc", "-s"],
        input=script.encode(),
        capture_output=True,
        cwd=path,
        env={**os.environ, **env},
        timeout=30,
    )


@pytest.mark.parametrize("requested", ["1.0.9-r3", "v1.0.9-r3", ""])
def test_release_revision_selects_matching_binary(tmp_path, requested):
    steps = _steps("upstream-sync.yml", "sync")
    run = {step["id"]: step["run"] for step in steps if "id" in step}
    script = r"""
    export GITHUB_OUTPUT=outputs
    gh() {
        case "$1" in
            api) echo v1.1.0 ;;
            release) return 1 ;;
            *) exit 1 ;;
        esac
    }
    """ + run["upstream"] + '\nUPSTREAM_TAG="$(cut -d= -f2 outputs)"\n' + run["release_check"]
    result = _bash(script, tmp_path, INPUT_PKG_VERSION=requested, INPUT_FORCE="false")
    assert result.returncode == 0, result.stderr
    outputs = dict(row.split("=", 1) for row in (tmp_path / "outputs").read_text().splitlines())
    assert outputs["upstream_tag"] == ("v1.0.9" if requested else "v1.1.0")
    assert outputs["release_tag"] == ("v1.0.9-r3" if requested else "v1.1.0-r1")


@pytest.mark.parametrize("fault", ["", "missing-signature", "missing-checksum", "mixed-presets"])
def test_pages_never_deploys_partial_feeds(tmp_path, fault):
    steps = _steps("docs.yml", "build")
    check = next(s["run"] for s in steps if "pages-feeds.tar.gz" in s.get("run", ""))
    # A missing file must abort deployment even when the remaining files and
    # archive are individually valid and match their checksums.
    setup = r"""
    set -euo pipefail
    export RUNNER_TEMP=.
    mkdir site release feed presets
    (
        cd feed
        for arch in mipsel_24kc mips_24kc aarch64_cortex-a53 aarch64_cortex-a72 \
                aarch64_cortex-a76 aarch64_generic arm_cortex-a7 arm_cortex-a9 \
                arm_cortex-a15_neon-vfpv4 x86_64 riscv64_generic noarch; do
            ipk="${arch/noarch/all}"
            mkdir -p "apk/$arch" "ipk/$ipk"
            for f in "apk/$arch"/{test.apk,packages.adb} "ipk/$ipk"/{test.ipk,Packages.gz,Packages.sig}; do
                echo file > "$f"
            done
        done
        echo key >apk/zapret2-wrt.rsa.pub
        echo key >ipk/zapret2-wrt.pub
        echo html >feeds.html
        if [ "$FAULT" = missing-signature ]; then rm ipk/all/Packages.sig; fi
        find apk ipk feeds.html -type f | LC_ALL=C sort | xargs sha256sum >pages-feeds.sha256
        tar -czf ../release/pages-feeds.tar.gz apk ipk feeds.html pages-feeds.sha256
    )
    # Git Bash prefixes binary names with '*'. Match the Ubuntu manifest.
    (cd release && sha256sum pages-feeds.tar.gz | sed 's/ \*/  /' >SHA256SUMS)
    if [ "$FAULT" = missing-checksum ]; then : >release/SHA256SUMS; fi
    (
        cd presets
        echo '{}' >manifest.json
        tar -czf presets-bundle.tar.gz manifest.json
        if [ "$FAULT" = mixed-presets ]; then echo '{"new":true}' >manifest.json; fi
        sha256sum manifest.json presets-bundle.tar.gz | sed 's/ \*/  /' >SHA256SUMS
    )
    gh() {
        case "$2" in
            list) printf '%s\n' presets-latest v1.0.9-r2 v1.0.9-r10 ;;
            download)
                case "$3" in
                    v1.0.9-r10) return 0 ;;
                    presets-latest) cp -r presets site/ ;;
                    *) return 1 ;;
                esac ;;
            *) return 1 ;;
        esac
    }
    """
    result = _bash(setup + check, tmp_path, FAULT=fault)
    assert (result.returncode == 0) == (not fault), result.stderr
