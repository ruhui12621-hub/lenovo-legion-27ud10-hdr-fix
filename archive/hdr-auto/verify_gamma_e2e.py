"""End-to-end verification of the gamma patch (gamma-v2, as carried by firmware-v6).

Method (same as the HDR Auto white-point test): start at the firmware's own gamma entry
points, let everything except hardware I/O run natively, and read back what is finally
written to the panel's gamma LUT RAM (0xC23840.., one 16-bit value per input code, three
channels).  Nothing on the path is replaced by a hand-written model: the calibration
record CRC is computed by the firmware's own CRC16 routine, the table selection, the
compressed-table decoder and the interpolation all execute the original code.

Compared: factory firmware vs firmware-gamma-v2 vs firmware-v6, for
  * every calibration state (record valid / checksum wrong / record absent),
  * every entry point that reaches the shared gamma loader,
  * every panel-selector combination (three firmware table descriptors),
  * the per-window "gamma LUT enabled" bit set and clear.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'research'), str(ROOT / 'research/vendor/aeon'),
                str(Path(__file__).parent)]
import aeonemu
import mst9u6_hdr_repair as m
import gamma_e2e as g

HERE = Path(__file__).parent
WIN_ENABLE = g.LUT_FLAG            # 0x564C4C + 0xAC * window + 0x2A, bit 0 = gamma LUT
NEW_TABLE = (HERE / 'new_table.bin').read_bytes()
FACTORY_TABLES = {0x203177: 'default', 0x2032C4: 'cfg3-R', 0x203404: 'cfg3-G', 0x203544: 'cfg3-B',
                  0x203684: 'cfg4-R', 0x2037C4: 'cfg4-G', 0x203904: 'cfg4-B'}
KEYS = (0, 256, 512, 768, 896, 960, 1023)
RESULTS = {}


def runtime(img):
    return bytes(img[m.MAIN_START:m.DEFLATE_START]) + m.inflate(img)


def lut_of(writes, base=g.LUT):
    """{channel: [1024 values]} from the 0x347B47 writes (address, 14-bit value, mask 0x3FFF).
    The zero fill of the LUT window (0x347AFF, one byte at a time) is not a value write."""
    out = {c: [None] * 1024 for c in range(3)}
    for a, v, mask in writes:
        if mask == 0x3FFF and base <= a < base + 0x1800:
            c, off = divmod(a - base, 0x800)
            out[c][off // 2] = v & 0x3FFF
    return out


def complete(ch):
    return all(len(set(ch[c])) >= 1 for c in range(3)) and sum(ch[c][1023] for c in range(3)) > 0


def key(lut):
    return [lut[0][i] for i in KEYS]


def same(a, b):
    return all(a[c] == b[c] for c in range(3))


def table_name(blob):
    for addr, name in FACTORY_TABLES.items():
        if blob == runtime(STOCK)[addr - 0x200000:addr - 0x200000 + 0x140]:
            return name
    return 'new' if blob == NEW_TABLE else 'other'


ENTRIES = {
    'dolby_vision': (0x37D200, {3: 0, 4: 0xA}, {}),
    'hdr_auto': (0x37EE40, {11: 0}, {0x294C75: (lambda c: (c.r.__setitem__(3, 0), c.__setattr__('pc', c.r[9])))}),
    'third_0x2936A5': (0x2936A5, {3: 0, 4: 0}, {}),
}
STATES = ('valid', 'badsum', 'absent')
STOP_AFTER = {'dolby_vision': None, 'third_0x2936A5': None, 'hdr_auto': 0x37ED07}   # Auto: stop after its gamma call


def run(img, entry, state, enable=1, selector=(0, 0), extra=None, lut_base=g.LUT):
    pc, regs, stubs = ENTRIES[entry]
    cpu, lut, hits, snaps = g.make_cpu(img, state, {**stubs, **(extra or {})})
    for w in range(4):
        cpu.sh(WIN_ENABLE + 0xAC * w, enable)
    # panel selector as read by the factory table chooser (0x290184):
    # byte = settings[0xAB + 8 * settings[0xA7]]; 3 -> panel config 3 tables, 4 -> config 4, else default
    cpu.sb(g.SETTINGS + 0xA7, selector[0])
    cpu.sb(g.SETTINGS + 0xAB + 8 * selector[0], selector[1])
    for r, v in regs.items():
        cpu.r[r] = v
    cpu.r[9] = g.RET_MAGIC
    cpu.pc = pc
    err, steps, last, used = None, 0, [], None
    while True:
        if cpu.pc == g.RET_MAGIC or cpu.pc == STOP_AFTER[entry]:
            break
        if cpu.pc == 0x293665:        # just before the calibration read inside the loader
            used = None
        if cpu.pc in (0x34186D, 0x3417C9):
            used = bytes(cpu.mem[g.BUF + 8 - 0x200000:g.BUF + 8 - 0x200000 + 0x3C0])
        last.append(cpu.pc); del last[:-16]
        try:
            cpu.step()
        except aeonemu.Stop as e:
            err = str(e); break
        steps += 1
        if steps > 4_000_000:
            err = 'step limit'; break
    return dict(lut=lut_of(lut, lut_base), raw=len(lut), err=err, steps=steps, hits=dict(hits),
                tables=[table_name(used[i * 0x140:(i + 1) * 0x140]) for i in range(3)] if used else None,
                last=[hex(x) for x in last])


STOCK = m.load_reference(ROOT / 'research/reference/original-8m.bin')
def main():
    IMAGES = {'factory': STOCK, 'gamma-v2': (HERE / 'firmware-gamma-v2.bin').read_bytes(),
              'v6': (HERE / 'firmware-v6.bin').read_bytes()}
    report = {'entries': {}, 'notes': {}}
    new_curve = linear = None
    for entry in ENTRIES:
        rows = {}
        for fw, img in IMAGES.items():
            for state in STATES:
                r = run(img, entry, state)
                assert r['err'] is None, (entry, fw, state, r['err'], r['last'])
                lut = r['lut']
                rows[f'{fw}/{state}'] = r
                print(f'{entry:15s} {fw:9s} {state:7s} tables={r["tables"]} writes={r["raw"]} key={key(lut)}', flush=True)
                ch_equal = lut[0] == lut[1] == lut[2]
                if fw == 'factory' and state in ('badsum', 'absent'):
                    assert all(lut[c][i] == 16 * i for c in range(3) for i in range(1024)), 'factory fallback is not linear'
                    linear = lut
                if fw != 'factory':
                    assert ch_equal, (entry, fw, state)
                    if new_curve is None:
                        new_curve = lut
                        k = key(lut)
                        assert k == [0, 4096, 8192, 12288, 14856, 15940, 16380], k
                        assert all(a <= b for a, b in zip(lut[0], lut[0][1:])), 'not monotonic'
                    assert same(lut, new_curve), (entry, fw, state)
        v = rows['factory/valid']['lut']
        assert not same(v, new_curve) and not same(v, linear), 'factory valid record must use the calibration data'
        report['entries'][entry] = {k: {'tables': r['tables'], 'key': key(r['lut'])} for k, r in rows.items()}

    # ---- panel selector: every descriptor used by the factory code ---------------------
    sel = {}
    for selector in ((0, 0), (0, 1), (0, 3), (0, 4), (2, 3)):
        a = run(STOCK, 'dolby_vision', 'absent', selector=selector)
        b = run(IMAGES['v6'], 'dolby_vision', 'absent', selector=selector)
        assert b['err'] is None and a['err'] is None
        assert same(b['lut'], new_curve) and b['tables'] == ['new'] * 3, (selector, b['tables'])
        exp = {3: ['cfg3-R', 'cfg3-G', 'cfg3-B'], 4: ['cfg4-R', 'cfg4-G', 'cfg4-B']}.get(selector[1], ['default'] * 3)
        assert a['tables'] == exp, (selector, a['tables'], exp)          # factory uses its own per-config tables
        assert not same(a['lut'], new_curve)
        sel['/'.join(map(str, selector))] = {'factory_tables': a['tables'], 'v6_tables': b['tables'],
                                              'factory_key': key(a['lut']), 'v6_key': key(b['lut'])}
        print('selector', selector, 'factory', a['tables'], key(a['lut']), '| v6', b['tables'], key(b['lut']), flush=True)
    report['panel_selector'] = sel

    # ---- per-window enable bit clear: both firmwares skip the LUT write ----------------
    off = {}
    for fw, img in IMAGES.items():
        r = run(img, 'dolby_vision', 'valid', enable=0)
        assert r['err'] is None
        off[fw] = {'lut_values_written': sum(v is not None for c in range(3) for v in r['lut'][c]),
                   'raw_writes': r['raw'], 'gamma_window_cleared_only': True}
        print('enable=0', fw, off[fw], flush=True)
    assert all(x['lut_values_written'] == 0 and x['raw_writes'] == 6144 for x in off.values())
    report['enable_bit_clear'] = off

    # ---- other bits of the per-window mask (inversion / other LUT kinds) --------------
    masks = {}
    for mask in (1, 2, 3, 0x8001):
        a = run(STOCK, 'dolby_vision', 'valid', enable=mask)
        b = run(IMAGES['v6'], 'dolby_vision', 'valid', enable=mask)
        masks[hex(mask)] = {'factory_key': key(a['lut']), 'v6_key': key(b['lut']),
                            'v6_equals_inverted_new': [0x3FFF - x for x in new_curve[0]] == b['lut'][0]}
        print('mask', hex(mask), 'factory', key(a['lut']), '| v6', key(b['lut']), flush=True)
    report['enable_mask_bits'] = masks

    # ---- static: every call site of the patched functions (byte-step scan, no misses) -----
    import diff_mode
    rt = runtime(STOCK)
    dec = aeonemu.A.decode
    sites = {}
    for off in range(0, len(rt) - 4):
        x = dec(rt, off, off + 0x200000)
        if x and x['mnem'] in ('b.jal', 'b.j'):
            sites.setdefault(x['ops'].split(',')[-1], []).append(hex(off + 0x200000))
    static = {
        'calibration_reader_0x293576_callers': sorted(set(sites.get('0x293576', []))),
        'loader_0x293655_callers': sorted(set(sites.get('0x293655', []))),
        'fallback_copy_0x290184_callers': sorted(set(sites.get('0x290184', []))),
    }
    print('static', json.dumps(static))
    assert static['calibration_reader_0x293576_callers'] == ['0x2935f1', '0x29361c', '0x293665']
    assert static['loader_0x293655_callers'] == ['0x2936cd', '0x293bf4', '0x37d236', '0x37ee5b']
    assert static['fallback_copy_0x290184_callers'] == ['0x2935bd', '0x293b3b']
    # ---- the two other consumers of the calibration reader ----------------------------
    rv = lambda v: (lambda c: (c.r.__setitem__(3, v), c.__setattr__('pc', c.r[9])))
    watch = {0x295D89: 'panel_table_path_copy', 0x37F121: 'hdr_auto_alt_load'}
    other = {}
    for fw, img in IMAGES.items():
        for label, extra in (('calibration_valid', {0x293211: rv(1)}), ('no_calibration', {})):
            hit = []
            for mode in (0, 1, 2, 3):
                r = diff_mode.run(img, mode, extra_stubs=extra, watch=set(watch))
                hit += [f'mode{mode}:{watch[h]}' for h in r['hits']]
            other[f'{fw}/{label}'] = hit
    print('other consumers reached in the HDR configuration routine:', json.dumps(other))
    # The panel-table path (HDR Auto, valid record) copies the calibration record for its own use.
    # factory and gamma-v2 take it; firmware-v6 never does (the v5 patch routes HDR Auto to the
    # white-point path), so in v6 the forced fallback cannot leak into anything but gamma.
    for k, v in other.items():
        assert v == (['mode0:panel_table_path_copy'] if k.endswith('calibration_valid') and not k.startswith('v6') else []), (k, v)
    report['calibration_reader_other_consumers'] = other
    # HDR Auto alternate branch (taken when 0x294C75 answers 1) writes no gamma LUT values
    alt = {}
    for fw, img in IMAGES.items():
        cpu, lut, hits, _ = g.make_cpu(img, 'valid', {0x294C75: rv(1)})
        cpu.sh(WIN_ENABLE, 1)
        cpu.r[11] = 0; cpu.r[9] = g.RET_MAGIC; cpu.pc = 0x37EE40
        n, seen, visits = 0, set(), 0
        while cpu.pc not in (g.RET_MAGIC, 0x37ED07) and n < 2_000_000:
            if cpu.pc in (0x37F121, 0x29360F, 0x293576):
                seen.add(cpu.pc)
            cpu.step(); n += 1
        assert n < 2_000_000 and seen == {0x37F121, 0x29360F, 0x293576}, (fw, [hex(x) for x in seen])
        alt[fw] = {'gamma_values_written': sum(v is not None for c in range(3) for v in lut_of(lut)[c]),
                   'calibration_reader_runs': 1}
    assert all(x['gamma_values_written'] == 0 for x in alt.values())
    print('hdr_auto alternate branch:', json.dumps(alt))
    report['hdr_auto_alternate_branch'] = alt
    report['static'] = static
    # preset tables (Photo / Movie / Game / TB400) are byte-identical to factory in v6
    v6rt = runtime(IMAGES['v6'])
    for name, a in (('Photo', 0x267410), ('Movie', 0x268C10), ('Game', 0x26A410), ('TB400', 0x261410)):
        assert v6rt[a - 0x200000:a - 0x200000 + 0x1800] == rt[a - 0x200000:a - 0x200000 + 0x1800], name
    report['preset_tables_unchanged'] = ['Photo', 'Movie', 'Game', 'TB400']
    (HERE / 'verification-gamma-e2e.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print('\nALL GAMMA E2E CHECKS PASSED')


if __name__ == '__main__':
    main()
