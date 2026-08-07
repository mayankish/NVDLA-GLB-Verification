# Corner case plan

Two independent corner-case sets exist in this repo, covering the two
halves of the scoped verification (see `../KNOWN_ISSUES.md` for why the
scope is split this way: golden model on its own, real RTL scoped to the
GLB CSB+interrupt block).

## Golden model corner cases (`golden_model/gen_test_vectors.py`)

All four are generated, run through `conv2d_int8`, and asserted against
their defined behavior inside `gen_test_vectors.py` itself (the script
raises `AssertionError` and stops if any of these fail).

| Case | What's fed in | Defined correct behavior |
|---|---|---|
| `corner_all_zero_input` | all-zero input tensor, random weights, zero bias | output must be exactly zero everywhere -- zero times anything, plus zero bias, is zero regardless of weights |
| `corner_max_magnitude_weights` | input = all +127, weights = all -128 (both at their int8 extremes) | the true product sum is deeply negative (`int32` accumulator would overflow if not saturated); output must saturate to int8 min (-128), not wrap around |
| `corner_saturating_activation` | input = all +127, weights = all +127 | true product sum is deeply positive; requant + ReLU must clamp to int8 max (127), not wrap |
| `corner_minimum_size_layer` | 1 input channel, 1x1 spatial input, 1x1 kernel, 1 output channel | smallest legal shape; must produce a well-formed 1x1x1 output equal to the single scalar multiply, not throw a shape error |

## GLB (real RTL) corner / fault cases (`sim/tb_nvdla_glb.py`)

These target the real `NV_NVDLA_GLB_CSB_reg.v` / `NV_NVDLA_GLB_ic.v`
register and interrupt semantics (see `../driver/csb_sequence.py` for the
register map this is based on). Results for each are in
`../docs/results/sim_glb_log.txt` -- a failing case here would be a real,
useful finding, not something to hide.

| Case | What's exercised | Expected real-hardware behavior |
|---|---|---|
| Read `NVDLA_GLB_S_NVDLA_HW_VERSION_0` | CSB read of offset 0x0 | returns the fixed `{minor=0x3030, major=0x31}` field values hardwired in the RTL |
| Mask polarity | write `NVDLA_GLB_S_INTR_MASK_0`, trigger a done bit via the debug SET register, observe `core_intr` | mask bits are **active-low** in this RTL (`core_intr_w = ~mask & status`, confirmed by reading `NV_NVDLA_GLB_ic.v`) -- mask=0 must let the interrupt through, mask=1 must suppress it. This is the opposite of the more common active-high convention and is exactly the kind of detail a self-authored testbench would get wrong by assuming the "obvious" polarity. |
| SET-register debug trigger | write `NVDLA_GLB_S_INTR_SET_0` with a given bit set | that engine's status bit goes high with no real engine attached -- a genuine, intentional NVDLA debug/test feature, not a workaround this project invented |
| Write-1-to-clear STATUS | write `NVDLA_GLB_S_INTR_STATUS_0` with a status bit set, after that bit is already high | the bit clears; `core_intr` deasserts once all unmasked status bits are clear |
| Illegal concurrent SET + STATUS-clear | drive a write to SET and a write to STATUS-clear on the *same* register-write cycle for the same engine | the RTL contains its own `nv_assert_never` guarding exactly this ("Error! Set and clear interrupt concurrently!") -- this case checks that the real design's own internal assertion is reachable and fires, not a property this project invented from scratch |

Reporting convention: every row above that ran is reported PASS/FAIL in
`docs/results/sim_glb_log.txt` exactly as observed -- see
`results/match_rate_report.md` for the summary.
