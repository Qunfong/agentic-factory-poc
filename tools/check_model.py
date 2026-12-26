"""Before putting a model in factory/models.yaml: can it call a tool, and on which API?

Usage: python tools/check_model.py <Azure deployment>
Asks for AZURE_AI_V1_ENDPOINT and AZURE_OPENAI_API_KEY (hidden) when they are not set.
Review quality is a separate question: tools/bench_reviewer.py --diff-file.
"""
import argparse, getpass, os, sys, pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import responses_api  # noqa: E402

TIMEOUT_S = 180
PING = {"type": "function", "function": {"name": "ping", "description": "Answer a ping.",
                                         "parameters": {"type": "object", "properties": {}}}}
ASK = [{"role": "user", "content": "Call the ping tool once."}]


def chat_calls_a_tool(send, deployment):
    answer = send({"model": deployment, "messages": ASK, "tools": [PING]}, TIMEOUT_S)
    return bool(answer["choices"][0]["message"].get("tool_calls"))


def responses_calls_a_tool(send, deployment):
    answer = send({"model": deployment, "input": ASK, "tools": [responses_api.function_tool(PING)], "store": False},
                  TIMEOUT_S)
    return bool(responses_api.function_calls(answer))


PROBES = {"chat": ("chat/completions", chat_calls_a_tool), "responses": ("responses", responses_calls_a_tool)}


def probe(api, endpoint, key, deployment):
    path, calls_a_tool = PROBES[api]
    try:
        works = calls_a_tool(responses_api.sender(endpoint, path, key), deployment)
        return works, "tool call" if works else "answered without calling the tool"
    except Exception as e:  # noqa: BLE001 - every failure is a result to report
        return False, f"{type(e).__name__}: {e}"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("deployment")
    a = p.parse_args(argv)
    endpoint = os.environ.get("AZURE_AI_V1_ENDPOINT") or input("AZURE_AI_V1_ENDPOINT: ").strip()
    key = os.environ.get("AZURE_OPENAI_API_KEY") or getpass.getpass("AZURE_OPENAI_API_KEY (hidden): ").strip()
    usable = []
    for api in responses_api.APIS:
        works, why = probe(api, endpoint, key, a.deployment)
        print(f"{api:<10} {'ok  ' if works else 'FAIL'} {why}")
        if works:
            usable.append(api)
    if not usable:
        print(f"{a.deployment} cannot call a tool here: do not use it for the tester role")
        return 1
    print("\nfor its family in factory/models.yaml:\n"
          f"    model: openai/{a.deployment}\n"
          "    secret: AZURE_OPENAI_API_KEY\n"
          "    api_base_env: AZURE_AI_V1_ENDPOINT\n"
          f"    tools_api: {usable[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
