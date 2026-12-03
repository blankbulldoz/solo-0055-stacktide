"""子进程探针：仅本文件允许导入 stacktide，负责让受审引擎产出公开报告。

check 包的任何模块都不导入 stacktide；runner 通过
`python -I engine_probe.py <场景文件>` 在独立解释器里调用引擎，
把 stdout 的 JSON 作为“受审报告”读回，保证预期答案与引擎实现物理隔离。
"""

import json
import sys
from pathlib import Path

# -I 隔离模式下只有脚本自身目录在 sys.path 上，需显式加入工作区根才能找到引擎。
WORKSPACE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKSPACE))

from stacktide.records.report import calculate


def main(argv):
    if len(argv) != 2:
        print('usage: engine_probe.py <scenario.json>', file=sys.stderr)
        return 2
    with open(argv[1], 'rb') as handle:
        scenario = json.loads(handle.read().decode('utf-8'))
    report = calculate(scenario)
    sys.stdout.write(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
