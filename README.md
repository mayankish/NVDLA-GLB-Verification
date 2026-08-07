# NVDLA GLB Verification: CSB Register Interface + Interrupt Handshake

A verification environment built around the real, generated **GLB**
(global register file / interrupt controller) block from
**[nvdla/hw](https://github.com/nvdla/hw)** -- NVIDIA's open-sourced Deep
Learning Accelerator RTL -- plus a standalone numpy int8 convolution
golden model, all producing real, independently-reproducible results.

## Why this design, and why this scope

NVDLA's real, silicon-derived RTL is the point: verifying it means the
correctness ground truth exists independently of whoever wrote the
testbench. Getting the *full* accelerator (all compute engines) to
elaborate outside NVIDIA's original build/verification environment turned
out to require either reimplementing licensed Synopsys DesignWare
arithmetic IP as behavioral stand-ins, or having that license -- neither
of which is available here, and standing in for the actual
multiply-accumulate arithmetic would have quietly defeated the point (see
`KNOWN_ISSUES.md` for the full account, including the 49,594-error
elaboration attempt that led to this decision). This repo instead verifies
the real, unmodified **GLB** block end to end -- it needed zero behavioral
stand-ins of any kind -- covering the CSB register interface and the
interrupt handshake, exactly the fallback scope this project's own spec
pre-authorized.

## Architecture

```
        golden_model/                          platform/rtl_generated/
        conv_reference.py                       (real, generated NVDLA GLB)
        gen_test_vectors.py                     +------------------------+
        (standalone numpy int8,                 |    NV_NVDLA_glb.v      |
         validated on its own                   |  +------------------+  |
         terms -- see KNOWN_ISSUES.md            |  | NV_NVDLA_GLB_csb |  |  <-- csb2glb_req/resp
         for why it is NOT diffed               |  | (CSB protocol)   |  |      (driven by
         against RTL)                           |  +--------+---------+  |       driver/csb_sequence.py)
                                                 |           v            |
                                                 |  +------------------+  |
                                                 |  |NV_NVDLA_GLB_CSB  |  |
                                                 |  |_reg (regfile:    |  |
                                                 |  | HW_VERSION,      |  |
                                                 |  | INTR_MASK/SET/   |  |
                                                 |  | STATUS)          |  |
                                                 |  +--------+---------+  |
                                                 |           v            |
                                                 |  +------------------+  |
        sdp2glb_done_intr_pd,        ---------->|  | NV_NVDLA_GLB_ic  |--+--> core_intr
        cdp2glb_done_intr_pd, etc.               |  | (mask/status,    |  |    (crosses into the
        (per-engine "done" pulses,               |  |  core_intr_d,    |  |     falcon clock domain
         8 real engines)                         |  |  active-low mask)|  |     via a real 3-stage
                                                 |  +------------------+  |     synchronizer)
                                                 +------------------------+
```

## Repo layout

See `ATTRIBUTION.md` for exactly which files are real generated NVDLA RTL
vs. original work.

```
platform/            build_platform.sh (reproduces the RTL generation from
                      real upstream source) + the real nv_small.spec +
                      rtl_generated/ (the small, real, vendored RTL subset)
golden_model/         standalone numpy int8 conv reference + vector generator
driver/               cocotb CSB bus-functional driver for the GLB block
sim/                  cocotb testbench (tb_nvdla_glb.py) + Makefile
corner_cases/         corner-case plan (golden model AND GLB fault cases)
results/              match_rate_report.md (real numbers only)
scripts/              run_verification.sh
docs/results/         real captured logs
```

## How to run

```bash
pip install numpy cocotb
sudo apt install iverilog   # or build from source

./scripts/run_verification.sh
```

This runs, in order: the golden model's hand-computed self-test, 54-vector
generation (50 random + 4 corner cases), and the 7-test cocotb GLB
testbench. `platform/build_platform.sh` is separate -- run it only if you
want to reproduce `platform/rtl_generated/*.v` yourself from a fresh
`nvdla/hw` clone (requires network access; not part of the above flow
since the generated output is already vendored here).

## Results

All real, captured output; see `docs/results/` for the full logs and
`results/match_rate_report.md` for the complete breakdown.

**Golden model** (`golden_model_selftest_log.txt`, `vector_generation_log.txt`):
3/3 hand-computed self-tests PASS; 54/54 generated vectors (50 random + 4
corner cases) run cleanly with all corner-case behavioral assertions
holding. This is a self-consistency result, not a match rate against RTL
-- see Known Issues.

**GLB CSB + interrupt verification** (`sim_glb_log.txt`): **7/7 cocotb
tests PASS** against the real, generated `NV_NVDLA_glb` block, including
two genuine hardware findings surfaced while building this testbench: (1)
`core_intr` crosses from the core clock domain into an independent falcon
clock domain through a real 3-stage synchronizer, so it is not visible on
the same cycle as a core-clock-domain status change, and (2) the mask
register's polarity is active-low, opposite the more common convention.
Both are exercised explicitly, not worked around silently.

## Known issues

Every scope decision, toolchain fix, and thing left undone is documented
plainly in [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) -- including the full
account of attempting (and mostly succeeding at) full-chip elaboration
before deciding to scope down.

## Upstream

- NVDLA hardware: https://github.com/nvdla/hw (NVDLA Open Hardware License v1.0)
- NVDLA software (kernel driver reference): https://github.com/nvdla/sw

See [`ATTRIBUTION.md`](ATTRIBUTION.md) and [`LICENSE`](LICENSE).
