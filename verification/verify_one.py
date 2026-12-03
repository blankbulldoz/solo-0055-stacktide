#!/usr/bin/env python3
"""单场景/单报告的独立核对命令行（用 python3 -I verify_one.py ... 运行）。

用法：
  python3 -I verify_one.py scenario.json
      用独立 oracle+prover 推导预期报告，落盘 expected 报告并打印结论。
  python3 -I verify_one.py scenario.json report.json
      对给定报告逐条规则核对；报告通过退出码 0，被拒绝退出码 1 并打印
      每条违规的规则编号、定位与可复现反例。

本脚本与 stacktide_check 包都不导入 stacktide；引擎仅能通过 engine_probe.py
在独立子进程里调用。
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from stacktide_check.domain import DomainError, require_bounded  # noqa: E402
from stacktide_check.oracle import expected_schedule, seal_report  # noqa: E402
from stacktide_check.prover import compare_report  # noqa: E402
from stacktide_check.verifier import verify_report  # noqa: E402


def main(argv):
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    scenario = json.loads(Path(argv[1]).read_bytes())
    try:
        require_bounded(scenario)
        bounded = True
    except DomainError as exc:
        bounded = False
        print(f'[域] 输入不属于有界域 B0，仅做规则核对：{exc}')

    expected = seal_report(expected_schedule(scenario))
    if len(argv) == 2:
        _, earliness = compare_report(scenario, expected)
        out = Path(argv[1]).with_suffix('.expected.json')
        out.write_text(json.dumps(expected, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'[ok] 独立推导完成，两算法互证违规数 {len(earliness)}；预期报告写入 {out}')
        print(f"[summary] {json.dumps(expected['summary'], ensure_ascii=False)}")
        return 0 if not earliness else 1

    report = json.loads(Path(argv[2]).read_bytes())
    result = verify_report(scenario, report, enforce_domain=require_bounded if bounded else None)
    if result.ok:
        print('[PASS] 报告通过全部规则，且首次可用区间与确定性择局成立')
        return 0
    print(f'[REJECT] 发现 {len(result.violations)} 条违规：')
    for violation in result.violations:
        data = violation.as_dict()
        print(f"  - {data['rule']} {data['kind']}: {data['message']}")
        if data.get('location'):
            print(f"      位置: {data['location']}")
        if data.get('counterexample'):
            print(f"      反例: {json.dumps(data['counterexample'], ensure_ascii=False)}")
    return 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
