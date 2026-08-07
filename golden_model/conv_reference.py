#!/usr/bin/env python3
"""
conv_reference.py -- standalone numpy int8 convolution golden model.

ORIGINAL WORK for this project (not derived from nvdla/hw or nvdla/sw).

Scope note (see ../KNOWN_ISSUES.md for the full story): this reference was
built to be diffed against NVDLA's real CACC/CMAC/SDP RTL datapath output,
per this project's original plan. That full-datapath cosimulation was
assessed infeasible in this sandbox (getting nv_small to elaborate requires
either reimplementing Synopsys DesignWare arithmetic primitives -- DW02_tree,
DW_lsd, DW_minmax, which sit inside the real MAC/accumulate path -- as
behavioral stand-ins, or a licensed DesignWare library, neither of which is
available here). Standing in for real multiply-accumulate arithmetic would
mean this "verification" was quietly checking code written for this project
against other code written for this project, defeating the point. So this
model exists and is validated on its own terms: internally self-consistent,
hand-checked against manually computed examples (see the __main__ block and
docs/results/golden_model_selftest_log.txt), and used to produce the
data/expected-output vector pairs in vectors/. It is NOT claimed to be
bit-exact against NVDLA's real quantization pipeline.

Quantization scheme implemented (a standard, documented per-tensor affine
int8 requantization -- this is a common, reasonable choice, but it is this
project's OWN choice, not transcribed from an NVDLA register spec field,
since exercising the real SDP scaling hardware was out of scope):
  1. accumulate int8 x int8 products (+ int32 bias) in int32
  2. multiply by an integer scale, round-half-away-from-zero, >> shift
  3. saturate to signed int8 [-128, 127]
"""

import numpy as np


def conv2d_int8(x, w, bias, scale, shift, stride=1):
    """
    x:     (Cin, Hin, Win)      int8
    w:     (Cout, Cin, Kh, Kw)  int8
    bias:  (Cout,)              int32
    scale: (Cout,)              int32 -- per-output-channel requant multiplier
    shift: (Cout,)              int32 -- per-output-channel requant right-shift
    returns: (Cout, Hout, Wout) int8
    """
    x = np.asarray(x, dtype=np.int64)
    w = np.asarray(w, dtype=np.int64)
    bias = np.asarray(bias, dtype=np.int64)
    scale = np.asarray(scale, dtype=np.int64)
    shift = np.asarray(shift, dtype=np.int64)

    cin, hin, win = x.shape
    cout, cin_w, kh, kw = w.shape
    assert cin == cin_w, f"channel mismatch: input has {cin}, weight expects {cin_w}"

    hout = (hin - kh) // stride + 1
    wout = (win - kw) // stride + 1
    assert hout > 0 and wout > 0, "kernel larger than (stride-adjusted) input"

    acc = np.zeros((cout, hout, wout), dtype=np.int64)
    for oy in range(hout):
        for ox in range(wout):
            iy, ix = oy * stride, ox * stride
            patch = x[:, iy:iy + kh, ix:ix + kw]                    # (Cin,Kh,Kw)
            # int32-domain MAC: sum over Cin,Kh,Kw of patch*kernel, per Cout
            acc[:, oy, ox] = np.tensordot(w, patch, axes=([1, 2, 3], [0, 1, 2]))
    acc += bias[:, None, None]
    acc = np.clip(acc, -(2**31), 2**31 - 1)  # int32 accumulator saturation

    out = np.empty_like(acc)
    for c in range(cout):
        prod = acc[c] * scale[c]
        s = shift[c]
        if s > 0:
            half = 1 << (s - 1)
            rounded = np.where(prod >= 0, prod + half, prod - half)
            out[c] = rounded // (1 << s)
        else:
            out[c] = prod
    out = np.clip(out, -128, 127)
    return out.astype(np.int8)


def relu_int8(x):
    return np.clip(x, 0, 127).astype(np.int8)


if __name__ == "__main__":
    # Hand-computed sanity check.
    # Input:  1 channel, 3x3, all value 1
    # Weight: 1 output channel, 1 input channel, 2x2, all value 2
    # -> each of the 4 output positions sums 4 taps of (1*2) = 8, + bias 1 = 9
    # scale=1, shift=0 -> requant is a no-op -> expect a 2x2 output, all 9
    x = np.ones((1, 3, 3), dtype=np.int8)
    w = np.full((1, 1, 2, 2), 2, dtype=np.int8)
    bias = np.array([1], dtype=np.int32)
    scale = np.array([1], dtype=np.int32)
    shift = np.array([0], dtype=np.int32)

    result = conv2d_int8(x, w, bias, scale, shift)
    expected = np.full((1, 2, 2), 9, dtype=np.int8)

    print("=== conv_reference.py hand-computed self-test ===")
    print("input:\n", x[0])
    print("weight:\n", w[0, 0])
    print("bias:", bias, "scale:", scale, "shift:", shift)
    print("result:\n", result[0])
    print("expected:\n", expected[0])
    ok = np.array_equal(result, expected)
    print("PASS" if ok else "FAIL")
    assert ok, "hand-computed self-test FAILED"

    # Second hand-check: requantization rounding + saturation path.
    # 1x1x1x1 conv: single MAC = 100*3 = 300, bias 0, scale=1, shift=2
    # -> (300 + 2) >> 2 = 75  (round-half-away-from-zero of 300/4=75.0 exactly)
    x2 = np.array([[[100]]], dtype=np.int8)
    w2 = np.array([[[[3]]]], dtype=np.int8)
    bias2 = np.array([0], dtype=np.int32)
    scale2 = np.array([1], dtype=np.int32)
    shift2 = np.array([2], dtype=np.int32)
    result2 = conv2d_int8(x2, w2, bias2, scale2, shift2)
    expected2 = np.array([[[75]]], dtype=np.int8)
    print("\nresult2:", result2.ravel(), "expected2:", expected2.ravel())
    ok2 = np.array_equal(result2, expected2)
    print("PASS" if ok2 else "FAIL")
    assert ok2, "rounding/requant self-test FAILED"

    # Third check: saturation clamps correctly.
    x3 = np.array([[[127]]], dtype=np.int8)
    w3 = np.array([[[[127]]]], dtype=np.int8)
    bias3 = np.array([0], dtype=np.int32)
    scale3 = np.array([1], dtype=np.int32)
    shift3 = np.array([0], dtype=np.int32)
    result3 = conv2d_int8(x3, w3, bias3, scale3, shift3)
    # 127*127 = 16129, way above int8 max -> must saturate to 127
    print("\nresult3 (saturation):", result3.ravel(), "expected: [127]")
    assert result3.ravel()[0] == 127, "saturation self-test FAILED"
    print("PASS")

    print("\nALL SELF-TESTS PASSED")
