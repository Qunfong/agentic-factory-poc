"""Brief 013: LiteLLM-driven tester tool loop, replacing openai/codex-action.

Runs the tester role as a tool-calling loop on the model factory/models.yaml gives it. That family's
tools_api picks Chat Completions (litellm, the default) or the Responses API (tools/responses_api.py).
Tools: read_file, list_files (read anywhere in the repo), write_file (new files, files
written earlier in the same run, or existing test files the work item declares in Paths:, all under
app/src/test/**) and run_mvn (a fixed argument allow-list). No shell, no network tool, no git.

Path rules are enforced here (reject .., absolute paths, anything outside app/src/test/** for
writes) and again by the publish guard (tools/check_paths.py) downstream; this loop is not
trusted to replace it (Decision 3).

Quiet by design (Decision 4): stdout gets only step names, tool names, counts, exit codes and
the final result line. Model text, tool arguments and file contents are written to the
run-record transcript file (--out) instead, never printed.

run_mvn runs through /usr/local/bin/sandbox-mvn (tools/sandbox_mvn.py, installed by the workflow from its own
commit, outside the checkout): a container with no network, no environment and no host files
but a read-only app/. The loop holds the model key, so code the model wrote never runs on this host.
run_mvn's child process also has the key removed from its environment (Decision 6). Docker is required.

Usage: tools/tester_loop.py --prompt-file FILE --charter FILE --out FILE [--repo-root DIR] [--issue-paths LIST]
"""
import argparse, json, os, pathlib, re, signal, subprocess, sys, threading, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from check_paths import compile_glob, unsafe  # noqa: E402
from check_tester_output import (  # noqa: E402
    TEST_COMPILE_ARGS, TEST_COMPILE_FAILED, Finding, methodless_test_files)
from publish import split_issue_paths, method_count_drop, tester_modifiable_paths  # noqa: E402
from review import InfraFailure, completion_args, with_backoff  # noqa: E402
import responses_api  # noqa: E402
from sandbox_mvn import CLEANUP_TIMEOUT_S, HOST_DEADLINE_S  # noqa: E402

WRITE_GLOB = compile_glob("app/src/test/**")
BASE_REV = "HEAD"
TEST_METHOD_DROPPED = "test-method-dropped"
TEST_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.$]*(#[A-Za-z_][A-Za-z0-9_]*)?$")
SCRUBBED_ENV_KEYS = ("AZURE_OPENAI_API_KEY",)
MAX_TURNS = 60          # backstop only; the charter's max_active_minutes is the real limit
MAX_FILE_BYTES = 200_000
WRAPPER_OVERHEAD_S = 30
MVN_TIMEOUT_S = HOST_DEADLINE_S + CLEANUP_TIMEOUT_S + WRAPPER_OVERHEAD_S
SANDBOX = pathlib.Path("/usr/local/bin/sandbox-mvn")
OUTPUT_TAIL_CHARS = 4000
OUTPUT_TAIL_BYTES = 4 * OUTPUT_TAIL_CHARS
READ_CHUNK_BYTES = 65536
DRAIN_TIMEOUT_S = 10
STOP_GRACE_S = CLEANUP_TIMEOUT_S + 5
KILL_WAIT_S = 10
KILL_SIGNAL = getattr(signal, "SIGKILL", signal.SIGTERM)
DOCKER_FAILED = 125
LIMIT_EXITS = (124, 137)
BEGIN_MESSAGE = "Begin. Use only the tools provided; there is no shell, network or git access."

TOOLS = [
    {"type": "function", "function": {
        "name": "read_file", "description": "Read a UTF-8 text file from the repository.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "list_files", "description": "List files under a repository directory, recursively.",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "Create a test file under app/src/test/**, rewrite one you created in this run, or "
                       "rewrite an existing test file the work item lists in its Paths: line, keeping every "
                       "test method. Fails for any other existing file.",
        "parameters": {"type": "object",
                       "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                       "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "run_mvn",
        "description": "Run `mvn -B -q -f app/pom.xml test-compile`, or the same with "
                       "`test -Dtest=<Class>[#<method>]` to run one test.",
        "parameters": {"type": "object", "properties": {"args": {"type": "array", "items": {"type": "string"}}},
                       "required": ["args"]}}},
]


class ToolError(Exception):
    """A tool call the model made was rejected; reported back to the model as an error, not raised."""


def validate_mvn_args(args):
    args = list(args)
    if args == list(TEST_COMPILE_ARGS):
        return None
    if (len(args) == 6 and tuple(args[:4]) == TEST_COMPILE_ARGS[:4] and args[4] == "test"
            and args[5].startswith("-Dtest=") and TEST_NAME_RE.match(args[5][len("-Dtest="):])):
        return None
    return f"disallowed mvn arguments: {args!r}"


def validate_read_path(path):
    reason = unsafe(path)
    return f"bad path {path!r}: {reason}" if reason else None


def resolve_contained(repo_root, path):
    """The real path for a read, refusing a symlink itself or one reached through a symlinked
    ancestor (Cowork A1): the tester checks out a tree it does not control, and a planted symlink
    to /proc/self/environ or similar would otherwise let the model read this process's own
    environment (the model key included) into its context. Fails closed on any resolution error
    (broken link, loop, permission), same as check_paths.py's filesystem_link_violations."""
    root = repo_root.resolve()
    full = root / path
    if full.is_symlink():
        raise ToolError(f"refuses a symlink: {path!r}")
    try:
        real = full.resolve(strict=True)
    except OSError as e:
        raise ToolError(f"cannot resolve {path!r}: {e}") from e
    try:
        real.relative_to(root)
    except ValueError as e:
        raise ToolError(f"{path!r} resolves outside the repository") from e
    return real


def passes_through_link(repo_root, path):
    root = repo_root.resolve()
    try:
        return (root / path).resolve() != root / path
    except (OSError, RuntimeError):
        return True


def modifiable_tests(repo_root, issue_paths):
    return frozenset(tester_modifiable_paths(split_issue_paths(issue_paths), BASE_REV, cwd=repo_root))


def validate_write_path(repo_root, path, own=frozenset(), modifiable=frozenset()):
    reason = unsafe(path)
    if reason:
        return f"bad path {path!r}: {reason}"
    if not WRITE_GLOB.matches(path):
        return f"write outside app/src/test/**: {path!r}"
    if passes_through_link(repo_root, path):
        return f"refuses a path through a link: {path!r}"
    if path not in own | modifiable and (repo_root / path).exists():
        return f"refuses to overwrite an existing file: {path!r}"
    return None


def read_file(repo_root, path):
    err = validate_read_path(path)
    if err:
        raise ToolError(err)
    full = resolve_contained(repo_root, path)
    if not full.is_file():
        raise ToolError(f"no such file: {path!r}")
    return full.read_text(encoding="utf-8", errors="replace")[:MAX_FILE_BYTES]


def list_files(repo_root, path):
    err = validate_read_path(path)
    if err:
        raise ToolError(err)
    base = resolve_contained(repo_root, path)
    if not base.is_dir():
        raise ToolError(f"no such directory: {path!r}")
    root = repo_root.resolve()
    out = []
    for p in base.rglob("*"):
        if p.is_symlink() or not p.is_file():
            continue
        try:
            real = p.resolve(strict=True)
            real.relative_to(root)
        except (OSError, ValueError):
            continue
        out.append(str(p.relative_to(repo_root)).replace("\\", "/"))
    return sorted(out)


def write_file(repo_root, path, content, own=frozenset(), modifiable=frozenset()):
    err = validate_write_path(repo_root, path, own, modifiable)
    if err:
        raise ToolError(err)
    full = repo_root / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(content, encoding="utf-8")
    return f"wrote {path} ({len(content)} bytes)"


def keep_tail(stream, tail):
    with stream:
        for chunk in iter(lambda: stream.read1(READ_CHUNK_BYTES), b""):
            tail += chunk
            del tail[:-OUTPUT_TAIL_BYTES]


def signal_tree(proc, signum):
    if not hasattr(os, "killpg"):
        proc.send_signal(signum)
        return
    try:
        os.killpg(proc.pid, signum)
    except ProcessLookupError:
        pass


def stop_tree(proc):
    signal_tree(proc, signal.SIGTERM)
    try:
        proc.wait(STOP_GRACE_S)
    except subprocess.TimeoutExpired:
        pass
    signal_tree(proc, KILL_SIGNAL)
    try:
        proc.wait(KILL_WAIT_S)
    except subprocess.TimeoutExpired as e:
        raise ToolError("the maven sandbox could not be stopped") from e


def drained(readers):
    for reader in readers:
        reader.join(DRAIN_TIMEOUT_S)
    return not any(reader.is_alive() for reader in readers)


def as_text(tail):
    return bytes(tail).decode("utf-8", errors="replace").replace("\r\n", "\n")[-OUTPUT_TAIL_CHARS:]


def run_keeping_tail(command, cwd, env, timeout):
    proc = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True)
    tails = bytearray(), bytearray()
    readers = [threading.Thread(target=keep_tail, args=pair, daemon=True)
               for pair in zip((proc.stdout, proc.stderr), tails)]
    for reader in readers:
        reader.start()
    try:
        proc.wait(timeout)
    except BaseException:
        try:
            stop_tree(proc)
        finally:
            drained(readers)
        raise
    if not drained(readers):
        signal_tree(proc, KILL_SIGNAL)
        raise ToolError("the maven sandbox output did not close, so there is no test result")
    return subprocess.CompletedProcess(command, proc.returncode, *map(as_text, tails))


def sandbox_command(repo_root, args):
    if SANDBOX.resolve().is_relative_to(pathlib.Path(repo_root).resolve()):
        raise ToolError("the maven sandbox wrapper resolves inside the checkout")
    return [str(SANDBOX), *args]


def run_mvn(repo_root, args):
    err = validate_mvn_args(args)
    if err:
        raise ToolError(err)
    command = sandbox_command(repo_root, args)
    env = {k: v for k, v in os.environ.items() if k not in SCRUBBED_ENV_KEYS}
    try:
        proc = run_keeping_tail(command, repo_root, env, MVN_TIMEOUT_S)
    except subprocess.TimeoutExpired as e:
        raise ToolError(f"mvn timed out after {MVN_TIMEOUT_S}s") from e
    except OSError as e:
        raise ToolError("the maven sandbox could not start") from e
    if proc.returncode == DOCKER_FAILED:
        raise ToolError("the maven sandbox could not start")
    if proc.returncode in LIMIT_EXITS:
        raise ToolError("mvn hit the sandbox time or memory limit, so there is no test result")
    return {"exit_code": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


DISPATCH = {"read_file": read_file, "list_files": list_files, "write_file": write_file, "run_mvn": run_mvn}


def call_tool(repo_root, name, args, written=frozenset(), modifiable=frozenset()):
    fn = DISPATCH.get(name)
    if fn is None:
        raise ToolError(f"unknown tool: {name!r}")
    if name == "write_file":
        args = {**args, "own": written, "modifiable": modifiable}
    return fn(repo_root, **args)


class TestsIncomplete(Exception):
    def __init__(self, findings, transcript, counts):
        super().__init__("; ".join(f"{f.path}: {f.detail}" for f in findings))
        self.transcript = transcript
        self.counts = counts


class CompletionCheck:
    mvn_runs = 0

    def __init__(self, modifiable=frozenset()):
        self.modifiable = modifiable

    def __call__(self, repo_root, written):
        findings = (methodless_test_files(repo_root, written - self.modifiable, exempt_stubs=True)
                    + dropped_test_methods(repo_root, written & self.modifiable)
                    + compile_findings(repo_root))
        self.mvn_runs += 1
        return findings


def dropped_test_methods(repo_root, paths):
    drops = ((path, method_count_drop(path, BASE_REV, (repo_root / path).read_text(encoding="utf-8"), cwd=repo_root))
             for path in sorted(paths))
    return [Finding(path, TEST_METHOD_DROPPED, detail) for path, detail in drops if detail]


def compile_findings(repo_root):
    try:
        result = run_mvn(repo_root, list(TEST_COMPILE_ARGS))
    except ToolError as e:
        raise InfraFailure(f"tester: test-compile could not run: {e}") from e
    if result["exit_code"] == 0:
        return []
    output = (result["stdout"] + result["stderr"])[-4000:]
    return [Finding("app/pom.xml", TEST_COMPILE_FAILED, f"test-compile failed (exit {result['exit_code']})", output)]


def rejection_message(findings):
    lines = ["You are not done. Fix these problems with the tools provided, then answer again:"]
    lines += [f"- {f.path}: {f.detail}" for f in findings]
    lines += [f.output for f in findings if f.output]
    return "\n".join(lines)


def msg_to_dict(msg):
    if hasattr(msg, "model_dump"):
        return msg.model_dump(exclude_none=True)
    return {"role": msg.get("role"), "content": msg.get("content"), "tool_calls": msg.get("tool_calls")}


def limit_reached(reason, pending, transcript, counts):
    if pending:
        return TestsIncomplete(pending, transcript, counts)
    return InfraFailure(reason)


class ChatSession:
    def __init__(self, system_prompt, model_args):
        import litellm
        self.litellm, self.model_args = litellm, model_args
        self.messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": BEGIN_MESSAGE}]

    def ask(self):
        # _skip_mcp_handler: litellm.completion() otherwise always imports its MCP handler when
        # tools is non-empty, even though we only use plain OpenAI-style function tools, no MCP -
        # and the mcp package isn't in tools/requirements-review.txt (proven live, run 44342754745:
        # ModuleNotFoundError: No module named 'mcp'). Confirmed in litellm 1.106.3's main.py.
        resp = with_backoff(lambda: self.litellm.completion(messages=self.messages, tools=TOOLS,
                                                            _skip_mcp_handler=True, **self.model_args),
                            self.model_args["model"])
        msg = msg_to_dict(resp.choices[0].message)
        self.messages.append(msg)
        return msg

    def add_user(self, message):
        self.messages.append(message)

    def add_tool_result(self, call_id, content):
        self.messages.append({"role": "tool", "tool_call_id": call_id, "content": content})


class ResponsesSession:
    def __init__(self, system_prompt, model_args):
        self.model, self.timeout = model_args["model"], model_args["timeout"]
        self.effort = model_args.get("extra_body", {}).get("reasoning_effort")
        self.send = responses_api.sender(model_args["api_base"], "responses", model_args["api_key"])
        self.items = [{"role": "system", "content": system_prompt}, {"role": "user", "content": BEGIN_MESSAGE}]

    def ask(self):
        body = {"model": self.model.removeprefix("openai/"), "input": self.items,
                "tools": [responses_api.function_tool(t) for t in TOOLS],
                "store": False, "include": ["reasoning.encrypted_content"]}
        if self.effort:
            body["reasoning"] = {"effort": self.effort}
        response = with_backoff(lambda: self.send(body, self.timeout), self.model)
        if response.get("status") != "completed":
            raise InfraFailure(f"tester: {self.model} answered with status {response.get('status')}")
        self.items += response["output"]
        calls = [{"id": c["call_id"], "function": {"name": c["name"], "arguments": c["arguments"]}}
                 for c in responses_api.function_calls(response)]
        return {"role": "assistant", "content": responses_api.output_text(response), "tool_calls": calls}

    def add_user(self, message):
        self.items.append(message)

    def add_tool_result(self, call_id, content):
        self.items.append({"type": "function_call_output", "call_id": call_id, "output": content})


SESSIONS = {"chat": ChatSession, "responses": ResponsesSession}


def run(system_prompt, model_args, repo_root, deadline, max_turns=MAX_TURNS, completion_check=None, api="chat",
        modifiable=frozenset()):
    """Drive the tool loop. Returns (final_text, transcript, counts); raises InfraFailure."""
    session = SESSIONS[api](system_prompt, model_args)
    transcript = [{"role": "system", "content": system_prompt}, {"role": "user", "content": BEGIN_MESSAGE}]
    counts = {"turns": 0, "tool_calls": 0, "files_written": 0, "mvn_runs": 0, "completion_rejections": 0,
              "own_file_rewrites": 0}
    written, pending, mvn_runs_by_tool = set(), [], 0
    for _ in range(max_turns):
        if time.monotonic() > deadline:
            raise limit_reached("tester: wall-clock limit reached before the model finished",
                                pending, transcript, counts)
        counts["turns"] += 1
        msg = session.ask()
        transcript.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            try:
                pending = completion_check(repo_root, written) if completion_check else []
            except OSError as e:
                raise InfraFailure(f"tester: completion check could not run: {type(e).__name__}") from e
            counts["mvn_runs"] = mvn_runs_by_tool + getattr(completion_check, "mvn_runs", 0)
            if not pending:
                return msg.get("content") or "", transcript, counts
            counts["completion_rejections"] += 1
            feedback = {"role": "user", "content": rejection_message(pending)}
            session.add_user(feedback)
            transcript.append(feedback)
            continue
        for call in calls:
            counts["tool_calls"] += 1
            name = call["function"]["name"] if isinstance(call, dict) else call.function.name
            raw_args = call["function"]["arguments"] if isinstance(call, dict) else call.function.arguments
            call_id = call["id"] if isinstance(call, dict) else call.id
            try:
                args = json.loads(raw_args or "{}")
                result = call_tool(repo_root, name, args, written, modifiable)
                if name == "write_file":
                    counts["files_written"] += 1
                    counts["own_file_rewrites"] += args["path"] in written
                    written.add(args["path"])
                if name == "run_mvn":
                    mvn_runs_by_tool += 1
                    counts["mvn_runs"] += 1
                content = result if isinstance(result, str) else json.dumps(result)
            except (ToolError, json.JSONDecodeError, TypeError, OSError, UnicodeError) as e:
                content = json.dumps({"error": str(e)})
            tool_msg = {"role": "tool", "tool_call_id": call_id, "content": content}
            session.add_tool_result(call_id, content)
            transcript.append({**tool_msg, "tool_name": name})
    raise limit_reached(f"tester: no result after {max_turns} turns", pending, transcript, counts)


def load_key_file(key_file, secret_name):
    """Read a model key from a file into os.environ[secret_name], then delete the file.

    The key must never reach this process via a workflow env: (Cowork A2): /proc/<pid>/environ
    reflects a process's environment as it was at exec(), for its whole life, no matter what
    os.environ is changed to afterward - so the only process ever exec'd with the key in its own
    env: must be an earlier, already-exited one. That process writes the key here instead.
    """
    key_path = pathlib.Path(key_file)
    os.environ[secret_name] = key_path.read_text(encoding="utf-8").strip()
    key_path.unlink()


def main(argv=None):
    import yaml
    p = argparse.ArgumentParser()
    p.add_argument("--prompt-file", required=True)
    p.add_argument("--charter", required=True)
    p.add_argument("--models-file", default="factory/models.yaml")
    p.add_argument("--out", required=True)
    p.add_argument("--repo-root", default=".")
    p.add_argument("--issue-paths", default="", help="comma-separated, from the issue's own Paths: line")
    p.add_argument("--key-file", help="file holding the model key; read once, then deleted. "
                                      "Required unless the key is already in the environment "
                                      "(only for local testing - never pass the key via env: in CI).")
    a = p.parse_args(argv)

    repo_root = pathlib.Path(a.repo_root).resolve()
    charter = yaml.safe_load(pathlib.Path(a.charter).read_text(encoding="utf-8"))
    max_minutes = (charter.get("limits") or {}).get("max_active_minutes", 20)
    models = yaml.safe_load(pathlib.Path(a.models_file).read_text(encoding="utf-8"))
    family = models["families"][models["roles"]["tester"]]
    if a.key_file:
        load_key_file(a.key_file, family["secret"])
    model_args = completion_args(family, os.environ)
    os.environ.pop(family["secret"], None)
    api = responses_api.tools_api(family)
    system_prompt = pathlib.Path(a.prompt_file).read_text(encoding="utf-8")
    modifiable = modifiable_tests(repo_root, a.issue_paths)

    print(f"tester: starting (model {model_args['model']}, {api} API, limit {max_minutes}m, "
          f"{len(modifiable)} existing test file(s) declared)")
    deadline = time.monotonic() + max_minutes * 60
    status, final_text, transcript, counts = "success", "", [], {}
    try:
        final_text, transcript, counts = run(system_prompt, model_args, repo_root, deadline,
                                             completion_check=CompletionCheck(modifiable), api=api,
                                             modifiable=modifiable)
    except TestsIncomplete as e:
        status, final_text, transcript, counts = "tests-incomplete", str(e), e.transcript, e.counts
    except InfraFailure as e:
        status, final_text = "infra-failure", str(e)
        print(f"tester: infra-failure: {type(e.__cause__ or e).__name__}")

    pathlib.Path(a.out).write_text(json.dumps({"final_text": final_text, "transcript": transcript}, indent=2))
    print(f"tester: turns={counts.get('turns', 0)} tool_calls={counts.get('tool_calls', 0)} "
          f"files_written={counts.get('files_written', 0)} mvn_runs={counts.get('mvn_runs', 0)} "
          f"completion_rejections={counts.get('completion_rejections', 0)} "
          f"own_file_rewrites={counts.get('own_file_rewrites', 0)}")
    print(f"tester: result={status}")
    return 0 if status == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
