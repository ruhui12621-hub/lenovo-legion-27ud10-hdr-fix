"""Read the live monitor flash prefix via AMD ADL ISP and identify which
firmware version is installed (stock / dimming-only / dual-patch)."""
import sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))
import mst9u6_hdr_repair as repair
import mst9u6_flash as flash
import mst9u6_hdr_dimming_auto as dual

out = Path(r"./live_prefix.bin")

link = flash.FlashIsp(dual.DUAL_UPDATE)
try:
    edid = link.edid()
    print("EDID OK:", edid[:12].hex())
    link.enter_isp()
    try:
        time.sleep(0.25)
        ids = [link.jedec(), link.jedec()]
        print("JEDEC:", [x.hex() for x in ids])
        data = flash.read_prefix(link, "live", lambda *a, **k: None)
    finally:
        link.exit_isp()
finally:
    link.close()

out.write_bytes(data)
digest = repair.sha(data)
print("prefix sha256:", digest)
candidates = {
    "stock (factory)": flash.ORIGINAL_PREFIX_SHA,
    "dimming-only": flash.CANDIDATE_PREFIX_SHA,
    "dual-patch (current release)": dual.TARGET_PREFIX_SHA,
}
for name, want in candidates.items():
    if digest == want:
        print("MATCH:", name)
        break
else:
    print("MATCH: none - unknown firmware installed")
