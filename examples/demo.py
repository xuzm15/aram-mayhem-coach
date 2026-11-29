#!/usr/bin/env python3
"""Render the fictional match from a source checkout, without a League client."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from aram_mayhem_coach.demo import main

if __name__ == "__main__":
    main()
