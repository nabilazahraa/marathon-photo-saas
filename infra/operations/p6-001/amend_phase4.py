"""Freeze only the reviewed R2 launcher delta against merged PR105; no AWS/build."""

from phase4_contract import safe_main
from phase4_reconcile_r2 import freeze

if __name__ == "__main__":
    safe_main(freeze)
