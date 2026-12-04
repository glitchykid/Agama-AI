"""Organic input constraints, reusable anatomy and agent-schema parity."""

from copy import deepcopy
import unittest

from addon.agama_ai.contract import PlanError
from addon.agama_ai.organic_design import validate
from addon.agama_ai.organic_studies import STUDIES, blueprint, part
from contracts.v2 import agent_contract as ac


class OrganicContractTests(unittest.TestCase):
    def test_studies_and_unlisted_form(self):
        for design in STUDIES.values():
            validate(design)
        validate(
            blueprint(
                [part("frond", [(0, 0, 0, 0.1, 0.2), (0.3, 0.4, 0.5, 0.015, 0.05)])]
            )
        )

    def test_rejects_invalid_landmarks_topology_and_ratios(self):
        for change in (
            lambda d: d["parts"][0].update(parent=["arm", 0]),
            lambda d: d["parts"][0].update(role="arm"),
            lambda d: d["parts"][1].update(parent=["torso", 99]),
            lambda d: d["parts"][2]["nodes"][0].__setitem__(3, float("nan")),
            lambda d: d["parts"][2].update(id="leg_m"),
            lambda d: d["parts"][1].update(strokes=[[0.1, 0.2, 0, 0.8]]),
            lambda d: d["parts"][0].update(script="code"),
            lambda d: d.update(ratios=[["arm", 0, 1, 3, 0.05]]),
            lambda d: d.update(parts=d["parts"] * 40),
        ):
            design = deepcopy(STUDIES["figure"])
            change(design)
            with self.assertRaises(PlanError):
                validate(design)

    def test_rejects_broken_wing_rails(self):
        for key, value in [("a", "unknown"), ("b", "leading"), ("a", "trunk")]:
            d = deepcopy(STUDIES["glider"])
            d["webs"][0][key] = value
            with self.assertRaises(PlanError):
                validate(d)

    def test_server_and_extension_reject_reversals(self):
        from addon.agama_ai import agent_contract as installed

        for contract in (ac, installed):
            nodes = contract.TOOLS["organic.loft"]["nodes"]
            with self.assertRaises(contract.wire.PlanError):
                nodes([[0, 0, 0, 0.1, 0.1], [0, 0, 1, 0.1, 0.1], [0, 0, 0, 0.1, 0.1]])
