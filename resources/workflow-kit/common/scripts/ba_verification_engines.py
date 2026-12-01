"""Run the pinned BA engines over the installed Wiki model interpreter."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
from itertools import combinations
from pathlib import Path
import sys
from time import monotonic


def _z3_result(core, model):
    import z3

    results = []
    deadline = monotonic() + 27
    exhausted = False

    def string_value(value):
        # Z3's string constructor interprets some backslash sequences as escapes.
        return z3.StringVal(value.encode("utf-8", errors="surrogatepass").hex())

    def encoding(domains):
        symbols = {k: {bool: z3.Bool, int: z3.Int, str: z3.String}[d.sort](k) for k, d in domains.items()}
        bounds = []
        for name, domain in domains.items():
            sym = symbols[name]
            if domain.sort is int:
                bounds.extend([sym >= domain.values.start, sym < domain.values.stop])
            elif domain.sort is str:
                bounds.append(z3.Or(*(sym == string_value(value) for value in domain.values)))
        return symbols, bounds

    translate = {**core.BINARY, "and": z3.And, "or": z3.Or, "not": z3.Not, "if": z3.If}

    def term(expr, symbols):
        if expr.op == "literal":
            return {bool: z3.BoolVal, int: z3.IntVal, str: string_value}[expr.sort](expr.atom)
        if expr.op == "var":
            return symbols[expr.atom]
        return translate[expr.op](*(term(arg, symbols) for arg in expr.args))

    def solve(scope, target, refs, domains, symbols, bounds, condition, replay):
        nonlocal exhausted
        if monotonic() >= deadline:
            exhausted = True
            return
        solver = z3.Solver()
        solver.set(timeout=max(1, min(1500, int((deadline - monotonic()) * 1000))))
        solver.add(*bounds, condition)
        outcome = solver.check()
        row = {"scope": scope, "target": target, "refs": refs, "solver": str(outcome)}
        if outcome == z3.sat:
            witness = {}
            for name, domain in domains.items():
                value = solver.model().eval(symbols[name], model_completion=True)
                if domain.sort is str:
                    witness[name] = next(label for label in domain.values
                                         if z3.is_true(z3.simplify(value == string_value(label))))
                elif domain.sort is bool:
                    witness[name] = z3.is_true(value)
                else:
                    witness[name] = value.as_long()
            if not replay(witness):
                raise ValueError("Z3 witness did not replay in the Wiki model")
            row["inputs"] = witness
        if outcome == z3.unknown:
            row["reason"] = solver.reason_unknown()
        results.append(row)

    for table in model.tables:
        if exhausted:
            break
        symbols, bounds = encoding(table.inputs)
        guards = {rule.id: term(rule.when, symbols) for rule in table.rules}
        outcomes = {rule.id: term(rule.outcome, symbols) for rule in table.rules}
        for left, right in combinations(table.rules, 2):
            solve(table.id, f"{left.id}/{right.id}", (*left.refs, *right.refs), table.inputs, symbols, bounds,
                  z3.And(guards[left.id], guards[right.id], outcomes[left.id] != outcomes[right.id]),
                  lambda x: core.evaluate(left.when, x) and core.evaluate(right.when, x)
                  and core.evaluate(left.outcome, x) != core.evaluate(right.outcome, x))
            if exhausted:
                break
        if table.complete:
            solve(table.id, "missing-branch", table.refs, table.inputs, symbols, bounds,
                  z3.Not(z3.Or(*guards.values())),
                  lambda x: not any(core.evaluate(rule.when, x) for rule in table.rules))
        for rule in table.rules:
            solve(table.id, f"active:{rule.id}", rule.refs, table.inputs, symbols, bounds, guards[rule.id],
                  lambda x: core.evaluate(rule.when, x))
            if exhausted:
                break
    for flow in model.flows:
        if exhausted:
            break
        symbols, bounds = encoding(flow.fields)
        for action in flow.actions:
            solve(flow.id, f"enabled:{action.id}", action.refs, flow.fields, symbols, bounds, term(action.when, symbols),
                  lambda x: core.evaluate(action.when, x))
            if exhausted:
                break
    status = "complete" if results and not exhausted and all(row["solver"] != "unknown" for row in results) else "partial"
    return {"status": status, "targets": len(results), "results": results,
            **({"reason": "time-limit"} if exhausted else {})}


class Counterexample(AssertionError):
    def __init__(self, case):
        super().__init__("BA property falsified")
        self.case = case


def _table_violation(core, table, inputs):
    matched = [(rule, core.evaluate(rule.outcome, inputs))
               for rule in table.rules if core.evaluate(rule.when, inputs)]
    if table.complete and not matched:
        return {"kind": "missing-branch", "target": table.id, "refs": table.refs, "inputs": inputs}
    if matched:
        first, value = matched[0]
        for rule, other in matched[1:]:
            if other != value:
                return {"kind": "rule-conflict", "target": f"{first.id}/{rule.id}",
                        "refs": (*first.refs, *rule.refs), "inputs": inputs,
                        "outcomes": {first.id: value, rule.id: other}}
    return None


def _flow_violation(core, flow, case):
    initial, sequence = case
    state = flow.initial[initial]
    actions = []
    for index in (*sequence, -1):
        for prop in flow.invariants:
            if not core.evaluate(prop.expect, state):
                return {"kind": "invariant", "target": prop.id, "refs": prop.refs,
                        "trace": {"initial_index": initial, "actions": actions, "final": state}}
        if index != -1:
            action = flow.actions[index]
            if not core.evaluate(action.when, state):
                continue
            try:
                state = core.action_result(flow, action, state)
            except core.ModelBoundary as error:
                return {"kind": "model-boundary", "target": action.id, "refs": action.refs, "field": str(error),
                        "trace": {"initial_index": initial, "actions": [*actions, action.id], "final": state}}
            actions.append(action.id)
    return None


def _exercise(strategy, violation, backend, max_examples=100):
    from hypothesis import Phase, Verbosity, given, settings
    from hypothesis.internal.observability import with_observability_callback

    tested, symbolic = 0, 0

    def observe(event):
        nonlocal tested, symbolic
        if event.type == "test_case" and event.status in ("passed", "failed"):
            tested += 1
            if "using backend='crosshair'" in event.how_generated:
                symbolic += 1

    @settings(database=None, deadline=None, derandomize=True, backend=backend,
              max_examples=max_examples, phases=(Phase.generate, Phase.shrink), verbosity=Verbosity.quiet)
    @given(strategy)
    def run_case(case):
        if violation(case) is not None:
            raise Counterexample(case)

    try:
        with with_observability_callback(observe):
            run_case()
    except Counterexample as error:
        witness = violation(error.case)
        if witness is None:
            raise ValueError("generated counterexample did not replay")
    else:
        witness = None
    return {"cases": tested, "symbolic_cases": symbolic, "witness": witness,
            "status": "searched" if (symbolic if backend == "crosshair" else tested) else "unverified"}


def _generative_result(core, model, backend, checkpoint):
    from hypothesis import strategies as st

    def field(domain):
        if domain.sort is bool:
            return st.booleans()
        if domain.sort is int:
            return st.integers(domain.values.start, domain.values.stop - 1)
        return st.sampled_from(domain.values)

    results = []
    limit = 32 if backend == "crosshair" else 100
    for table in model.tables:
        if not table.inputs:
            continue
        strategy = st.fixed_dictionaries({name: field(domain) for name, domain in table.inputs.items()})
        results.append({"scope": table.id, "target": "decision-outcomes",
                        **_exercise(strategy, lambda case: _table_violation(core, table, case), backend, limit)})
        checkpoint(results)
    for flow in model.flows:
        if not flow.actions or not flow.invariants:
            continue
        sequence = st.lists(st.integers(0, len(flow.actions) - 1), max_size=8)
        strategy = st.tuples(st.integers(0, len(flow.initial) - 1), sequence)
        results.append({"scope": flow.id, "target": "flow-invariants",
                        **_exercise(strategy, lambda case: _flow_violation(core, flow, case), backend, limit)})
        checkpoint(results)
    return _search_summary(results, finished=True)


def _search_summary(results, *, finished):
    targets = sum(row["status"] == "searched" for row in results)
    return {"status": "searched" if finished and targets and targets == len(results) else "partial",
            "targets": targets, "results": results}


PACKAGES = {"z3": "z3-solver", "hypothesis": "hypothesis", "crosshair": "crosshair-tool"}


def health_check():
    import z3
    from hypothesis import strategies as st

    target = 987654
    solver = z3.Solver()
    value = z3.Int("value")
    solver.add(value == target)
    if solver.check() != z3.sat or solver.model()[value].as_long() != target:
        raise ValueError("Z3 smoke test did not solve the reference condition")
    plain = _exercise(st.integers(0, 1), lambda x: {"value": x} if x == 0 else None, "hypothesis")
    symbolic = _exercise(st.integers(0, 10**6), lambda x: {"value": x} if x == target else None, "crosshair")
    if plain["witness"] != {"value": 0} or symbolic["witness"] != {"value": target} or not symbolic["symbolic_cases"]:
        raise ValueError("Hypothesis or CrossHair did not replay the reference case")
    return {engine: importlib.metadata.version(package) for engine, package in PACKAGES.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("health", *PACKAGES))
    parser.add_argument("--core", type=Path)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--progress", type=Path)
    args = parser.parse_args()
    if args.engine == "health":
        result = {"versions": health_check()}
    else:
        sys.path.insert(0, str(args.core))
        import ba_verification as core
        model = core.read_model(args.model)
        binding = {"model_sha256": model.sha256, "version": importlib.metadata.version(PACKAGES[args.engine])}

        def checkpoint(rows):
            if args.progress is not None:
                temporary = args.progress.with_suffix(".tmp")
                temporary.write_text(json.dumps({**binding, **_search_summary(rows, finished=False)}), encoding="utf-8")
                temporary.replace(args.progress)

        result = (_z3_result(core, model) if args.engine == "z3"
                  else _generative_result(core, model, args.engine, checkpoint))
        result.update(binding)
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
