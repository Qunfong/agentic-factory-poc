"""Azure v1 endpoint over plain HTTPS, for models that only take function tools on the Responses API.

litellm.responses() with tools imports the mcp package unconditionally (1.106.3), so it is not used here.
"""
import getpass, json, os, pathlib, subprocess, urllib.error, urllib.request

ENDPOINT_NAME, KEY_NAME = "AZURE_AI_V1_ENDPOINT", "AZURE_OPENAI_API_KEY"
ROOT = pathlib.Path(__file__).resolve().parents[1]
APIS = ("chat", "responses")
ERROR_DETAIL_MAX = 300


class ApiError(Exception):
    def __init__(self, status_code, detail, headers=None):
        super().__init__(f"HTTP {status_code}: {detail}")
        self.status_code = status_code
        self.headers = dict(headers or {})


class APIConnectionError(Exception):
    pass


def tools_api(family):
    api = family.get("tools_api", "chat")
    if api not in APIS:
        raise ValueError(f"models.yaml: tools_api must be one of {', '.join(APIS)}, not {api!r}")
    if api == "responses" and not (family["model"].startswith("openai/") and family.get("api_base_env")):
        raise ValueError(f"models.yaml: {family['model']}: tools_api responses needs model openai/<deployment> "
                         "and api_base_env naming the v1 endpoint")
    return api


def repository_variable(name):
    try:
        done = subprocess.run(["gh", "variable", "get", name], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def settings():
    """Endpoint and key for a local run. GitHub secrets cannot be read back, so the key is asked or in the env."""
    endpoint = os.environ.get(ENDPOINT_NAME) or repository_variable(ENDPOINT_NAME) or input(f"{ENDPOINT_NAME}: ").strip()
    print(f"endpoint: {base_url(endpoint)}")
    return endpoint, os.environ.get(KEY_NAME) or getpass.getpass(f"{KEY_NAME} (hidden): ").strip()


def base_url(endpoint):
    return endpoint.rstrip("/").removesuffix("/chat/completions").removesuffix("/responses")


def sender(endpoint, path, key):
    if not endpoint.startswith("https://"):
        raise ValueError("the endpoint must be an https URL; the key is never sent in clear")
    url = f"{base_url(endpoint)}/{path}"

    def send(body, timeout):
        request = urllib.request.Request(url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": f"Bearer {key}"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:ERROR_DETAIL_MAX]
            raise ApiError(e.code, detail, e.headers) from e
        except urllib.error.URLError as e:
            if isinstance(e.reason, TimeoutError):
                raise TimeoutError(str(e.reason)) from e
            raise APIConnectionError(str(e.reason)) from e

    return send


def function_tool(chat_tool):
    return {"type": "function", **chat_tool["function"]}


def output_text(response):
    return "".join(part.get("text", "") for item in response.get("output", []) if item["type"] == "message"
                   for part in item.get("content", []) if part["type"] == "output_text")


def function_calls(response):
    return [item for item in response.get("output", []) if item["type"] == "function_call"]
