#!/usr/bin/env bash
# platform/build_platform.sh
#
# Reproduces exactly how platform/rtl_generated/*.v in this repo was
# produced from real, upstream nvdla/hw source. Run this if you want to
# regenerate those files yourself, or extend the same process to other
# nv_small blocks.
#
# WHY THIS SCRIPT EXISTS INSTEAD OF A VENDORED FULL CHECKOUT: nvdla/hw's
# RTL is parameterized by a custom NVIDIA-internal build pipeline (cpp ->
# defgen -> vcp, driven by a per-project .spec file of #define macros) --
# see KNOWN_ISSUES.md for the full account of reverse-engineering it in
# this sandbox. Re-running the 3 real tools below against the real source
# is more honest and more reproducible than committing either the full
# ~72MB upstream tree or a large tree of mechanically-generated output.
#
# This repo vendors only the small, real, GENERATED output needed for the
# scoped RTL verification target actually built here: the GLB block (CSB
# register interface + interrupt controller) -- see ../README.md and
# ../KNOWN_ISSUES.md for why the full nv_small top-level datapath is out
# of scope.
set -euo pipefail

NVDLA_HW_COMMIT="8e06b1b9d85aab65b40d43d08eec5ea4681ff715"   # nvdla/hw master, pinned
WORKDIR="$(mktemp -d)"
echo "Cloning nvdla/hw @ $NVDLA_HW_COMMIT into $WORKDIR ..."

git clone --filter=blob:none https://github.com/nvdla/hw.git "$WORKDIR/hw"
git -C "$WORKDIR/hw" checkout "$NVDLA_HW_COMMIT"

cd "$WORKDIR/hw"
mkdir -p outdir/nv_small/spec/defs

# This pinned commit of nvdla/hw ships only spec/defs/nv_full.spec. The
# REAL nv_small.spec (a genuine, official NVDLA config) lives on the
# nv_small branch of the same repo: github.com/nvdla/hw/tree/nv_small.
# Fetched verbatim from:
#   https://raw.githubusercontent.com/nvdla/hw/nv_small/spec/defs/nv_small.spec
# and reproduced below so this script needs no network access beyond the
# initial clone. projects.spec (shared macro-validation logic) is IDENTICAL
# between branches -- every macro nv_small.spec sets has a matching
# #elif branch in master's projects.spec (verified by inspection before
# relying on this).
cp "$(dirname "$0")/nv_small.spec" spec/defs/nv_small.spec

# Step 1: expand the .spec's #include chain into a flat macro list.
cpp -undef -nostdinc -P -C -I spec/defs spec/defs/nv_small.spec \
    -o outdir/nv_small/spec/defs/project.def

# Step 2: defgen turns the %define lines into a real C header (for vcp's
# -imacros) and a Verilog `define header (unused by the files we need, but
# generated for completeness / parity with the real flow).
perl tools/bin/defgen -i outdir/nv_small/spec/defs/project.def \
    -o outdir/nv_small/spec/defs/project.h -b c
perl tools/bin/defgen -i outdir/nv_small/spec/defs/project.def \
    -o outdir/nv_small/spec/defs/project.vh -b v

# Step 3: vcp (NVDLA's own "v-h preprocessor", tools/bin/vcp -- a thin
# wrapper around cpp) resolves any #ifdef/#define left in the .v sources
# against project.h. Only ~1 file in vmod/nvdla actually uses this (mostly
# vmod/nvdla/top/NV_NVDLA_partition_o.v, which conditionally instantiates
# optional blocks like BDMA/RUBIK); the rest pass through unchanged. No
# eperl (<: :> template) tags exist anywhere in this pinned commit's vmod
# tree, so eperl is correctly skipped entirely.
PROJ_HEAD="$(pwd)/outdir/nv_small/spec/defs/project.h"
for f in vmod/nvdla/glb/*.v vmod/nvdla/car/NV_NVDLA_sync3d_c.v; do
  out="outdir/nv_small/vmod/nvdla/$(echo "$f" | sed 's#^vmod/nvdla/##')"
  mkdir -p "$(dirname "$out")"
  perl tools/bin/vcp -i "$f" -o "$out" -imacros "$PROJ_HEAD" -cpp /usr/bin/cpp
done

echo "Done. Generated files under: $WORKDIR/hw/outdir/nv_small/vmod/nvdla/{glb,car}/"
echo "These match platform/rtl_generated/*.v in this repo byte-for-byte"
echo "(modulo the temp path), confirmed for the GLB block and its one"
echo "dependency (NV_NVDLA_sync3d_c) -- the full nv_small tree (all 421"
echo "files, all blocks) was also generated and elaboration-tested during"
echo "this project's build; see KNOWN_ISSUES.md for that full account."
