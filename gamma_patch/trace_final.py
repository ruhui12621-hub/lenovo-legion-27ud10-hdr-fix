"""最终端到端验证：让 0x29532c 完整执行，浮点函数真正运行，
跑完后读 0x26D290 面板色域表的白点值，对比 v3/v4、HDR Auto/Game。"""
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

    # memcpy 真正实现
    def hook_memcpy(c):
        dst, src, n = c.r[3], c.r[4], c.r[5]
        for i in range(n):
            cpu.sb(dst+i, cpu.lb(src+i))
        c.pc = c.r[9]

    # 只 stub 外部 I/O / 校准读取；浮点函数(0x3e91d2/0x3e9ee8/0x3ea0af等)真正执行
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
        0x38A5BA: return_value(0),
        0x3E78BC: hook_memcpy,
    }
    cpu.stubs.update(stubs)

    cpu.r[1] = STACK
    cpu.r[3] = 1
    cpu.r[9] = RET_MAGIC
    cpu.pc = 0x29532C
    steps = 0
    for _ in range(200000):
        if cpu.pc == RET_MAGIC or cpu.pc == 0x37D2F2:
            break
        cpu.step()
        steps += 1
    # 读 0x26D290 最终值
    wp_off = 0x26D290 - 0x200000
    raw = bytes(cpu.lb(0x26D290 + i) for i in range(33))
    wx = struct.unpack_from('<f', raw, 0x19)[0]
    wy = struct.unpack_from('<f', raw, 0x1d)[0]
    return steps, hex(cpu.pc), wx, wy, raw.hex(' ')

for name, img in [('v3', Path('firmware-v3.bin').read_bytes()), ('v4', Path('firmware-v4.bin').read_bytes())]:
    for mode, mn in [(0,'HDR Auto'),(3,'HDR Game')]:
        steps, pc, wx, wy, raw = run(img, mode)
        print(f'{name} {mn}: steps={steps}, pc={pc}, 0x26D290白点=({wx:.5f},{wy:.5f})')
    print()
