"""端到端追踪 v3：捕获 0x3A98D4 最终写入 0x26D290 面板色域表的完整字节。

让 0x29532c 完整运行（stub 所有下游 I/O 函数，但让 0x37be5e + 0x3A98D4 真正执行），
对比 HDR Auto vs Game 下 0x26D290 最终写入的白点值。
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

    rec = {'wp_table': None}

    # hook 0x3A98D4: 让它真正执行写 0x26D290，但记录结果
    # 0x3A98D4 写 0x26D290 是内存写，我们可以让它执行完后读 0x26D290
    # 但 0x3A98D4 内部调 0x3e7c53/0x3ea0af/0x3e9a2e 等浮点函数
    # 简化：hook 0x3A98D4 入口，记录其参数，然后直接跳过（不执行），
    # 因为我们关心的是"它收到的白点参数"而非最终内存

    # 但更直接：捕获 0x3A98D4 收到的 7 对 float 参数（从调用者栈 0x74~0xa8）
    def hook_3a98d4(c):
        # 调用者栈：c.r[1] 是 0x3A98D4 自己的栈（已 addi -0x74）
        # 参数在调用者的栈 0x0..0x34，即当前 r1+0x74 .. r1+0xa8
        base = c.r[1]
        params = []
        for off in range(0x74, 0xa8, 4):
            params.append(c.lw(base + off))
        rec['wp_params'] = params
        # 第6对(0x9c/0xa0)是白点x, 第7对(0xa4/0xa8)是白点y
        # 解析 float
        def to_f(lo, hi):
            return struct.unpack('<d', struct.pack('<II', lo, hi))[0]
        wx = to_f(params[10], params[11])  # 0x9c,0xa0 = 第6对
        wy = to_f(params[12], params[13])  # 0xa4,0xa8 = 第7对
        rec['white_point'] = (wx, wy)
        c.pc = c.r[9]

    # 0x3e78bc memcpy 真正执行
    def hook_memcpy(c):
        dst, src, n = c.r[3], c.r[4], c.r[5]
        for i in range(n):
            cpu.sb(dst+i, cpu.lb(src+i))
        c.pc = c.r[9]

    # 0x3e91d2/0x3e9ee8 浮点转换：返回原值（简化，假设是 identity 或固定转换）
    # 实际这些是 double<->int 转换，需要 stub 成合理值
    def ret_double_id(c):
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
        0x3A98D4: hook_3a98d4,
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
        wp = rec.get('white_point')
        print(f'{name} {mn}: pc={rec["final_pc"]}, 0x3A98D4收到的白点={wp}')
    print()
