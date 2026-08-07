# Execution Guide: NVDLA GLB Verification (WSL2)

Step-by-step instructions to run this repo on your own Windows laptop
under WSL2 and get fresh, real output for your own documentation. No
hardware is involved anywhere in this project — everything here is
simulation and a standalone Python golden model.

Expect about 10-15 minutes end to end, most of it environment setup.

---

## 1. One-time environment setup

Open your WSL2 Ubuntu shell and install the toolchain:

```bash
sudo apt update
sudo apt install -y iverilog python3 python3-pip git
pip3 install --user numpy cocotb
```

Verify:

```bash
iverilog -V | head -1     # Icarus Verilog version 10.3 or newer
vvp -V | head -1
python3 -c "import numpy; print(numpy.__version__)"
python3 -c "import cocotb; print(cocotb.__version__)"
```

This project needs nothing beyond Icarus Verilog + cocotb + numpy — no
Verilator, no formal tools, no RISC-V toolchain, no hardware.

**If you have [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build)
installed** (shell prompt shows `⦗OSS CAD Suite⦘` after sourcing its
`environment` script), its bundled `iverilog`/`vvp` will be used instead
of the apt ones above, and can fail with a `GLIBC_2.3x' not found` error
the moment cocotb tries to load your system's Python library — see
Troubleshooting below. This doesn't happen with a plain `apt`-installed
`iverilog`.

## 2. Get the repo into WSL

Copy the project into your Linux home directory rather than working
directly on the Windows-filesystem mount (`/mnt/c/...`, `/mnt/e/...`,
etc.) — `make`'s timestamp-based rebuilds and cocotb's build directory can
behave oddly over the DrvFs/9P mount, and native filesystem I/O is
meaningfully faster:

```bash
# Adjust the source path below to wherever this repo actually lives on
# your Windows filesystem:
cp -r "/mnt/e/path/to/NVDLA SoC verification" ~/nvdla_glb
cd ~/nvdla_glb
```

Do everything below from `~/nvdla_glb`.

## 3. Run everything in one shot

```bash
bash scripts/run_verification.sh
```

This runs, in order: the golden model's self-test, 54-vector generation
(50 random + 4 corner cases), and the 7-test cocotb GLB testbench — and
writes real logs to `docs/results/`. If it completes without you needing
to look at anything else, you're done; the rest of this guide is the
step-by-step breakdown plus what to expect at each stage, in case
something doesn't work first try.

## 4. Step by step

### 4.1 Golden model self-test

```bash
cd golden_model
python3 conv_reference.py
```

This is a standalone numpy int8 convolution reference (`conv2d_int8`) with
3 hand-computed self-tests baked into its own `__main__` block — it does
not touch any RTL. Expect:

```
...
PASS
...
result3 (saturation): [127] expected: [127]
PASS

ALL SELF-TESTS PASSED
```

### 4.2 Generate test vectors

```bash
python3 gen_test_vectors.py
```

Writes 54 `.npy`-format vectors (50 random, seed `20260803`, plus 4 named
corner cases: all-zero input, max-magnitude weights, saturating
activation, minimum-size layer) under `golden_model/vectors/`, plus a
`manifest.json` describing each one. Expect a line per corner case and a
final vector count. This is a self-consistency artifact for the golden
model, not something diffed against RTL — see `KNOWN_ISSUES.md` for
exactly why this project's RTL-verification track and golden-model track
are reported separately rather than as one combined "match rate."

### 4.3 The GLB cocotb testbench (the real RTL result)

```bash
cd ../sim
make
```

This compiles the real, generated `platform/rtl_generated/NV_NVDLA_glb.v`
(and its real dependencies) with Icarus Verilog and runs 7 cocotb tests
against it. Expect:

```
** TEST                                                              STATUS ...
** tb_nvdla_glb.test_hw_version_readonly                              PASS
** tb_nvdla_glb.test_core_intr_requires_falcon_domain_settle          PASS
** tb_nvdla_glb.test_mask_polarity_active_low                         PASS
** tb_nvdla_glb.test_status_latches_until_cleared                     PASS
** tb_nvdla_glb.test_set_register_debug_trigger                       PASS
** tb_nvdla_glb.test_status_bits_are_independent                      PASS
** tb_nvdla_glb.test_concurrent_set_and_clear_assertion_unreachable   PASS
** TESTS=7 PASS=7 FAIL=0 SKIP=0 ...
```

Two of these are worth reading the log output for, not just the PASS/FAIL
column: `test_core_intr_requires_falcon_domain_settle` documents that
`core_intr` crosses into an independent falcon clock domain through a real
3-stage synchronizer (so it isn't visible the same cycle a status bit
changes), and `test_mask_polarity_active_low` documents that the mask
register's polarity is inverted from the more common convention. Both are
genuine things this real RTL does, surfaced by writing this testbench —
not workarounds.

If you want to rebuild from a clean state (e.g. after editing the
testbench):

```bash
rm -rf sim_build results.xml __pycache__
make
```

## 5. Compare against this repo's own results

Your fresh output should match, line-for-line except timestamps/simulator
version banners:

- `docs/results/golden_model_selftest_log.txt`
- `docs/results/vector_generation_log.txt`
- `docs/results/sim_glb_log.txt`
- `results/match_rate_report.md` (the narrative summary of the above)

Copy your own freshly-generated logs into `docs/results/` (overwriting or
renaming as you prefer) as the artifact for your own documentation —
that's a real, independently-reproduced result from your own machine, not
a copy of this repo's.

## 6. Optional: regenerate the vendored RTL yourself

`platform/rtl_generated/*.v` is already vendored in this repo, so you do
not need to do this to run anything above. If you want to reproduce it
yourself from upstream `nvdla/hw` (e.g. to verify the provenance claim, or
to extend the same process to a different NVDLA block):

```bash
bash platform/build_platform.sh
```

This clones `nvdla/hw` at the pinned commit
(`8e06b1b9d85aab65b40d43d08eec5ea4681ff715`) into a temp directory and runs
NVDLA's own real 3-stage generation pipeline (`cpp` -> `defgen` -> `vcp`)
against it, using `platform/nv_small.spec`. Needs network access and
`perl` (`sudo apt install perl`, usually already present). It prints the
output directory at the end; diff it against
`platform/rtl_generated/NV_NVDLA_glb.v` etc. to confirm they match.

## Troubleshooting

- **`vvp` fails with `Unable to open lib .../libpython3.NN.so.1.0: .../oss-cad-suite/lib/libm.so.6: version 'GLIBC_2.3x' not found`**:
  you have [OSS CAD Suite](https://github.com/YosysHQ/oss-cad-suite-build)'s
  `environment` sourced, and its bundled `libm.so.6` (older, for broad
  portability) is shadowing the newer system one your system's
  `libpython3.*` needs when cocotb's VPI plugin loads it. Fix for this
  command:
  ```bash
  export LD_LIBRARY_PATH="/usr/lib/x86_64-linux-gnu:/lib/x86_64-linux-gnu:$LD_LIBRARY_PATH"
  bash scripts/run_verification.sh
  ```
  or run from a second terminal that never sourced OSS CAD Suite, with a
  plain `sudo apt install -y iverilog`. See the Caravel repo's
  `EXECUTION_GUIDE.md` troubleshooting section for the full explanation —
  same root cause, same fix, since both repos drive Icarus Verilog through
  cocotb the same way.
- **`iverilog` rejects the RTL with a size-cast/SystemVerilog syntax
  error**: you need `-g2012` (already set in `sim/Makefile` via
  `COMPILE_ARGS`); if you're invoking iverilog by hand outside the
  Makefile, add `-g2012` yourself.
- **Link error mentioning `$RollPLI`**: this is NVIDIA's proprietary VCS
  PLI call in `NV_NVDLA_sync3d_c.v`'s randomization path — already worked
  around in `sim/Makefile` via `-DPRAND_OFF` (a real, pre-existing
  `` `ifdef `` fallback in the RTL itself, not a stand-in). If you added
  your own build rule and dropped this define, add it back.
- **`ModuleNotFoundError: No module named 'csb_sequence'`**: `driver/` needs
  to be on `PYTHONPATH`; `sim/Makefile` already sets this
  (`export PYTHONPATH := $(PWD)/../driver:$(PYTHONPATH)`) — only relevant
  if you're running cocotb some other way.
- **`vvp` can't find `system.vpi` / no `$display` output**: a `vvp`
  module-search-path issue tied to how `vvp` is installed/invoked; a
  normal `apt install iverilog` on WSL2 should not hit this (it only came
  up in this project's own sandboxed build environment, which had no real
  package manager) — if you do, check `dpkg -L iverilog | grep vpi` for
  the real module path and pass it explicitly with `vvp -M <path>`.
- **Tests fail claiming `core_intr` never asserts**: make sure you haven't
  shortened any wait/settle time in the testbench — `core_intr` genuinely
  needs several falcon-clock periods to cross the real synchronizer (see
  4.3); this is a real hardware property, not testbench slack you can
  safely trim.
