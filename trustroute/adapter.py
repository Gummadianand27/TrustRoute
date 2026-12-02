"""Load the published routing logic with private, explicit dependencies."""
import builtins
from pathlib import Path
from types import SimpleNamespace

SOURCE = Path(__file__).resolve().parents[1] / "runs/grok-openrouter-final/src"


def build_router(call_slm, call_llm, observe_decision=None):
    modules = {
        "src.config": SimpleNamespace(
            ANSWER_PREFIX="Answer:", HEADLINE_STRICTNESS=4, SELF_CONSISTENCY_K=3
        ),
        "src.tiers": SimpleNamespace(call_slm=call_slm, call_llm=call_llm),
    }

    def local_import(name, *args):
        if name.startswith("src."):
            return modules[name]
        return builtins.__import__(name, *args)

    for name in ("grader", "verifier", "router"):
        source = SOURCE / f"{name}.py"
        namespace = {
            "__name__": f"src.{name}",
            "__builtins__": dict(vars(builtins), __import__=local_import),
        }
        exec(compile(source.read_bytes(), str(source), "exec"), namespace)
        if name == "verifier" and observe_decision is not None:
            verify = namespace["should_escalate"]

            def observed_verify(*args, **kwargs):
                decision = verify(*args, **kwargs)
                observe_decision(*decision)
                return decision

            namespace["should_escalate"] = observed_verify
        modules[f"src.{name}"] = SimpleNamespace(**namespace)
    return modules["src.router"].route_query
