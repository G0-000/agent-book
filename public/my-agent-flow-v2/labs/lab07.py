# 目录：public/my-agent-flow-v2/labs/；文件：public/my-agent-flow-v2/labs/lab07.py
"""Evaluate a dependency graph and surface failures to the caller."""
from collections.abc import Callable
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter


@dataclass(frozen=True)
class Step:
    needs: tuple[str, ...]
    run: Callable[[dict[str, object]], object]


def execute(steps: dict[str, Step]) -> dict[str, object]:
    if any(parent not in steps for step in steps.values() for parent in step.needs):
        raise ValueError("unknown dependency")
    order = tuple(TopologicalSorter({name: step.needs for name, step in steps.items()}).static_order())
    results: dict[str, object] = {}
    for name in order:
        step = steps[name]
        inputs = {parent: results[parent] for parent in step.needs}
        results[name] = step.run(inputs)
    return results


if __name__ == "__main__":
    steps = {
        "draft": Step(("research",), lambda inputs: f"Draft: {inputs['research']}"),
        "research": Step((), lambda _: "Run tests"),
    }
    assert execute(steps)["draft"] == "Draft: Run tests"
    try:
        execute({"a": Step(("b",), lambda _: None), "b": Step(("a",), lambda _: None)})
    except CycleError:
        pass
    else:
        raise AssertionError("a cyclic workflow must fail before running any step")
    print("OK 07: dependencies and cycle rejection")
