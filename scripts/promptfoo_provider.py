"""promptfoo provider: runs GameWeaver's real AI paths for one test case and returns the measurements as JSON.

Used by promptfooconfig.yaml (`file://scripts/promptfoo_provider.py`). Each test's vars pick a fixed case from
scripts/ai_benchmark.py, so promptfoo and the benchmark script measure the same scenarios. Calls are paid.
"""
import json

from ai_benchmark import CONVERSATIONS, SCENARIOS, run_conversation, run_plan


def call_api(prompt, options, context):
    variables = context.get("vars", {})
    try:
        if variables.get("kind") == "intake":
            label, opening = CONVERSATIONS[int(variables["case"])]
            result = run_conversation(label, opening)
            tokens = {"total": result["tokens"]}
        else:
            label, project, members = SCENARIOS[int(variables["case"])]
            result = run_plan(label, project, members)
            tokens = {"prompt": result["input_tokens"], "completion": result["output_tokens"],
                      "total": result["input_tokens"] + result["output_tokens"]}
    except Exception as exc:  # promptfoo shows this as the test's error instead of crashing the run
        return {"error": f"{type(exc).__name__}: {exc}"}
    return {"output": json.dumps(result, ensure_ascii=False), "tokenUsage": tokens}
