"""Run the router and replay its evaluation offline."""
from __future__ import annotations
import argparse
import json
from src.config import HEADLINE_STRICTNESS, OUTPUT_DIR, require_keys


def limit_value(value: str) -> int:
    number = int(value)
    if number < 3:
        raise argparse.ArgumentTypeError("limit must be at least 3 (one per difficulty bucket)")
    return number


def cmd_run(args: argparse.Namespace) -> None:
    from src import matrix
    from src.tiers import preflight
    require_keys()
    preflight()
    records = matrix.build(limit=args.limit)
    matrix.save(records)
    print(f"\nanswered {len(records)} items")


def cmd_evaluate(_args: argparse.Namespace) -> None:
    from src.evaluate import build_rows
    from src.matrix import load
    from src.report import render_markdown, render_terminal
    data = build_rows(load())
    render_terminal(data)
    render_markdown(data)
    (OUTPUT_DIR / "evaluation.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


def cmd_plot(_args: argparse.Namespace) -> None:
    from src.evaluate import build_rows
    from src.matrix import load
    from src.plot import draw
    draw(build_rows(load()))


def cmd_all(args: argparse.Namespace) -> None:
    cmd_run(args)
    cmd_evaluate(args)
    cmd_plot(args)


def cmd_ask(args: argparse.Namespace) -> None:
    from src.grader import extract_answer
    from src.router import route_query
    from src.tiers import preflight
    preflight()
    result = route_query(args.query, strictness=args.strictness,
                         numeric=args.numeric, choices=args.choices)
    slm = result["slm"]
    print(f"query    : {args.query}")
    print(f"\n[1] {slm['model']}")
    print(f"    answer : {extract_answer(slm['answer'])!r}")
    print(f"    cost   : ${slm['cost_usd']:.8f}   {slm['latency_s']:.1f}s")
    print(f"\n[2] local verifier (strictness {args.strictness})")
    print(f"    samples: {[extract_answer(s) for s in result['samples']]}")
    print(f"    verdict: {'ESCALATE - ' + result['reason'] if result['escalated'] else 'ACCEPT'}")
    if result["llm"]:
        llm = result["llm"]
        print(f"\n[3] {llm['model']}")
        print(f"    answer : {extract_answer(llm['answer'])!r}")
        print(f"    cost   : ${llm['cost_usd']:.8f}   {llm['latency_s']:.1f}s")
    print(f"\nfinal    : {result['answer']!r}")
    print(f"total    : ${result['cost_usd']:.8f}; {result['latency_s']:.2f}s recorded call latency")
    print(f"           Includes every sample and escalation ({len(result['calls'])} calls).")
    if any(c.get("cached") for c in result["calls"]):
        print(f"cache    : original cost/timing; new calls cost ${result['new_call_cost_usd']:.8f}")


def cmd_demo(_args: argparse.Namespace) -> None:
    from src.demo import run
    run()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="slm-llm-router")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func in (("run", cmd_run), ("all", cmd_all)):
        command = sub.add_parser(name, help="collect model answers" if name == "run" else "run, evaluate, plot")
        command.add_argument("--limit", type=limit_value, default=None)
        command.set_defaults(func=func)
    sub.add_parser("evaluate", help="score saved results offline").set_defaults(func=cmd_evaluate)
    sub.add_parser("plot", help="draw the deferral curve offline").set_defaults(func=cmd_plot)
    sub.add_parser("demo", help="synthetic offline demo; no model claims").set_defaults(func=cmd_demo)
    ask = sub.add_parser("ask", help="route one query")
    ask.add_argument("query")
    ask.add_argument("--strictness", type=int, choices=range(6), default=HEADLINE_STRICTNESS)
    ask.add_argument("--numeric", action="store_true")
    ask.add_argument("--choices", nargs="+")
    ask.set_defaults(func=cmd_ask)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
