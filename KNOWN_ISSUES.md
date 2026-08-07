# Known issues, scope decisions, and how they were reached

This file exists because the non-negotiable rule for this project was: no
fabricated results, and any infeasible step gets documented plainly instead
of silently worked around. Everything below is a real thing that was tried,
found, or decided, in the order it happened.

## 1. This pinned commit of `nvdla/hw` ships only `nv_full.spec`

`spec/defs/` in `nvdla/hw` @ `8e06b1b9d85aab65b40d43d08eec5ea4681ff715`
contains only `nv_full.spec` and `projects.spec`. The real, official
`nv_small.spec` lives on a separate branch of the same repo
(`github.com/nvdla/hw/tree/nv_small`). Rather than hand-invent a "small"
config, this project fetched that real file verbatim
(`platform/nv_small.spec`) and verified every macro it sets has a matching
`#elif` branch in the pinned commit's `projects.spec` before relying on it
being compatible (it is).

## 2. Reverse-engineering the RTL generation pipeline

`nvdla/hw`'s own `Makefile`/`tmake` flow is built around an interactive
`tree.make` prompt and hardcoded 2016-era tool paths
(`/home/utils/gcc-4.9.3`, `perl-5.8.8`, etc.) that don't exist in this
sandbox (no root, no apt). Rather than emulate that whole harness, the
actual per-file transformation was reverse-engineered directly from
`tools/make/vmod_common.make` and `spec/defs/Makefile`:

1. `cpp -undef -nostdinc -P -C spec/defs/nv_small.spec` expands the
   `#include`/`#define` chain into a flat macro list.
2. `tools/bin/defgen` (a real NVDLA perl script) turns that into a C
   header (`project.h`).
3. `tools/bin/vcp` (also real, a thin wrapper around `cpp`) resolves any
   `#ifdef`/`#define` left directly in `.v` sources against `project.h`.

All three tools ran correctly using only stock Ubuntu 22.04 `cpp`/`perl`
(no 2016-era toolchain needed). Only ~1 file in the entire `vmod/nvdla`
tree (`NV_NVDLA_partition_o.v`) actually uses `#ifdef`; the rest pass
through `vcp` unchanged. **Zero eperl (`<: :>`) template tags exist
anywhere in this pinned commit's `vmod/` tree**, confirmed by a repo-wide
grep, so eperl was correctly skipped. `platform/build_platform.sh`
reproduces this exactly.

This was validated at full scale: **all 421 files in `vmod/nvdla` +
`vmod/vlibs` + `vmod/rams` + `vmod/include` were generated this way for
the complete `nv_small` configuration**, not just the small subset
actually vendored into this repo.

## 3. Full `nv_small` top-level elaboration was attempted -- and mostly worked

`iverilog -g2012` was pointed at the complete generated `nv_small` tree via
a translated `verif/dut/dut.f`. Elaboration produced **49,594 errors -- but
every single one was "Unknown module type," not a syntax or semantic
error in NVDLA's own logic.** They collapse to ~45 distinct missing module
*names* (not 45 bugs -- e.g. `NV_BLKBOX_SINK` alone accounts for 37,455 of
the 49,594, all the same missing cell repeated across a 400-file design).
The missing names fall into two very different categories:

- **Pure ASIC standard cells and blackbox markers**
  (`AN2D4PO4`, `CKLNQD12PO4`, `NV_CLK_gate_power`, `NV_BLKBOX_SINK/SRC0`,
  `sync3d`/`sync2d_c_pp` family, scan cells, and ~20 named RAM behavioral
  models like `nv_ram_rws_16x256`). These are physical-realization details
  with no bearing on functional/arithmetic correctness -- exactly the
  category of thing the Caravel project in this same series already
  handled with clearly-labeled behavioral stand-ins.
- **Synopsys DesignWare arithmetic IP** (`DW02_tree`, referenced **4,032
  times**, plus `DW_lsd`, `DW_minmax`). These sit directly inside the real
  MAC/accumulate datapath (multiplier partial-product reduction trees,
  used throughout CMAC/CACC/SDP).

## 4. Why the full datapath was scoped out (a judgment call, explained)

Stubbing `AN2D4PO4`-class cells is a physical-realization substitution --
the digital behavior is unaffected, and Caravel already established the
precedent for doing this honestly. Stubbing `DW02_tree` is different in
kind: it sits *inside* the arithmetic being verified. If this project wrote
its own behavioral replacement for a partial-product reduction tree and
then ran conv layers through it, a matching result between the golden
model and "RTL" would partly just be confirming that two pieces of code
written for this project agree with each other -- exactly the dependency
the mission brief for this project says not to introduce ("verifying it
means the correctness ground truth exists independent of whoever wrote the
testbench"). No Synopsys DesignWare license is available in this sandbox to
get the real cells instead.

Given that, and the sanctioned fallback explicitly named in this project's
own spec ("verifying the CSB register interface and interrupt handshake
alone, without the full datapath match-rate study"), RTL verification was
scoped to the **real, unmodified GLB block** (CSB register interface +
interrupt controller) -- which, checked independently, needed **zero
stand-ins of any kind**, only its own real, small set of dependencies
(`platform/rtl_generated/`, see `ATTRIBUTION.md`).

Consequence: `golden_model/` is real and validated on its own terms
(hand-computed self-checks, 54 generated+run vectors), but it is **not**
diffed against RTL output, since there is no RTL datapath running to diff
it against. See `results/match_rate_report.md` for exactly what "run"
means for those vectors in this repo.

## 5. `nvdla/sw` register macro names weren't reachable in the time available

The spec's Phase 2 asks the CSB driver's register programming order to be
based on `nvdla/sw`'s real kernel driver. A sparse checkout of `nvdla/sw`
(`kmd/port`, `kmd/include`) was pulled and its ISR entry point
(`nvdla_engine_isr` / `dla_isr_handler`) located in
`kmd/port/linux/nvdla_core_callbacks.c`, but the actual GLB register
offset macros are referenced from a generated/common header not included
in that sparse checkout, and chasing the full `kmd/common` source tree
down was judged not to be worth the remaining time budget for this
project (see the top-level effort/time tradeoffs across all three repos in
this series). Instead, `driver/csb_sequence.py`'s register map and
protocol were derived directly from reading the real, generated
`NV_NVDLA_GLB_csb.v` / `NV_NVDLA_GLB_CSB_reg.v` / `NV_NVDLA_GLB_ic.v` RTL,
which is authoritative for this exact hardware configuration regardless
of which document states it second-hand. Every field/bit position in
`csb_sequence.py`'s docstring is cited to a specific real RTL line/signal.

## 6. Toolchain issues hit and fixed while building the GLB testbench

- **iverilog needs `-g2012`**, not `-g2005`: `vmod/vlibs/RANDFUNC.vlib`
  uses a SystemVerilog size-cast the 2005 mode rejects.
- **`vvp` couldn't find its own `system.vpi`** (`$display`, `$finish`,
  `$test$plusargs` all came back "not defined by any module"). This
  sandbox's iverilog was extracted from a `.deb` into a non-standard
  prefix (`/tmp/toolchain/usr/...`), so `vvp`'s compiled-in default module
  search path (normally `/usr/lib/.../ivl`) pointed nowhere real. Fixed
  by turning the `vvp` PATH entry from a bare symlink into a wrapper
  script that always passes `-M /tmp/toolchain/usr/lib/x86_64-linux-gnu/ivl`
  -- the same class of fix already applied to `iverilog` itself
  (its `-B` flag) earlier in this project series, just not yet applied to
  `vvp`.
- **`NV_NVDLA_sync3d_c.v` calls `$RollPLI()`**, a proprietary VCS PLI task
  for randomizing metastability-resolution timing in the physical
  synchronizer model, for timing-check realism only. The RTL's own
  `` `ifdef `` chain already has a clean, NVIDIA-authored fallback for
  exactly this case (`` `ifdef PRAND_OFF``  selects a deterministic
  passthrough). Compiling with `-DPRAND_OFF` uses that real path instead
  of inventing a replacement.
- **`EXTRA_ARGS` in cocotb's Makefile applies to both the iverilog compile
  AND the vvp run step**; `-g2012`/`-DPRAND_OFF` had to go in
  `COMPILE_ARGS` instead (this exact class of issue was already hit and
  fixed in the Caravel project earlier in this series).
- **The mounted workspace folder rejects file deletion** (a known
  constraint of this sandbox's FUSE-mounted filesystem -- create/overwrite
  succeed, `unlink` returns `Operation not permitted`). This silently
  caused a stale, pre-`-DPRAND_OFF` `sim_build/sim.vvp` binary to keep
  being reused (`make` saw the `.v` sources hadn't changed and correctly,
  by its own logic, didn't recompile -- the actual problem was that
  `rm -rf sim_build` had failed and been ignored). Fixed by doing all
  `sim_build/` iteration in a native-filesystem scratch copy and only
  ever writing finished, correct source files (RTL, `.py`, `Makefile`,
  captured logs) back into the mounted project folder.

## 7. What is explicitly NOT done in this repo

- No NVDLA compute engine (CMAC/CACC/CDMA/CBUF/SDP/PDP/CDP/RUBIK/BDMA) RTL
  is simulated. No conv layer was ever run through real NVDLA hardware in
  this project -- only through the standalone Python golden model.
- The GLB block's `csb2gec_*` (fault-controller) port is tied off and not
  exercised.
- The `nv_small` vs `nv_full` distinction only matters for this project in
  the config macros passed to generation (Section 1); since only the GLB
  block is vendored, the small-vs-full config choice has zero effect on
  the RTL actually simulated here (GLB doesn't change between configs).
- The stretch-goal SV/UVM sequence layer on Questa (spec section on
  "Note on UVM vs. cocotb") was not attempted -- the spec explicitly marks
  this optional and secondary to the cocotb path, which is what's here.
