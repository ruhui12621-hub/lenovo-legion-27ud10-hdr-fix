"""Compute every fingerprint of flash_v5.py from the real images (no hand-copied hashes)."""
import sys
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "src"), str(REPO / "research"), "."]
import mst9u6_hdr_repair as repair
import mst9u6_hdr_dimming_auto as dual
import mst9u6_flash as flash

HERE = Path(__file__).parent
SECTOR = flash.SECTOR
WRITE = {
    'FACTORY': (0x145000, 0x43000, 0xD0000, 0xD1000, 0x15C000, 0x9D000, 0x10000, 0x1D0000),
    'DUAL': (0x43000, 0xD0000, 0xD1000, 0x15C000, 0x9D000, 0x10000, 0x1D0000),
    'GAMMAV2': (0xD0000, 0xD1000, 0x15C000, 0x9D000, 0x10000, 0x1D0000),
    'V3': (0x9D000, 0xD1000, 0x10000, 0x1D0000),
    'V4': (0xD1000, 0x10000, 0x1D0000),
}
AUDIT = tuple(sorted(set(flash.READ_SECTORS) | {a + d for ws in WRITE.values() for a in set(ws) for d in (-SECTOR, 0, SECTOR)}))


def audit_sha(image):
    return repair.sha(b''.join(image[a:a + SECTOR] for a in AUDIT))


v5 = (HERE / 'firmware-v5.bin').read_bytes()
factory = (REPO / 'research/reference/original-8m.bin').read_bytes()
assert repair.sha(factory) == repair.BASE_SHA
sources = {
    'FACTORY': factory, 'DUAL': dual.build_from_stock(factory),
    'GAMMAV2': (HERE / 'firmware-gamma-v2.bin').read_bytes(),
    'V3': (HERE / 'firmware-v3.bin').read_bytes(), 'V4': (HERE / 'firmware-v4.bin').read_bytes(),
}
P = flash.PREFIX_SIZE
out = []
out.append('"""Flash plans for firmware-v5 (v4 + HDR Auto forced down the HDR Game colour path).\n')
out.append('\nFive supported source baselines converge on one 8 MiB image.  All fingerprints are\n')
out.append('computed from the real images by gen_flash_v5.py.\n\n')
for name, ws in WRITE.items():
    out.append(f'* installed {name.lower():8s} -> {len(ws)} rewritten sector(s)\n')
out.append('\nThe call retarget sits inside the DEFLATE stream (sector 0xD1000).\n"""\n\n')
out.append('from dataclasses import replace\nfrom pathlib import Path\nimport sys\n\n')
out.append('import mst9u6_flash as flash\nimport mst9u6_hdr_repair as repair\nimport mst9u6_hdr_dimming_auto as dual\n\n\n')
out.append("VERSION = '5.0.0'\n\n")
out.append(f"TARGET_SHA = '{repair.sha(v5)}'\nTARGET_PREFIX_SHA = '{repair.sha(v5[:P])}'\nTARGET_AUDIT_SHA = '{audit_sha(v5)}'\n\n")
for name, img in sources.items():
    full = repair.sha(img) if len(img) == repair.SIZE else None
    pre = repair.sha(img[:P])
    out.append(f"{name}_SHA = '{full}'\n{name}_PREFIX_SHA = '{pre}'\n{name}_AUDIT_SHA = '{audit_sha(img)}'\n")
out.append('\nSECTOR = flash.SECTOR\n\n')
for name, ws in WRITE.items():
    out.append(f"WRITE_{name} = {ws!r}\n")
out.append(f"AUDIT_SECTORS = {AUDIT!r}\n\n")
out.append("FIRMWARE_NAME = 'firmware-v5.bin'\nV5_CALL_BYTES = bytes.fromhex('e4 00 fb dc')   # jal 0x29D4BC\nTABLE_NAME = 'new_table.bin'\n")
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


def build_from_factory(image):
    return _build(image, flash.ORIGINAL_PREFIX_SHA, WRITE_FACTORY)


def build_from_dual(image):
    return _build(image, dual.TARGET_PREFIX_SHA, WRITE_DUAL)


def build_from_gammav2(image):
    return _build(image, GAMMAV2_PREFIX_SHA, WRITE_GAMMAV2)


def build_from_v3(image):
    return _build(image, V3_PREFIX_SHA, WRITE_V3)


def build_from_v4(image):
    return _build(image, V4_PREFIX_SHA, WRITE_V4)


FACTORY_UPDATE = flash.FlashUpdate(
    name='v5-from-factory', source_sha=repair.BASE_SHA, target_sha=TARGET_SHA,
    source_prefix_sha=flash.ORIGINAL_PREFIX_SHA, target_prefix_sha=TARGET_PREFIX_SHA,
    source_audit_sha=FACTORY_AUDIT_SHA, target_audit_sha=TARGET_AUDIT_SHA,
    write_order=WRITE_FACTORY, audit_sectors=AUDIT_SECTORS, build=build_from_factory,
    audit_mismatch=('Live Flash matches neither the factory firmware, the installed '
                    'dual-patch, the gamma-v2, v3 or v4 updates, nor the v5 candidate.'),
)

DUAL_UPDATE = replace(
    FACTORY_UPDATE, name='v5-from-dual',
    source_sha=dual.TARGET_SHA, source_prefix_sha=dual.TARGET_PREFIX_SHA,
    source_audit_sha=DUAL_AUDIT_SHA, write_order=WRITE_DUAL, build=build_from_dual,
)

GAMMAV2_UPDATE = replace(
    FACTORY_UPDATE, name='v5-from-gammav2',
    source_sha=GAMMAV2_SHA, source_prefix_sha=GAMMAV2_PREFIX_SHA,
    source_audit_sha=GAMMAV2_AUDIT_SHA, write_order=WRITE_GAMMAV2,
    build=build_from_gammav2,
)

V3_UPDATE = replace(
    FACTORY_UPDATE, name='v5-from-v3',
    source_sha=V3_SHA, source_prefix_sha=V3_PREFIX_SHA,
    source_audit_sha=V3_AUDIT_SHA, write_order=WRITE_V3, build=build_from_v3,
)

V4_UPDATE = replace(
    FACTORY_UPDATE, name='v5-from-v4',
    source_sha=V4_SHA, source_prefix_sha=V4_PREFIX_SHA,
    source_audit_sha=V4_AUDIT_SHA, write_order=WRITE_V4, build=build_from_v4,
)

# Primary plan is the v4 path (current install); alternates cover the others.
V5_UPDATE = replace(FACTORY_UPDATE, name='v5',
                    alternates=(V4_UPDATE, V3_UPDATE, GAMMAV2_UPDATE, DUAL_UPDATE))

PLANS = (FACTORY_UPDATE, DUAL_UPDATE, GAMMAV2_UPDATE, V3_UPDATE, V4_UPDATE)
''')
(HERE / 'flash_v5.py').write_text(''.join(out), encoding='utf-8')

# every source must rebuild the bundled candidate, changing only its own write order
import flash_v5 as f5
for item in f5.PLANS:
    img = sources[item.name.split('-')[-1].upper()]
    cand = item.build(img)
    changed = sorted(a for a in range(0, len(img), SECTOR) if img[a:a+SECTOR] != cand[a:a+SECTOR])
    print(f'{item.name:15s} rebuilt ok={cand == v5}  changed sectors {[hex(a) for a in changed]}  <= plan {all(a in item.write_order for a in changed)}')
print('audit sectors', len(f5.AUDIT_SECTORS))
