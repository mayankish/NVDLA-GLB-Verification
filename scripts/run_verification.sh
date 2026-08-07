#!/usr/bin/env bash
# scripts/run_verification.sh
# Runs everything in this repo's automated flow: golden model self-test +
# vector generation, then the GLB cocotb testbench. Requires: python3 +
# numpy, iverilog, cocotb (`pip install cocotb`). See README.md.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO_ROOT="$(pwd)"

mkdir -p docs/results

echo "=== golden model self-test ==="
(cd golden_model && python3 conv_reference.py) | tee docs/results/golden_model_selftest_log.txt

echo "=== golden model vector generation (54 vectors: 50 random + 4 corner cases) ==="
(cd golden_model && python3 gen_test_vectors.py) | tee docs/results/vector_generation_log.txt

echo "=== GLB cocotb testbench (real NVDLA RTL: CSB register interface + interrupt controller) ==="
(cd sim && make) | tee docs/results/sim_glb_log.txt

echo
echo "Done. See docs/results/ for full logs and results/match_rate_report.md for the summary."
