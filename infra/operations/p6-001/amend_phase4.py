"""Freeze the all-stage R3 amendment; no AWS calls or rebuild."""

from phase4_contract import safe_main
from phase4_reconcile_r11 import freeze

if __name__ == "__main__":
    safe_main(freeze)
