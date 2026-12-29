"""One-off: derive launch_v6.py from launch_v5.py (kept for reproducibility)."""
from pathlib import Path

HERE = Path(__file__).parent
s = (HERE / 'launch_v5.py').read_text(encoding='utf-8')


def rep(a, b):
    global s
    assert a in s, a
    s = s.replace(a, b)


a = s.index('"""')
b = s.index('"""', a + 3) + 3
s = s[:a] + '''"""Windows flasher for the Lenovo 27UD-10 firmware-v6 (HDR Auto fix, v3 colour-temp
patches returned to factory).

The 8 MiB candidate is bundled inside the single-file EXE. Supported sources:
factory firmware, dual-v1.0.1, gamma-v2, v3, v4, or v5. All converge on the same
image. Nothing is written until you type APPLY after a read-only audit.

V6 combines the shared Gamma fallback, v4 white point and v5 static panel setup.
The two v3 colour-temperature instructions (0x3ABB60, 0x293174) hold their factory
bytes again. Neither runs inside the HDR configuration routine and neither reads the
picture mode, so the v5 fix is unaffected; the factory colour-temperature RGB gain
(factory calibration when its checksum is valid) and colour-space mapping decision
apply to every picture mode as they did before v3.
"""''' + s[b:]
rep('import flash_v5 as plan', 'import flash_v6 as plan')
rep('import mst9u6_flash as flash',
    '# The shared updater modules live in the repository\'s src/ directory.\n'
    'sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))\n\n'
    'import mst9u6_flash as flash')
rep("""    chk('ct_gain_neutral_branch',
        full[0x293174 - 0x200000:0x293178 - 0x200000] == bytes.fromhex('d4e30022'))
    chk('ct_colourmap_neutral_branch',
        full[0x3ABB60 - 0x200000:0x3ABB64 - 0x200000] == bytes.fromhex('d0e03796'))""",
    """    chk('ct_gain_branch_factory',
        full[0x293174 - 0x200000:0x293178 - 0x200000] == plan.V3_FACTORY_B)
    chk('ct_colourmap_branch_factory',
        full[0x3ABB60 - 0x200000:0x3ABB64 - 0x200000] == plan.V3_FACTORY_A)""")
rep("""        plan.WRITE_V4 == (0xD1000, 0x10000, 0x1D0000)
        and plan.WRITE_V3 == (0x9D000, 0xD1000, 0x10000, 0x1D0000)
        and len(plan.WRITE_FACTORY) == 8 and len(plan.WRITE_DUAL) == 7
        and len(plan.WRITE_GAMMAV2) == 6)""",
    """        plan.WRITE_V5 == (0x10000, 0xD0000, 0x15C000, 0x1D0000)
        and len(plan.WRITE_V4) == 5 and len(plan.WRITE_V3) == 6
        and len(plan.WRITE_GAMMAV2) == 4 and len(plan.WRITE_DUAL) == 6
        and len(plan.WRITE_FACTORY) == 7)""")
rep("""    print('Unsupported source image. Expected factory, dual-v1.0.1, gamma-v2, v3, or v4.',""",
    """    print('Unsupported source image. Expected factory, dual-v1.0.1, gamma-v2, v3, v4, or v5.',""")
rep("journal = logs / f'v5-{operation}-{stamp}.jsonl'", "journal = logs / f'v6-{operation}-{stamp}.jsonl'")
rep("update=plan.V4_UPDATE)", "update=plan.V5_UPDATE)")
rep("version=f'Lenovo 27UD-10 HDR Auto Flasher {plan.VERSION}'",
    "version=f'Lenovo 27UD-10 HDR Auto Flasher v6 {plan.VERSION}'")
rep("""    print(f'Lenovo 27UD-10 HDR Auto flasher {plan.VERSION}')
    print('HDR Auto uses static panel tables and the same panel white point as Game.')
    print('Auto keeps the panel LUT. Game later reloads its own Gamma preset.')
    print('Keeps the gamma-v2, v3 and v4 patches. Supported sources: factory, dual-v1.0.1,')
    print('gamma-v2, v3, or v4.')""",
    """    print(f'Lenovo 27UD-10 HDR Auto flasher v6 ({plan.VERSION})')
    print('HDR10 Auto uses the original static panel LUTs and the Game panel white point.')
    print('The highlight curve applies to shared fallback loaders including Dolby Vision.')
    print('The two v3 colour-temperature patches are returned to factory bytes.')
    print('Supported sources: factory, dual-v1.0.1, gamma-v2, v3, v4, or v5.')""")
rep("already match the v5 update.", "already match the v6 update.")
rep("""    print('WARNING: this update erases 3 sectors from v4, 4 from v3, 6 from gamma-v2,')
    print('7 from dual-v1.0.1, or 8 from factory firmware. A failed or interrupted write')""",
    """    print('WARNING: this update erases 4 sectors from v5, 5 from v4, 6 from v3 or')
    print('dual-v1.0.1, 4 from gamma-v2, or 7 from factory firmware. A failed or')
    print('interrupted write')""")
rep("print('v5 update written and verified.", "print('v6 update written and verified.")
(HERE / 'launch_v6.py').write_text(s, encoding='utf-8')
print('wrote launch_v6.py')
