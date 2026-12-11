"""Stand-in for the `claude` and `codex` CLIs in tests. Behaviour is chosen by FAKE_MODE in
the prompt text (stdin), because the sandbox strips unknown environment variables.

It reports what it observed (argv, environment, working directory) so tests can assert the
sandbox rules: no API keys or app secrets in env, empty cwd, prompt only on stdin.
"""

import json
import os
import sys
import time

product, _, variant = sys.argv[1].partition("-")  # e.g. "claude" or "claude-signedout"
args = sys.argv[2:]

if args[:2] in (["auth", "status"], ["login", "status"]):
    if variant == "signedout":
        print("Not logged in", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai"}) if product == "claude"
          else "Logged in using ChatGPT")
    sys.exit(0)

prompt = sys.stdin.read()
observed = {
    "saw_api_key": any(k in os.environ for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY",
                                                 "CODEX_API_KEY")),
    "saw_app_secret": any(k in os.environ for k in ("DATABASE_URL", "SECRETS_KEY")),
    "cwd_files": sorted(os.listdir(".")),
    "argv_has_prompt_text": any("SECRET-JOB-TEXT" in a for a in args),
    "stdin_has_prompt_text": "SECRET-JOB-TEXT" in prompt,
}

if "FAKE_MODE=sleep" in prompt:
    time.sleep(30)

if product == "claude":
    if "FAKE_MODE=usage_limit" in prompt:
        print(json.dumps({"type": "result", "is_error": True,
                          "result": "Claude usage limit reached. Your limit resets at 5pm."}))
        sys.exit(1)
    if "FAKE_MODE=bad_output" in prompt:
        print(json.dumps({"type": "result", "is_error": False, "result": "not json"}))
        sys.exit(0)
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                      "result": "", "structured_output": observed,
                      "usage": {"input_tokens": 12, "output_tokens": 7},
                      "total_cost_usd": 0.01}))
    sys.exit(0)

# codex exec --json ... -o FILE -
out_file = args[args.index("-o") + 1]
print(json.dumps({"type": "thread.started"}))
if "FAKE_MODE=usage_limit" in prompt:
    print(json.dumps({"type": "turn.failed", "error": {"message": "You've hit your usage limit."}}))
    sys.exit(1)
with open(out_file, "w", encoding="utf-8") as f:
    json.dump(observed, f)
print(json.dumps({"type": "turn.completed",
                  "usage": {"input_tokens": 20, "cached_input_tokens": 0, "output_tokens": 9}}))
