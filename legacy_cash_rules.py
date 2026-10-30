"""Historical memo markers, shared by migration preview and RO evidence review.

These markers propose a role; they do not prove an external flow or authorize edits.
"""
import re

AUTO_RE = re.compile(r"\[자동현금동기화\]")
INTERNAL_RE = re.compile(r"\[자동현금동기화\]|\[REBAL\]|\[REPLACE\]")
DEPOSIT_RE = re.compile(r"\[현금\]")
# This stored declaration is evidence AGAINST treating it as an observed deposit.
RECONSTRUCTED_BUY_MEMO = "[과거기록복원] 주식 매수분 역산 입금"
