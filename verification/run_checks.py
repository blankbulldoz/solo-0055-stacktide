#!/usr/bin/env python3
"""栈汐本地小场景验证入口（用 `python3 -I run_checks.py` 运行）。

执行四个阶段：
  1. 域检查：8 个 B0 场景全部落在明示有界域内；
  2. 双算法互证：oracle（区间扫描）与 prover（逐刻度暴力举证）对每次尝试
     的首次可行区间、搬运与择局给出同一答案；
  3. 引擎受审：在子进程里让真实 stacktide 引擎产出报告，验证器必须判合法，
     且与 oracle 预期逐字段一致；连跑两次核对确定性，另做键序/数组序扰动；
  4. 错误报告变体：15 个最小篡改变体必须被拒绝，且命中预期规则编号，
     其中 M14 是“合法但多等一刻”，必须由 R10 拒绝。

退出码：全部通过 0，否则 1。
"""

import copy
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent
sys.path.insert(0, str(ROOT))

from stacktide_check.domain import LIMITS, require_bounded  # noqa: E402
from stacktide_check.mutants import build_mutants  # noqa: E402
from stacktide_check.oracle import (  # noqa: E402
    canonical_digest, expected_schedule, seal_report)
from stacktide_check.prover import compare_report  # noqa: E402
from stacktide_check.verifier import verify_report  # noqa: E402

SCENARIO_FILES = (
    's1_slot_pressure.json',
    's2_memory_pressure.json',
    's3_release_boundary.json',
    's4_blackout_endpoints.json',
    's5_dual_ingress.json',
    's6_retry_downstream.json',
    's7_combined_boundary.json',
    's8_tie_break.json',
)
ARTIFACTS = ROOT / '_artifacts'

# 各场景承诺覆盖的边界条件，写入运行记录便于人工核对。
COVERAGE = {
    's1_slot_pressure.json': ['计算槽紧张', '半开区间端点复用', '首次可用区间'],
    's2_memory_pressure.json': ['内存紧张（槽有余）', '逐段内存禁入'],
    's3_release_boundary.json': ['同一刻释放资源并开始另一次尝试', '失败也占算力', '零搬运边'],
    's4_blackout_endpoints.json': ['维护窗左/右端点', '相接维护窗', '跨窗推延'],
    's5_dual_ingress.json': ['两路搬运进同一入口', '单通道串行', '同刻就绪排序'],
    's6_retry_downstream.json': ['重试退避', '重试成功后下游才获得输入', '独立分支并行'],
    's7_combined_boundary.json': ['槽/内存双紧', '同刻接力', '维护窗端点', '双路搬运', '重试后下游'],
    's8_tie_break.json': ['确定性择局', '同刻候选秩比较', '任务 id 决断'],
}


class Recorder:
    def __init__(self):
        self.failures = []
        self.passed = 0
        self.lines = []

    def check(self, condition, title, detail=''):
        marker = 'PASS' if condition else 'FAIL'
        line = f'[{marker}] {title}' + (f' —— {detail}' if detail else '')
        self.lines.append(line)
        print(line)
        if condition:
            self.passed += 1
        else:
            self.failures.append({'title': title, 'detail': detail})

    def section(self, title):
        line = f'\n=== {title} ==='
        self.lines.append(line)
        print(line)


def load_scenarios():
    scenarios = {}
    for name in SCENARIO_FILES:
        key = name.split('_', 1)[0]
        with open(ROOT / 'scenarios' / name, 'rb') as handle:
            scenarios[key] = json.loads(handle.read().decode('utf-8'))
    return scenarios


def call_engine(scenario_path):
    """在独立解释器（-I）里运行受审引擎，物理隔离预期答案。"""
    proc = subprocess.run(
        [sys.executable, '-I', str(ROOT / 'engine_probe.py'), str(scenario_path)],
        cwd=str(WORKSPACE), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f'引擎子进程失败：{proc.stderr.strip()}')
    return json.loads(proc.stdout)


def main():
    record = Recorder()
    ARTIFACTS.mkdir(exist_ok=True)
    scenarios = load_scenarios()

    record.section('阶段 1：有界域 B0 强制检查')
    for key, scenario in scenarios.items():
        scenario_file = next(name for name in SCENARIO_FILES if name.startswith(key))
        try:
            require_bounded(scenario)
            record.check(True, f'{key} 属于 B0', '、'.join(COVERAGE[scenario_file]))
        except Exception as exc:
            record.check(False, f'{key} 属于 B0', str(exc))

    record.section('阶段 2：双独立算法互证（oracle 区间扫描 × prover 逐刻度举证）')
    oracle_reports = {}
    for key, scenario in scenarios.items():
        sealed = seal_report(expected_schedule(scenario))
        oracle_reports[key] = sealed
        replay, violations = compare_report(scenario, sealed)
        record.check(not violations, f'{key} 两算法对首次可行区间/搬运/择局同答',
                     f'{len(replay["findings"])} 次尝试全部互相印证' if not violations
                     else json.dumps(violations, ensure_ascii=False))
        (ARTIFACTS / f'{key}.oracle.json').write_text(
            json.dumps(sealed, ensure_ascii=False, indent=2), encoding='utf-8')

    record.section('阶段 3：真实引擎报告受审（合法性 + 首次可用 + 确定性）')
    for name in SCENARIO_FILES:
        key = name.split('_', 1)[0]
        scenario_path = ROOT / 'scenarios' / name
        engine_report = call_engine(scenario_path)
        engine_report_again = call_engine(scenario_path)
        result = verify_report(scenarios[key], engine_report, enforce_domain=require_bounded)
        record.check(result.ok, f'{key} 引擎报告通过全部 14 条规则',
                     '' if result.ok else json.dumps(
                         [v.as_dict() for v in result.violations], ensure_ascii=False))
        record.check(engine_report == engine_report_again, f'{key} 引擎连跑两次完全一致')
        record.check(engine_report == oracle_reports[key],
                     f'{key} 引擎结果与独立 oracle 逐字段一致')
        # 身份规范化：任务数组顺序不影响 input_id（先规范化再摘要，与引擎身份定义一致）
        shuffled = copy.deepcopy(scenarios[key])
        shuffled['steps'] = list(reversed(shuffled['steps']))
        normalized_shuffled = seal_report(expected_schedule(shuffled))['scenario']
        jittered_id = canonical_digest(normalized_shuffled)
        record.check(jittered_id == engine_report['input_id'],
                     f'{key} 任务数组顺序不改变 input_id')
        (ARTIFACTS / f'{key}.engine.json').write_text(
            json.dumps(engine_report, ensure_ascii=False, indent=2), encoding='utf-8')

    record.section('阶段 4：错误报告变体必须被拒绝并命中预期规则')
    # 每个变体都拿到独立深拷贝，防止篡改通过共享对象污染后续轮次
    loader = lambda key: copy.deepcopy(scenarios[key])  # noqa: E731
    mutants = build_mutants(loader)
    mutant_log = []
    for name, scenario, broken, expected_rules in mutants:
        result = verify_report(scenario, broken)
        hit = {violation.rule for violation in result.violations}
        precise = bool(hit & expected_rules)
        record.check(not result.ok and precise, name,
                     f'预期命中 {sorted(expected_rules)}，实际 {sorted(hit) or "通过(危险!)"}')
        exemplar = next((v for v in result.violations if v.rule in expected_rules),
                        result.violations[0] if result.violations else None)
        mutant_log.append({
            'mutant': name, 'expected_rules': sorted(expected_rules),
            'rejected': not result.ok, 'rules_hit': sorted(hit),
            'first_violation': exemplar.as_dict() if exemplar else None,
        })

    # 反例可复现性：M14 必须给出可独立核对的“更早可行刻度”
    m14 = next(item for item in mutant_log if item['mutant'].startswith('M14'))
    counter = m14['first_violation'].get('counterexample') if m14['first_violation'] else None
    record.check(counter is not None and counter.get('earliest_start') is not None,
                 'M14 附带可复现反例（更早可行池与刻度）', json.dumps(counter, ensure_ascii=False))

    # 随附的三个生产样例也必须被验证器接受（放宽域检查，仅核对规则与 oracle 一致性）
    record.section('附加：生产样例跨域交叉核对（不强制 B0，规则与择局仍须成立）')
    for sample in ('merge-window', 'pressure', 'stalled'):
        path = WORKSPACE / 'examples' / f'{sample}.json'
        scenario = json.loads(path.read_bytes())
        engine_report = call_engine(path)
        result = verify_report(scenario, engine_report)
        record.check(result.ok, f'样例 {sample} 通过规则核对',
                     '' if result.ok else json.dumps(
                         [v.as_dict() for v in result.violations], ensure_ascii=False))

    summary = {
        'total_checks': record.passed + len(record.failures),
        'passed': record.passed, 'failed': len(record.failures),
        'failures': record.failures, 'mutants': mutant_log,
        'domain_limits': LIMITS,
    }
    (ARTIFACTS / 'run_summary.json').write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    (ARTIFACTS / 'run_log.txt').write_text('\n'.join(record.lines), encoding='utf-8')

    print('\n' + '=' * 56)
    print(f"合计 {summary['total_checks']} 项检查：通过 {record.passed}，失败 {len(record.failures)}")
    print(f'运行记录与反例已写入 {ARTIFACTS.relative_to(WORKSPACE)}/')
    return 1 if record.failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
