# Results

Two independent result sets, matching the scope split explained in
`../KNOWN_ISSUES.md`.

## Golden model (Python-only; no RTL involved)

Source logs: `../docs/results/golden_model_selftest_log.txt`,
`../docs/results/vector_generation_log.txt`.

`conv_reference.py`'s three hand-computed self-tests (a plain 2x2-output
conv, a rounding/requantization case, and a saturation case) all **PASS**
-- see the self-test log for the exact hand-worked numbers each asserts
against.

`gen_test_vectors.py` generated and ran **54 vectors** (50 randomized +
4 corner cases, fixed RNG seed `20260803` for reproducibility) through the
golden model with zero errors; all 4 corner-case defined-behavior
assertions (see `../corner_cases/corner_case_plan.md`) passed. This is a
**self-consistency** result -- the golden model reproducing sane, correctly
saturating/rounding output on itself -- not a match rate against RTL. No
NVDLA RTL datapath (CMAC/CACC/SDP/etc.) was simulated, so there is no
golden-vs-RTL comparison to report; see below and `../KNOWN_ISSUES.md`.

## GLB (real RTL) CSB + interrupt verification

Source log: `../docs/results/sim_glb_log.txt`.

**7 / 7 cocotb tests PASS** against the real, generated
`NV_NVDLA_glb` block (see `../ATTRIBUTION.md`):

| Test | Result |
|---|---|
| `test_hw_version_readonly` | PASS |
| `test_core_intr_requires_falcon_domain_settle` | PASS (see finding below) |
| `test_mask_polarity_active_low` | PASS |
| `test_status_latches_until_cleared` | PASS |
| `test_set_register_debug_trigger` | PASS |
| `test_status_bits_are_independent` | PASS |
| `test_concurrent_set_and_clear_assertion_unreachable` | PASS (documents an unreachability finding, not a bug -- see below) |

### Notable real findings (not fabricated, not hidden)

1. **`core_intr` crosses clock domains.** It is not a simple same-cycle
   register of the mask/status logic -- `NV_NVDLA_GLB_ic.v` registers it
   once in the `nvdla_core_clk` domain and then passes it through a real
   3-stage synchronizer (`NV_NVDLA_sync3d_c`) clocked by the *independent*
   `nvdla_falcon_clk` domain. The first version of this testbench checked
   `core_intr` right after a couple of core-clock edges and got a false
   failure; `test_core_intr_requires_falcon_domain_settle` now explicitly
   demonstrates the latency instead of silently working around it. Real
   firmware polling this interrupt from the falcon side needs to account
   for this settle time; register-bus-side polling of the `STATUS`
   register itself is unaffected (same-domain, no extra latency).
2. **Mask polarity is active-low**, the opposite of the more common
   active-high "enable" idiom (`core_intr_w = (~mask & status) | ...`).
   Confirmed correct-and-intentional by exercising both polarities.
3. **The RTL's own `nv_assert_never` ("Error! Set and clear interrupt
   concurrently!") is unreachable via this single-CSB-master
   integration** -- both trigger conditions decode from the same
   single-request address compare, so they are mutually exclusive by
   construction. Documented rather than silently dropped; see
   `test_concurrent_set_and_clear_assertion_unreachable`.

None of the 7 tests exercise the fault-controller (`csb2gec_*`) port or
any datapath engine's actual compute -- see `../KNOWN_ISSUES.md` for the
full account of what's in and out of scope.
