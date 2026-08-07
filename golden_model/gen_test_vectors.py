#!/usr/bin/env python3
"""
gen_test_vectors.py -- generates randomized + corner-case conv vectors and
runs them through conv_reference.py, saving input/weight/output as .npy
under vectors/ plus a manifest.

ORIGINAL WORK for this project.

Per KNOWN_ISSUES.md, these vectors are run against the golden model ONLY,
not against NVDLA RTL (full nv_small datapath cosimulation was out of scope
-- see conv_reference.py's module docstring for why). "match rate" in this
project's results/match_rate_report.md is therefore a self-consistency
report (does the model reproduce the same output on replay, are shapes/
ranges sane) rather than a golden-vs-RTL diff.
"""

import numpy as np
import json
import os

from conv_reference import conv2d_int8

VECTOR_DIR = os.path.join(os.path.dirname(__file__), "vectors")
CIN, COUT, HIN, WIN, KH, KW = 4, 4, 8, 8, 3, 3  # nv_small-scale: small atomic sizes


def rand_layer(rng, cin=CIN, cout=COUT, hin=HIN, win=WIN, kh=KH, kw=KW):
    x = rng.integers(-128, 128, size=(cin, hin, win), dtype=np.int16).astype(np.int8)
    w = rng.integers(-128, 128, size=(cout, cin, kh, kw), dtype=np.int16).astype(np.int8)
    bias = rng.integers(-1000, 1000, size=(cout,)).astype(np.int32)
    scale = rng.integers(1, 8, size=(cout,)).astype(np.int32)
    shift = rng.integers(0, 4, size=(cout,)).astype(np.int32)
    return x, w, bias, scale, shift


def save_vector(idx, name, x, w, bias, scale, shift, out):
    d = os.path.join(VECTOR_DIR, f"{idx:03d}_{name}")
    os.makedirs(d, exist_ok=True)
    np.save(os.path.join(d, "input.npy"), x)
    np.save(os.path.join(d, "weight.npy"), w)
    np.save(os.path.join(d, "bias.npy"), bias)
    np.save(os.path.join(d, "scale.npy"), scale)
    np.save(os.path.join(d, "shift.npy"), shift)
    np.save(os.path.join(d, "expected_output.npy"), out)
    return {
        "idx": idx, "name": name, "dir": os.path.basename(d),
        "input_shape": list(x.shape), "weight_shape": list(w.shape),
        "output_shape": list(out.shape),
        "output_min": int(out.min()), "output_max": int(out.max()),
    }


def main():
    os.makedirs(VECTOR_DIR, exist_ok=True)
    rng = np.random.default_rng(seed=20260803)  # fixed seed: reproducible
    manifest = []

    # 50 randomized vectors
    for i in range(50):
        x, w, bias, scale, shift = rand_layer(rng)
        out = conv2d_int8(x, w, bias, scale, shift)
        manifest.append(save_vector(i, "random", x, w, bias, scale, shift, out))

    idx = 50

    # Corner case 1: all-zero input tensor
    x = np.zeros((CIN, HIN, WIN), dtype=np.int8)
    w = rng.integers(-128, 128, size=(COUT, CIN, KH, KW), dtype=np.int16).astype(np.int8)
    bias = np.zeros((COUT,), dtype=np.int32)
    scale = np.ones((COUT,), dtype=np.int32)
    shift = np.zeros((COUT,), dtype=np.int32)
    out = conv2d_int8(x, w, bias, scale, shift)
    # defined behavior: zero input * any weight + zero bias = 0 everywhere
    assert np.all(out == 0), "all-zero-input corner case did not produce all-zero output"
    manifest.append(save_vector(idx, "corner_all_zero_input", x, w, bias, scale, shift, out))
    idx += 1

    # Corner case 2: max-magnitude weights (+/-128 boundary), max input
    x = np.full((CIN, HIN, WIN), 127, dtype=np.int8)
    w = np.full((COUT, CIN, KH, KW), -128, dtype=np.int8)
    bias = np.zeros((COUT,), dtype=np.int32)
    scale = np.ones((COUT,), dtype=np.int32)
    shift = np.zeros((COUT,), dtype=np.int32)
    out = conv2d_int8(x, w, bias, scale, shift)
    # defined behavior: large negative accumulation must saturate to -128, not wrap
    assert np.all(out == -128), "max-weight corner case did not saturate to int8 min"
    manifest.append(save_vector(idx, "corner_max_magnitude_weights", x, w, bias, scale, shift, out))
    idx += 1

    # Corner case 3: saturating activation (post-ReLU clamp at int8 max)
    x = np.full((CIN, HIN, WIN), 127, dtype=np.int8)
    w = np.full((COUT, CIN, KH, KW), 127, dtype=np.int8)
    bias = np.zeros((COUT,), dtype=np.int32)
    scale = np.ones((COUT,), dtype=np.int32)
    shift = np.zeros((COUT,), dtype=np.int32)
    out_preact = conv2d_int8(x, w, bias, scale, shift)
    from conv_reference import relu_int8
    out = relu_int8(out_preact)
    # defined behavior: saturating positive accumulation -> pre-act clamps to
    # +127, ReLU is then a no-op at that boundary (already >= 0)
    assert np.all(out == 127), "saturating-activation corner case did not clamp to 127"
    manifest.append(save_vector(idx, "corner_saturating_activation", x, w, bias, scale, shift, out))
    idx += 1

    # Corner case 4: minimum-size layer (1x1 kernel, 1 input channel, 1 output channel)
    x = rng.integers(-128, 128, size=(1, 1, 1), dtype=np.int16).astype(np.int8)
    w = rng.integers(-128, 128, size=(1, 1, 1, 1), dtype=np.int16).astype(np.int8)
    bias = np.zeros((1,), dtype=np.int32)
    scale = np.ones((1,), dtype=np.int32)
    shift = np.zeros((1,), dtype=np.int32)
    out = conv2d_int8(x, w, bias, scale, shift)
    # defined behavior: 1x1x1x1 conv against 1x1x1 input == a single scalar multiply
    assert out.shape == (1, 1, 1), "minimum-size layer did not produce a 1x1x1 output"
    manifest.append(save_vector(idx, "corner_minimum_size_layer", x, w, bias, scale, shift, out))
    idx += 1

    with open(os.path.join(VECTOR_DIR, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)

    print(f"generated {len(manifest)} vectors ({len(manifest) - 4} random + 4 corner cases)")
    print(f"vectors written under: {VECTOR_DIR}")
    for m in manifest[-4:]:
        print(f"  corner case: {m['name']}  in={m['input_shape']} w={m['weight_shape']} "
              f"out={m['output_shape']} range=[{m['output_min']},{m['output_max']}]")


if __name__ == "__main__":
    main()
