"""端到端追踪：HDR Auto vs Game 下，0x3A98D4 写入 0x26D290 面板色域表的白点值。

驱动 0x29532c（色温配置主函数），r3=1（跳过前置分支）。
捕获 0x3A98D4 的参数，解析白点 xy，对比 v3/v4、HDR Auto/Game。
"""
import sys, struct
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT/'src'), str(ROOT/'research'), str(ROOT/'research/vendor/aeon')]
import mst9u6_hdr_repair as m
import runtime_fixtures as fw
from runtime_fixtures import CPU, SETTINGS, STACK, FLASH_BASE, RET_MAGIC, return_value

def runtime(img): return bytes(img[m.MAIN_START:m.DEFLATE_START]) + m.inflate(img)

def return_double(c, value):
    lo, hi = struct.unpack('<II', struct.pack('<d', value))
    c.r[3], c.r[4] = lo, hi
    c.pc = c.r[9]

def run(img_bytes, mode):
    fw.IMAGE = runtime(img_bytes)
    cpu = CPU(fw.IMAGE, base=FLASH_BASE, size=0x380000)
    cpu.stubs.clear()
    cpu.sw(0x228848, SETTINGS)
    cpu.sb(SETTINGS + 0x9D, mode)
    cpu.sh(0x48ADC0, 1)

    # 捕获 0x3A98D4 写入 0x26D290 的参数
    captures = {'wp_writes': []}

    def hook_3a98d4(c):
        # 参数 r5,r6,r7,r8 + 栈上 0x74..0xa8 (float 对)
        # 白点 x 在栈 0x10/0x14 (第5个参数对)，白点 y 在 0x18/0x1c
        # 记录关键 float 对
        pairs = {}
        for off, name in [(0x74,'p1'),(0x7c,'p2'),(0x84,'p3'),(0x8c,'p4'),
                          (0x94,'p5'),(0x9c,'p6'),(0xa4,'p7')]:
            lo = cpu.lw(STACK - 0x820 + off)  # 栈帧位置需校准，这里先记录 r5-r8
        captures['wp_writes'].append((c.r[5], c.r[6], c.r[7], c.r[8]))
        c.pc = c.r[9]

    def hook_3a8851(c):
        # RGB gain 写，r3 指向 3 字节表
        if c.r[3]:
            captures['rgb_gain'] = (cpu.lb(c.r[3]), cpu.lb(c.r[3]+1), cpu.lb(c.r[3]+2))
        c.pc = c.r[9]

    def hook_37be5e(c):
        captures['wp_src'] = c.r[4]  # 源表地址
        c.pc = c.r[9]

    # 通用 stub：让函数直接返回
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
        0x3E78BC: return_value(0),
        0x3A98D4: hook_3a98d4,
        0x3A8851: hook_3a8851,
        0x37BE5E: hook_37be5e,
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
    captures['final_pc'] = hex(cpu.pc)
    return captures

for name, img in [('v3', Path('firmware-v3.bin').read_bytes()), ('v4', Path('firmware-v4.bin').read_bytes())]:
    for mode, mn in [(0,'HDR Auto'),(3,'HDR Game')]:
        cap = run(img, mode)
        print(f'{name} {mn}: pc={cap["final_pc"]}, 0x3A98D4调用次数={len(cap["wp_writes"])}, '
              f'0x37be5e源表={cap.get("wp_src")}, RGB gain={cap.get("rgb_gain")}')
    print()
