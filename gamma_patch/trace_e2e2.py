"""端到端追踪 v2：捕获 0x37be5e 读白点表时 memcpy 的源表地址(r4)。

在 0x37be5e 内部的 0x3e78bc(memcpy) 调用点 hook，记录 r4=源表地址。
区分 HDR Auto(mode0) vs Game(mode3) 读 0x25D138 还是 0x25D15E。
"""
import sys, struct
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'research'), str(ROOT/'research/vendor/aeon')]
import mst9u6_hdr_repair as m
import runtime_fixtures as fw
from runtime_fixtures import CPU, SETTINGS, STACK, FLASH_BASE, RET_MAGIC, return_value

def runtime(img): return bytes(img[m.MAIN_START:m.DEFLATE_START]) + m.inflate(img)

def run(img_bytes, mode):
    fw.IMAGE = runtime(img_bytes)
    cpu = CPU(fw.IMAGE, base=FLASH_BASE, size=0x380000)
    cpu.stubs.clear()
    cpu.sw(0x228848, SETTINGS)
    cpu.sb(SETTINGS + 0x9D, mode)
    cpu.sh(0x48ADC0, 1)

    rec = {'memcpy_srcs': [], 'memcpy_dsts': []}

    # hook 0x3e78bc (memcpy): r3=dst, r4=src, r5=len
    def hook_memcpy(c):
        if c.r[5] == 0x26:  # 38 字节 = 色域表白点
            rec['memcpy_srcs'].append(c.r[4])
            rec['memcpy_dsts'].append(c.r[3])
        # 真正执行 memcpy（或直接拷贝）
        dst, src, n = c.r[3], c.r[4], c.r[5]
        for i in range(n):
            cpu.sb(dst+i, cpu.lb(src+i))
        c.pc = c.r[9]

    stubs = {
        0x34F340: return_value(0),
        0x294A65: return_value(0),
        0x3805AF: return_value(128),
        0x296074: return_value(1),
        0x3A8514: return_value(0),
        0x347C74: return_value(0),
        0x350ECA: return_value(0),
        0x3AAECA: return_value(0),
        0x29067E: return_value(0),
        0x29300D: return_value(0),
        0x2900F4: return_value(0),
        0x293211: return_value(0),
        0x293147: return_value(0),
        0x3A745B: return_value(0),
        0x3E9EE8: return_value(0),
        0x3E91D2: return_value(0),
        0x38A5BA: return_value(0),
        0x3E78BC: hook_memcpy,
        0x3A98D4: return_value(0),
        0x3A8851: return_value(0),
    }
    cpu.stubs.update(stubs)

    cpu.r[1] = STACK
    cpu.r[3] = 1
    cpu.r[9] = RET_MAGIC
    cpu.pc = 0x29532C
    for _ in range(100000):
        if cpu.pc == RET_MAGIC or cpu.pc == 0x37D2F2:
            break
        cpu.step()
    rec['final_pc'] = hex(cpu.pc)
    return rec

for name, img in [('v3', Path('firmware-v3.bin').read_bytes()), ('v4', Path('firmware-v4.bin').read_bytes())]:
    for mode, mn in [(0,'HDR Auto'),(3,'HDR Game')]:
        rec = run(img, mode)
        srcs = [hex(s) for s in rec['memcpy_srcs']]
        print(f'{name} {mn}: pc={rec["final_pc"]}, memcpy(0x26)源表={srcs}')
    print()
