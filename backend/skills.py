"""A finite skill language. A recipe operates on one newly created part and has no capabilities."""

from contracts.v1 import contract as wire
from contracts.v2.agent_contract import MAX_BATCH, TOOLS

CREATE = "primitive.create"
TRANSFORM = "object.transform"
SUFFIX = (TRANSFORM, "mesh.inset", "mesh.extrude", "modifier.bevel")
IDENTITY = {"location": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]}


def validate(recipe):
    wire.fields(recipe, ("schema", "shape", "operations", "optimize"))
    wire.integer(1, 1)(recipe["schema"])
    wire.choice("cube", "cylinder")(recipe["shape"])
    ops = recipe["operations"]
    wire.require(
        type(ops) is list and 2 <= len(ops) <= 4 and ops[0] == CREATE,
        "Invalid skill length or root",
    )
    wire.require(all(op in SUFFIX for op in ops[1:]), "Unsupported skill operation")
    wire.require(ops.count("modifier.bevel") <= 1, "Too many modifiers")
    wire.require(type(recipe["optimize"]) is bool, "Invalid optimization flag")


def discover(trace):
    """Find adjacent bounded prefixes. Object and scalar arguments are replaced by typed slots."""
    found = set()
    for step in trace:
        if step["error"]:
            continue
        commands = step["commands"]
        for start, command in enumerate(commands):
            if command["tool"] != CREATE:
                continue
            key, shape = command["args"]["id"], command["args"]["shape"]
            ops = [CREATE]
            for successor in commands[start + 1 : start + 4]:
                op = successor["tool"]
                if successor["args"].get("object") != key or op not in SUFFIX:
                    break
                ops.append(op)
                found.add((shape, tuple(ops)))
    return found


def expand(recipe, part, parameters):
    validate(recipe)
    wire.identifier(part)
    operations = recipe["operations"]
    wire.require(
        type(parameters) is list and len(parameters) == len(operations) - 1,
        "Invalid skill slots",
    )
    commands = [{"tool": CREATE, "args": {"id": part, "shape": recipe["shape"]}}]
    for index, (op, args) in enumerate(zip(operations[1:], parameters), 1):
        schema = TOOLS[op]
        wire.fields(args, set(schema) - {"object"})
        for name, value in args.items():
            schema[name](value)
        if recipe["optimize"] and op == TRANSFORM:
            # A fresh primitive has identity transform. Adjacent absolute assignments overwrite each other.
            if (index == 1 and args == IDENTITY) or operations[index + 1 : index + 2] == [TRANSFORM]:
                continue
        commands.append({"tool": op, "args": dict(args, object=part)})
    return commands


def compose(commands, catalog):
    wire.require(
        type(commands) is list and len(commands) <= MAX_BATCH,
        "Oversized skill composition",
    )
    expanded, used = [], []
    for command in commands:
        if type(command) is dict and command.get("tool") == "skill.apply":
            wire.fields(command, ("tool", "args"))
            args = command["args"]
            wire.fields(args, ("skill", "part", "parameters"))
            ref = args["skill"]
            wire.require(type(ref) is str and ref in catalog, "Unknown or unpublished skill")
            expanded.extend(expand(catalog[ref], args["part"], args["parameters"]))
            used.append({"skill": ref, "part": args["part"]})
        else:
            expanded.append(command)
        wire.require(len(expanded) <= MAX_BATCH, "Expanded batch exceeds agent budget")
    return expanded, used
