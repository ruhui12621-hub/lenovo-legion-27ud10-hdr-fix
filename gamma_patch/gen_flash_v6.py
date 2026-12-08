"""Compute every fingerprint of flash_v6.py from the real images (no hand-copied hashes).

Write orders are derived from the images themselves: the sectors that differ between
each supported source and firmware-v6.
"""
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"), "."]
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import mst9u6_flash as flash

HERE = Path(__file__).parent
SECTOR = flash.SECTOR

v6 = (HERE / 'firmware-v6.bin').read_bytes()
factory = (REPO / 'research/reference/original-8m.bin').read_bytes()
assert repair.sha(factory) == repair.BASE_SHA
sources = {
    'FACTORY': factory, 'DUAL': dual.build_from_stock(factory),
    'GAMMAV2': (HERE / 'firmware-gamma-v2.bin').read_bytes(),
    'V3': (HERE / 'firmware-v3.bin').read_bytes(), 'V4': (HERE / 'firmware-v4.bin').read_bytes(),
    'V5': (HERE / 'firmware-v5.bin').read_bytes(),
}
P = flash.PREFIX_SIZE
WRITE = {}
for name, img in sources.items():
    assert len(img) == repair.SIZE
    WRITE[name] = tuple(a for a in range(0, P, SECTOR) if img[a:a + SECTOR] != v6[a:a + SECTOR])
    print(f'{name:8s} -> v6: {[hex(a) for a in WRITE[name]]}')
AUDIT = tuple(sorted(set(flash.READ_SECTORS)
                     | {a + d for ws in WRITE.values() for a in set(ws) for d in (-SECTOR, 0, SECTOR)}))


def audit_sha(image):
    return repair.sha(b''.join(image[a:a + SECTOR] for a in AUDIT))


out = []
out.append('"""Flash plans for firmware-v6 (v5 with the two v3 colour-temperature patches\n')
out.append('returned to factory bytes).\n\n')
out.append('Six supported source baselines converge on one 8 MiB image.  All fingerprints are\n')
out.append('computed from the real images by gen_flash_v6.py; write orders are the sectors\n')
out.append('that actually differ between each source and the candidate.\n\n')
for name, ws in WRITE.items():
    out.append(f'* installed {name.lower():8s} -> {len(ws)} rewritten sector(s)\n')
out.append('\n"""\n\n')
out.append('from dataclasses import replace\nfrom pathlib import Path\nimport sys\n\n')
out.append('import mst9u6_flash as flash\nimport mst9u6_hdr_repair as repair\nimport mst9u6_hdr_dimming_auto as dual\n\n\n')
out.append("VERSION = '6.0.0'\n\n")
out.append(f"TARGET_SHA = '{repair.sha(v6)}'\nTARGET_PREFIX_SHA = '{repair.sha(v6[:P])}'\nTARGET_AUDIT_SHA = '{audit_sha(v6)}'\n\n")
for name, img in sources.items():
    out.append(f"{name}_SHA = '{repair.sha(img)}'\n{name}_PREFIX_SHA = '{repair.sha(img[:P])}'\n{name}_AUDIT_SHA = '{audit_sha(img)}'\n")
out.append('\nSECTOR = flash.SECTOR\n\n')
for name, ws in WRITE.items():
    out.append(f"WRITE_{name} = {ws!r}\n")
out.append(f"AUDIT_SECTORS = {AUDIT!r}\n\n")
out.append("FIRMWARE_NAME = 'firmware-v6.bin'\nV5_CALL_BYTES = bytes.fromhex('e4 00 fb dc')   # jal 0x29D4BC\n"
           "V3_FACTORY_A = bytes.fromhex('d0 e0 3b d6')        # 0x3ABB60, factory\n"
           "V3_FACTORY_B = bytes.fromhex('d4 e3 00 f2')        # 0x293174, factory\n"
           "TABLE_NAME = 'new_table.bin'\n")
out.append("TABLE_OFFSETS = (0x431F7, 0x43344, 0x43484, 0x435C4, 0x43704, 0x43844, 0x43984)\n\n\n")
out.append('''def resource(name):
    base = getattr(sys, '_MEIPASS', None)
    return (Path(base) if base else Path(__file__).resolve().parent) / name


def load_candidate():
    image = resource(FIRMWARE_NAME).read_bytes()
    repair.require(len(image) == repair.SIZE, 'Bundled firmware has the wrong size.')
    repair.require(repair.sha(image) == TARGET_SHA,
                   'Bundled firmware failed its SHA-256 integrity check.')
    repair.validate_known_checksums(image)
    return image


def audit_sha(image):
    return repair.sha(b''.join(image[a:a + SECTOR] for a in AUDIT_SECTORS))


def _build(image, source_prefix_sha, write_order):
    repair.require(len(image) in (flash.PREFIX_SIZE, repair.SIZE),
                   'The image must be a full 8 MiB dump or a 0x1D2000 Flash prefix.')
    repair.require(repair.sha(image[:flash.PREFIX_SIZE]) == source_prefix_sha,
                   'The live firmware does not match this upgrade path.')
    repair.validate_known_checksums(image)
    candidate = load_candidate()[:len(image)]
    changed = [a for a in range(0, len(image), SECTOR)
               if image[a:a + SECTOR] != candidate[a:a + SECTOR]]
    repair.require(all(a in write_order for a in changed),
                   'The candidate would modify a sector outside this plan.')
    expected = (TARGET_PREFIX_SHA if len(image) == flash.PREFIX_SIZE else TARGET_SHA)
    repair.require(repair.sha(candidate) == expected,
                   'The bundled candidate fingerprint does not match this input length.')
    return candidate
''')
for name in WRITE:
    out.append(f"\n\ndef build_from_{name.lower()}(image):\n    return _build(image, {name}_PREFIX_SHA, WRITE_{name})\n")
out.append('''

FACTORY_UPDATE = flash.FlashUpdate(
    name='v6-from-factory', source_sha=repair.BASE_SHA, target_sha=TARGET_SHA,
    source_prefix_sha=flash.ORIGINAL_PREFIX_SHA, target_prefix_sha=TARGET_PREFIX_SHA,
    source_audit_sha=FACTORY_AUDIT_SHA, target_audit_sha=TARGET_AUDIT_SHA,
    write_order=WRITE_FACTORY, audit_sectors=AUDIT_SECTORS, build=build_from_factory,
    audit_mismatch=('Live Flash matches neither the factory firmware, the installed '
                    'dual-patch, the gamma-v2, v3, v4 or v5 updates, nor the v6 candidate.'),
)
''')
for name in ('DUAL', 'GAMMAV2', 'V3', 'V4', 'V5'):
    out.append(f'''
{name}_UPDATE = replace(
    FACTORY_UPDATE, name='v6-from-{name.lower()}',
    source_sha={name}_SHA, source_prefix_sha={name}_PREFIX_SHA,
    source_audit_sha={name}_AUDIT_SHA, write_order=WRITE_{name}, build=build_from_{name.lower()},
)
''')
out.append('''
# Primary plan is the v5 path (current install); alternates cover the others.
V6_UPDATE = replace(FACTORY_UPDATE, name='v6',
                    alternates=(V5_UPDATE, V4_UPDATE, V3_UPDATE, GAMMAV2_UPDATE, DUAL_UPDATE))

PLANS = (FACTORY_UPDATE, DUAL_UPDATE, GAMMAV2_UPDATE, V3_UPDATE, V4_UPDATE, V5_UPDATE)
''')
(HERE / 'flash_v6.py').write_text(''.join(out), encoding='utf-8')

# every source must rebuild the bundled candidate, changing only its own write order
import flash_v6 as f6
for item in f6.PLANS:
    img = sources[item.name.split('-')[-1].upper()]
    cand = item.build(img)
    changed = sorted(a for a in range(0, len(img), SECTOR) if img[a:a + SECTOR] != cand[a:a + SECTOR])
    print(f'{item.name:15s} rebuilt ok={cand == v6}  changed sectors {[hex(a) for a in changed]}  <= plan {all(a in item.write_order for a in changed)}')
print('audit sectors', len(f6.AUDIT_SECTORS))
