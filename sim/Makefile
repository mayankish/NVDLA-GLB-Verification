# cocotb Makefile for the GLB (CSB register interface + interrupt
# controller) testbench -- see ../KNOWN_ISSUES.md for why this is the
# scoped RTL verification target instead of the full nv_small datapath.
#
# NOTE: RTL_DIR is intentionally a RELATIVE path. This project's absolute
# path contains spaces ("SoC Verification", "NVDLA SoC verification"),
# which breaks GNU Make's word-splitting if fed to VERILOG_SOURCES via an
# absolute path -- relative paths from this Makefile's own directory avoid
# the issue entirely.
RTL_DIR := ../platform/rtl_generated

SIM ?= icarus
TOPLEVEL_LANG ?= verilog
# COMPILE_ARGS (not EXTRA_ARGS): EXTRA_ARGS is passed to BOTH the iverilog
# compile step AND the vvp run step, and vvp doesn't understand -g2012.
COMPILE_ARGS += -g2012
# NV_NVDLA_sync3d_c.v's prand_inst0/1 functions (metastability-resolution-
# time randomization, for timing-check realism only) call $RollPLI(), a
# proprietary VCS PLI task not available in open-source simulators. The
# RTL's own `ifdef chain already has a clean fallback for exactly this
# case -- PRAND_OFF selects a deterministic passthrough (prand_inst=min)
# instead of calling $RollPLI. This is a real, pre-existing NVIDIA-authored
# conditional-compilation path, not a stand-in invented for this project.
COMPILE_ARGS += -DPRAND_OFF

VERILOG_SOURCES += $(RTL_DIR)/NV_NVDLA_GLB_CSB_reg.v
VERILOG_SOURCES += $(RTL_DIR)/NV_NVDLA_GLB_csb.v
VERILOG_SOURCES += $(RTL_DIR)/NV_NVDLA_GLB_fc.v
VERILOG_SOURCES += $(RTL_DIR)/NV_NVDLA_GLB_ic.v
VERILOG_SOURCES += $(RTL_DIR)/NV_NVDLA_sync3d_c.v
# vlibs cell-level dependencies pulled in transitively by NV_NVDLA_sync3d_c.v
# (all real, unmodified nvdla/hw vmod/vlibs source -- see ATTRIBUTION.md)
VERILOG_SOURCES += $(RTL_DIR)/NV_BLKBOX_SRC0.v
VERILOG_SOURCES += $(RTL_DIR)/MUX2HDD2.v
VERILOG_SOURCES += $(RTL_DIR)/sync3d_c_ppp.v
VERILOG_SOURCES += $(RTL_DIR)/p_SSYNC3DO_C_PPP.v
VERILOG_SOURCES += $(RTL_DIR)/NV_NVDLA_glb.v

TOPLEVEL = NV_NVDLA_glb
MODULE = tb_nvdla_glb

# tb_nvdla_glb.py imports csb_sequence.py from ../driver.
export PYTHONPATH := $(PWD)/../driver:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim
