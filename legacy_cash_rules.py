"""Historical memo markers, shared by migration preview and RO evidence review.

These markers propose a role; they do not prove an external flow or authorize edits.
"""
import re

AUTO_RE = re.compile(r"\[자동현금동기화\]")
INTERNAL_RE = re.compile(r"\[자동현금동기화\]|\[REBAL\]|\[REPLACE\]")
DEPOSIT_RE = re.compile(r"\[현금\]")
