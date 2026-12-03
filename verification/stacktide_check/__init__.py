"""栈汐本地小场景独立验证套件（纯标准库，零 stacktide 导入）。"""

from .domain import LIMITS, DomainError, require_bounded
from .oracle import canonical_digest, expected_schedule, seal_report
from .prover import compare_report, earliest_witness, independent_replay
from .verifier import verify_report

__all__ = [
    'LIMITS', 'DomainError', 'require_bounded',
    'canonical_digest', 'expected_schedule', 'seal_report',
    'compare_report', 'earliest_witness', 'independent_replay',
    'verify_report',
]
