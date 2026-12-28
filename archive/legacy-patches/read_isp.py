"""Read the live monitor flash prefix via MStar ISP and identify which
firmware version is installed (stock / dimming-only / dual-patch)."""
import argparse
import sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
import isp_route
import mst9u6_hdr_repair as repair
import mst9u6_flash as flash
import mst9u6_hdr_dimming_auto as dual

out = Path(r"./live_prefix.bin")

parser = argparse.ArgumentParser(description=__doc__)
isp_route.add_arguments(parser)
route = isp_route.select(parser.parse_args())
with route.protect(), route.factory() as transport:
    link = flash.FlashIsp(transport, dual.DUAL_UPDATE)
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

out.write_bytes(data)
digest = repair.sha(data)
print("prefix sha256:", digest)
candidates = {
    "stock (factory)": flash.ORIGINAL_PREFIX_SHA,
    "dimming-only": flash.CANDIDATE_PREFIX_SHA,
    "dual-patch (v1.0.1)": dual.TARGET_PREFIX_SHA,
}
for name, want in candidates.items():
    if digest == want:
        print("MATCH:", name)
        break
else:
    print("MATCH: none - unknown firmware installed")
