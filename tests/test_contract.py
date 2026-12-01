import json
from pathlib import Path
import unittest

from addon.agama_ai.contract import MAX_BYTES, TOOLS, PlanError, parse_plan
from addon.agama_ai.provider import DeterministicDemoProvider


def cmd(tool, **args):
    return {"tool": tool, "args": args}


def encode(*commands, version=1):
    return json.dumps({"version": version, "commands": commands}).encode()


BLOCK = cmd("primitive.create", id="block", shape="cube")


class ContractTests(unittest.TestCase):
    def reject(self, payload, code):
        with self.assertRaises(PlanError) as caught:
            parse_plan(payload)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_registry_and_wire_example(self):
        path = Path(__file__).resolve().parents[1] / "contracts/v1/example.json"
        commands = parse_plan(path.read_bytes())
        self.assertEqual(commands[0], BLOCK)
        self.assertEqual(len(TOOLS), 13)
        self.assertEqual({c["tool"] for c in commands}, {"primitive.create", "mesh.inset", "object.inspect"})

    def test_version_envelope_and_command_fields(self):
        for version in (True, 1.0, "1", 2):
            self.reject(encode(BLOCK, version=version), "unsupported_version")
        for payload in (b"[]", b'{"version":1,"commands":[],"extra":2}', encode({"tool": "mesh.create"}),
                        encode({**BLOCK, "extra": 1}), encode(cmd("mesh.create", id="a"))):
            self.reject(payload, "invalid_parameter")
        for tool in (None, {}, "python.exec", "__import__", "object.delete"):
            self.assertEqual(self.reject(encode(BLOCK, cmd(tool)), "unknown_tool").step, 1)

    def test_decoder_limits(self):
        for payload in (b"{", b'\xff', b'{"version":1,"version":1}', b"[NaN]", b"[-Infinity]",
                        b'[' * 9 + b']' * 9, b'[' * 1600 + b']' * 1600):
            self.reject(payload, "invalid_json")
        for payload in (b"", b" " * (MAX_BYTES + 1), "text"):
            self.reject(payload, "payload_limit")
        self.reject(encode(), "step_limit")
        self.reject(encode(*([BLOCK] * 65)), "step_limit")
        self.reject(encode(cmd('"[[[[[[[[[[\\')), "unknown_tool")

    def test_numeric_type_range_and_arity(self):
        for scale in ([0, 1, 1], [True, 1, 1], [1, 1], [1, 1, 101], "123", [1, 1, "1"]):
            self.reject(encode(BLOCK, cmd("object.transform", object="block", location=[0]*3,
                                          rotation_deg=[0]*3, scale=scale)), "invalid_parameter")
        payload = encode(BLOCK, cmd("mesh.extrude", object="block", face=1, distance=0.1))
        self.reject(payload.replace(b'0.1', b'1e9999'), "invalid_parameter")
        for face in (False, 1.0, -1):
            self.reject(encode(BLOCK, cmd("mesh.inset", object="block", face=face, thickness=1)),
                        "invalid_parameter")

    def test_mesh_indices_faces_and_bounds(self):
        vertices = [[0, 0, 0], [1, 0, 0], [0, 1, 0]]
        for faces in ([], [[0, 1]], [[0, 1, 3]], [[0, 1, 1]], [[0, 1, 2], [2, 1, 0]],
                      [[0, 1, 2]] * 257):
            self.reject(encode(cmd("mesh.create", id="a", vertices=vertices, faces=faces)),
                        "invalid_parameter")
        self.reject(encode(cmd("mesh.create", id="a", vertices=vertices * 86, faces=[[0, 1, 2]])),
                    "invalid_parameter")
        self.reject(encode(cmd("mesh.create", id="a", vertices=[[0, 0, 0], [1, 0, 0], [2, 0, 0]],
                               faces=[[0, 1, 2]])), "invalid_parameter")

    def test_reference_scope_and_types(self):
        for key in ("Cube", "../block", "foo.bar", "a" * 33, "12", None, ["a"]):
            self.reject(encode(cmd("primitive.create", id=key, shape="cube")), "invalid_parameter")
        self.reject(encode(BLOCK, BLOCK), "duplicate_id")
        self.reject(encode(cmd("object.inspect", object="block"), BLOCK), "unknown_reference")
        self.reject(encode(BLOCK, cmd("material.assign", object="block", material="block")),
                    "unknown_reference")

    def test_resource_limits(self):
        for create, count in ((lambda i: cmd("primitive.create", id=f"o{i}", shape="cube"), 16),
                              (lambda i: cmd("collection.create", id=f"c{i}"), 8),
                              (lambda i: cmd("material.create", id=f"m{i}", color=[0]*3,
                                             metallic=0, roughness=1), 8)):
            commands = [create(i) for i in range(count + 1)]
            self.assertEqual(len(parse_plan(encode(*commands[:-1]))), count)
            self.reject(encode(*commands), "resource_limit")
        self.reject(encode(BLOCK, cmd("modifier.mirror", object="block", axis="X"),
                           cmd("modifier.subdivision", object="block", levels=2)), "resource_limit")

    def test_demo_is_deterministic_and_passes_through_contract(self):
        provider = DeterministicDemoProvider()
        payload = provider.plan("A fantasy prop")
        self.assertEqual(payload, provider.plan("Another prompt"))
        commands = parse_plan(payload)
        self.assertEqual([c["args"]["id"] for c in commands if c["tool"] == "mesh.create"],
                         ["blade", "guard", "grip", "pommel"])
        self.assertEqual(len([c for c in commands if c["tool"] == "material.assign"]), 4)

    def test_prompt_limits(self):
        provider = DeterministicDemoProvider()
        for value in ("", " \t", None, "A" * 513):
            with self.assertRaisesRegex(PlanError, "prompt"):
                provider.plan(value)
        self.assertTrue(provider.plan("A" * 512))
