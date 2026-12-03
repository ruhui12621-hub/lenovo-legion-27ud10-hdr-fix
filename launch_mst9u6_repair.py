"""Desktop launcher for the Lenovo 27UD-10 HDR repair."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path


FOLDER = Path(__file__).resolve().parent


def run(operation, backup):
    logs = FOLDER / '日志'
    logs.mkdir(exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    journal = logs / f'{operation}-{stamp}.jsonl'
    command = [sys.executable, '-u', str(FOLDER / 'mst9u6_flash.py'), operation,
               str(backup), '--journal', str(journal)]
    status = subprocess.run(command, cwd=FOLDER, check=False).returncode
    records = []
    if journal.is_file():
        for line in journal.read_text(encoding='utf-8').splitlines():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    if status:
        print(f'操作已停止。日志文件为 {journal}')
        if any(record['event'] == 'isp_reset_withheld' for record in records):
            print('程序没有发送重启命令。请保持显示器供电和 HDMI 连接，先保留日志。')
        return None
    return next((record['outcome'] for record in reversed(records) if record['event'] == 'complete'), None)


def main():
    print('Lenovo Legion Pro 27UD-10 HDR 定时降亮修复')
    print('请先退出 HDRReset 等显示器控制工具。预检退出时，屏幕可能短暂重连。')
    default = FOLDER / 'original-8m.bin'
    entered = input('请输入原始固件备份路径。也可将文件拖进窗口。\n'
                    f'直接按 Enter 使用 {default}\n> ').strip().strip('"')
    backup = Path(entered).expanduser().resolve() if entered else default
    if not backup.is_file():
        print(f'找不到原始固件备份。应在 {backup}')
        return
    input('准备好后按 Enter 开始只读预检。')
    outcome = run('check', backup)
    if outcome == 'already_repaired':
        print('目标扇区已与修复版匹配，无需再次刷写。')
        return
    if outcome != 'read_only_checks_passed':
        return
    print('\n只读预检通过。正式刷写会擦写三个扇区。刷写期间保持供电和 HDMI 连接。')
    if input('要开始刷写，请输入 APPLY 并按 Enter。直接按 Enter 退出。\n> ').strip() != 'APPLY':
        print('已退出。Flash 未被擦写。')
        return
    outcome = run('apply', backup)
    if outcome == 'repair_written_and_verified':
        print('刷写和整扇区回读通过，退出 ISP 后已读回相同的 EDID。')
    elif outcome == 'already_repaired':
        print('目标扇区已与修复版匹配，无需再次刷写。')


if __name__ == '__main__':
    try:
        main()
    except (EOFError, KeyboardInterrupt, OSError) as error:
        print(f'程序已停止。{error}')
    try:
        input('\n按 Enter 关闭窗口。')
    except (EOFError, KeyboardInterrupt):
        pass
