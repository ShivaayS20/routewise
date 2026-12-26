from dataclasses import replace

import pytest

from app.domain.models import CoordinateSystem, Scenario
from app.routing.costs import PlanarCosts, Travel


def test_planar_costs_are_straight_lines(tiny: Scenario) -> None:
    costs = PlanarCosts(tiny)
    assert costs.between("depot", "B") == Travel(distance=10, duration=10)
    assert costs.between("B", "C") == Travel(distance=6, duration=6)
    assert costs.between("A", "A") == Travel(distance=0, duration=0)


def test_planar_costs_reject_geographic_scenarios(tiny: Scenario) -> None:
    with pytest.raises(ValueError, match="does not use planar coordinates"):
        PlanarCosts(replace(tiny, coordinate_system=CoordinateSystem.GEOGRAPHIC))
