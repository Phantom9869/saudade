import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from saudade.generate import RuleGenerator  # noqa: E402

KITCHEN = "My grandmother's kitchen in Goa: the blue table, mango jam, the radio playing old songs"
LANE = "The lane outside my childhood home: a neem tree, uncle's chai stall, my red bicycle, and the cricket ball we always lost."
SEA = "An underwater mermaid kingdom with a coral palace, glowing pearls and a friendly whale who sings"


@pytest.fixture
def good():
    """A fresh, valid kitchen spec (each test gets its own copy)."""
    return copy.deepcopy(RuleGenerator().generate(KITCHEN))
