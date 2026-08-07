#!/usr/bin/env python3
"""
csb_sequence.py -- cocotb CSB (config space bus) bus-functional driver for
NVDLA's real GLB (global register file / interrupt controller) block.

ORIGINAL WORK for this project. The protocol and register map below are
transcribed directly from the real, generated RTL in
platform/rtl_generated/NV_NVDLA_GLB_csb.v, NV_NVDLA_GLB_CSB_reg.v and
NV_NVDLA_GLB_ic.v (see ATTRIBUTION.md) -- not invented, and not copied from
nvdla/sw (whose kernel driver's GLB-specific register macro names live in a
generated header this project's nvdla/sw checkout did not include; see
KNOWN_ISSUES.md). Every field position and semantic below has a comment
pointing at the RTL line/signal it came from.

===========================================================================
CSB request packet layout: csb2glb_req_pd[62:0]
  (from NV_NVDLA_GLB_csb.v's `assign req_xxx = req_pd[...]` block)
===========================================================================
  [21:0]  req_addr    -- WORD address (not byte address -- see below)
  [53:22] req_wdat    -- 32-bit write data
  [54]    req_write   -- 1 = write, 0 = read
  [55]    req_nposted -- 1 = non-posted (driver waits for a write response)
  [56]    req_srcpriv -- not used by GLB (no-connect)
  [60:57] req_wrbe    -- byte-enables, not used by GLB (always full-word)
  [62:61] req_level   -- not used by GLB (no-connect)

`csb2glb_req_prdy` is tied high permanently in this RTL (no backpressure).

Response packet: glb2csb_resp_pd[33:0]
  [33]   1 = write ack, 0 = read data
  [32]   error flag (GLB never sets this)
  [31:0] read data (or 0, for a write ack)

Word vs. byte addressing: NV_NVDLA_GLB_csb.v computes
  reg_offset = {req_addr[9:0], 2'b00}
i.e. reg_offset (what NV_NVDLA_GLB_CSB_reg.v's address decode actually
compares against 0x0/0x4/0x8/0xC) is req_addr multiplied by 4. So req_addr
is a WORD address: 0, 1, 2, 3 select the four registers below.

===========================================================================
Register map (NV_NVDLA_GLB_CSB_reg.v, word address -> name):
===========================================================================
  0  NVDLA_GLB_S_NVDLA_HW_VERSION_0  (read-only: {minor=0x3030, major=0x31})
  1  NVDLA_GLB_S_INTR_MASK_0         (read/write)
  2  NVDLA_GLB_S_INTR_SET_0          (write = debug/test trigger, sets status)
  3  NVDLA_GLB_S_INTR_STATUS_0       (read = current status, write 1 = clear)

Bit layout shared by MASK/SET/STATUS (from NV_NVDLA_GLB_CSB_reg.v's
`nvdla_glb_s_intr_{mask,set,status}_0_out` concatenations):
  bit 0/1   sdp_done_{mask,set,status}{0,1}
  bit 2/3   cdp_done_{mask,set,status}{0,1}
  bit 4/5   pdp_done_{mask,set,status}{0,1}
  bit 6/7   bdma_done_{mask,set,status}{0,1}
  bit 8/9   rubik_done_{mask,set,status}{0,1}
  bit 16/17 cdma_dat_done_{mask,set,status}{0,1}
  bit 18/19 cdma_wt_done_{mask,set,status}{0,1}
  bit 20/21 cacc_done_{mask,set,status}{0,1}
  (bits 10-15, 22-31 reserved/unused)

IMPORTANT, non-obvious, verified-by-reading-the-RTL semantics:
  - MASK POLARITY IS ACTIVE-LOW. NV_NVDLA_GLB_ic.v:
    `core_intr_w = (~sdp_done_mask0 & sdp_done_status0) | ...`
    mask=0 means the interrupt IS delivered to core_intr; mask=1 SUPPRESSES
    it. This is the opposite of the more common active-high "enable" idiom.
  - STATUS is write-1-to-clear, but SET/done_source (a real engine's actual
    done pulse) has PRIORITY over a same-cycle clear:
    `status_w = (done_set|done_source) ? 1 : (done_wr_clr) ? 0 : status;`
  - the SET register is a genuine, intentional hardware debug/self-test
    feature: writing bit N there sets that status bit exactly as if the
    real engine had pulsed done, with no real engine attached. Any single
    write to SET address (2), regardless of data, pulses the internal
    "trigger"; the DATA written selects which bit(s) actually change.
"""

from cocotb.triggers import RisingEdge

# Word addresses
GLB_HW_VERSION = 0
GLB_INTR_MASK = 1
GLB_INTR_SET = 2
GLB_INTR_STATUS = 3

# Bit positions, shared across MASK/SET/STATUS registers
BIT_SDP0, BIT_SDP1 = 0, 1
BIT_CDP0, BIT_CDP1 = 2, 3
BIT_PDP0, BIT_PDP1 = 4, 5
BIT_BDMA0, BIT_BDMA1 = 6, 7
BIT_RUBIK0, BIT_RUBIK1 = 8, 9
BIT_CDMA_DAT0, BIT_CDMA_DAT1 = 16, 17
BIT_CDMA_WT0, BIT_CDMA_WT1 = 18, 19
BIT_CACC0, BIT_CACC1 = 20, 21

_RESPONSE_TIMEOUT_CYCLES = 10


def _pack_req(addr_word, write, wdat=0, nposted=1):
    assert 0 <= addr_word < (1 << 22)
    assert 0 <= wdat < (1 << 32)
    pd = 0
    pd |= (addr_word & 0x3FFFFF)          # [21:0]  req_addr
    pd |= (wdat & 0xFFFFFFFF) << 22       # [53:22] req_wdat
    pd |= (1 if write else 0) << 54       # [54]    req_write
    pd |= (1 if nposted else 0) << 55     # [55]    req_nposted
    return pd


class GlbCsbDriver:
    """Bus-functional CSB master for the NV_NVDLA_glb DUT's csb2glb_* port."""

    def __init__(self, dut):
        self.dut = dut

    async def _do_request(self, addr_word, write, wdat=0):
        dut = self.dut
        dut.csb2glb_req_pd.value = _pack_req(addr_word, write, wdat)
        dut.csb2glb_req_pvld.value = 1
        await RisingEdge(dut.nvdla_core_clk)
        dut.csb2glb_req_pvld.value = 0
        dut.csb2glb_req_pd.value = 0

        for _ in range(_RESPONSE_TIMEOUT_CYCLES):
            await RisingEdge(dut.nvdla_core_clk)
            if int(dut.glb2csb_resp_valid.value) == 1:
                resp = int(dut.glb2csb_resp_pd.value)
                return resp & 0xFFFFFFFF
        raise TimeoutError(
            f"no CSB response within {_RESPONSE_TIMEOUT_CYCLES} cycles "
            f"(addr_word={addr_word}, write={write})"
        )

    async def write(self, addr_word, data):
        await self._do_request(addr_word, write=True, wdat=data)

    async def read(self, addr_word):
        return await self._do_request(addr_word, write=False)
