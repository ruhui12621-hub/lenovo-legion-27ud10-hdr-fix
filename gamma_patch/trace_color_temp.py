"""Trace the colour-temperature decision path in the colour-space mapping
function 0x3AB62C, for HDR Auto vs HDR Game, to confirm exactly where the
warm white-point (NativeWhitePoint) branch is taken.

Read-only. Uses the AEON emulator with stubs to intercept the decision at
0x3ABB60 (bnei -> 0x3AC2DA warm / fall-through -> 0x3AC252 unit matrix).

Decision code:
  0x3ABB51: addi r7, r15, -0x790c
  0x3ABB55: lbz  r6, 0xa3(r7)      ; master switch
  0x3ABB59: beqi r6, 0, 0x3abb64
  0x3ABB5C: lbz  r7, 0xa4(r7)      ; warm-white switch
  0x3ABB60: bnei r7, 0, 0x3ac2da   ; -> NativeWhitePoint (warm)
  ...
  0x3ABB9C: beqi r6, 0, 0x3abba7
  0x3ABB9F: lbz  r7, 0xa5(r7)      ; neutral/unit switch
  0x3ABBA3: bnei r7, 0, 0x3ac252   ; -> CSDisabled (unit matrix / neutral)
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GP = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'),
                str(ROOT / 'research/vendor/aeon')]

import mst9u6_hdr_repair as m
import runtime_fixtures as fw
from aeonemu import CPU

orig = m.load_reference(ROOT / 'research/reference/original-8m.bin')
fw.IMAGE = bytes(orig[m.MAIN_START:m.DEFLATE_START]) + m.inflate(orig)


def probe(desc, preset):
    """Call 0x3AB62C for a given preset and record the colour-temp decision."""
    cpu = CPU(fw.IMAGE, base=0x200000, size=0x380000)
    cpu.stubs.clear()

    # --- intercept the decision points ---
    rec = {'warm_taken': False, 'neutral_taken': False,
           'a3': None, 'a4': None, 'a5': None, 'r15': None, 'r14': None,
           'r13': None}

    def decision_warm(c):
        # at 0x3ABB60, r7 holds the a4 switch value (already loaded), r15 holds r14*32
        rec['warm_taken'] = True
        rec['a4'] = c.r[7]
        rec['r15'] = c.r[15]
        # jump to NativeWhitePoint target to continue faithfully
        c.pc = 0x3AC2DA

    def decision_neutral(c):
        rec['neutral_taken'] = True
        rec['a5'] = c.r[7]
        c.pc = 0x3AC252

    def master_a3(c):
        # 0x3ABB55 loads r6 = [cfg+0xa3]; intercept after load via 0x3ABB59? simpler: read later
        pass

    # We intercept at the branch instructions themselves.
    cpu.stubs[0x3ABB60] = decision_warm
    cpu.stubs[0x3ABBA3] = decision_neutral

    # Also stub the eventual matrix-apply / return paths so the call returns.
    def ret(c):
        c.pc = c.r[9]
    for a in (0x3AC2DA, 0x3AC252):
        # these are labels, not calls; we only care whether branch was taken,
        # so we can just return from them.
        cpu.stubs[a] = ret

    # --- set up the call 0x3AB62C(r3=colour_idx, r4=space_type, r5=ptr) ---
    # Choose r3 (colour index) and r4 (space type). We try the values the
    # firmware's own callers use: r4 in {0x7,0xc,0xd} and r3 = 0.
    for r3, r4 in ((0, 0x7), (0, 0xc), (0, 0xd), (0, 1), (0, 0)):
        rec2 = {'r3': r3, 'r4': r4}
        cpu2 = CPU(fw.IMAGE, base=0x200000, size=0x380000)
        cpu2.stubs.clear()
        res = {'warm': False, 'neutral': False}
        def w(c):
            res['warm'] = True; c.pc = c.r[9]
        def n(c):
            res['neutral'] = True; c.pc = c.r[9]
        cpu2.stubs[0x3ABB60] = w
        cpu2.stubs[0x3ABBA3] = n
        for a in (0x3AC2DA, 0x3AC252):
            cpu2.stubs[a] = ret
        cpu2.r[3] = r3
        cpu2.r[4] = r4
        cpu2.r[5] = 0x57F000
        cpu2.call(0x3AB62C, 0, r3, r4, 0x57F000, sp=0x57FE00, limit=60000)
        rec2['result'] = ('warm' if res['warm'] else 'neutral' if res['neutral'] else 'none')
        print(f'    r3={r3} r4={r4:#x}: -> {rec2["result"]}')

    return rec


print('=' * 72)
print('Colour-temperature decision trace (function 0x3AB62C)')
print('=' * 72)
print('Note: the decision depends on RAM switches a3/a4/a5 and r14 (=r3 idx).')
print('Running the raw entry directly gives the branch for given args:')
print()
probe('raw', 0)
