"""Model roles and the security rules of the config file.

One TOML file describes every model Potator talks to, one table per role:
`[models.reader]` (the chat / role-play model behind the proxy), `[models.planner]` (optional) and
`[models.executor]` (the agent gear). Each role is any OpenAI-compatible endpoint: base_url, model, context,
max_tokens, api_key_env and an `extra` table of request parameters.

API keys NEVER live in the file: a role names the environment variable that holds its key (`api_key_env`)
and the key is read from the environment when a request is made. `check_no_secrets` refuses a file that
contains anything that looks like a key; its messages name the setting, never print the value."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import httpx

ROLES = ("reader", "planner", "executor")
ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")
# a setting whose NAME says it holds a secret (api_key_env / *_env are the allowed way to point at one)
SECRET_KEY = re.compile(r"(^|_)(api_?key|key|token|secret|password|passwd|authorization|bearer|credentials?)$", re.I)
# values that look like a key, whatever the setting is called
SECRET_VALUE = re.compile(
    r"sk-[A-Za-z0-9_\-]{12,}|\bBearer\s+\S{8,}|\b(ghp|gho|hf|xox[abprs])[_-][A-Za-z0-9]{10,}|AIza[0-9A-Za-z_\-]{20,}|://[^/\s:@]+:[^/\s@]+@|[?&](api_?key|key|token|access_token)=",
    re.I,
)
OPAQUE = re.compile(
    r"^(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9+=]{32,}$"
)  # 32+ letters/digits, no '-', '_', '.', '/' or ':' (hex / base64-like): a pasted key


class ConfigError(ValueError):
    """A problem in the config file or its environment, written to be read by a human."""


class ModelError(RuntimeError):
    """A model server did not answer a request; the message says what to check."""


def _walk(node, path=()):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _walk(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, path + (str(i),))
    else:
        yield path, node


def check_no_secrets(data: dict) -> None:
    """Raises ConfigError if the parsed config holds something that looks like a key / token / password."""
    for path, value in _walk(data):
        where = ".".join(path)
        name = path[-1] if path else ""
        if name.lower().endswith("_env"):
            if not isinstance(value, str) or (value and not ENV_NAME.match(value)) or OPAQUE.match(str(value)):
                raise ConfigError(
                    f"{where} must be the NAME of an environment variable (for example OPENROUTER_API_KEY), "
                    "not a key. The value you wrote is not shown. Export the key in your shell instead "
                    "(export NAME=...) and write only NAME here."
                )
            continue
        if SECRET_KEY.search(name) and isinstance(value, str) and value:
            raise ConfigError(
                f"{where} looks like a secret. Potator refuses to start with keys in the config file "
                "(it is easy to commit or share by accident). Remove it, export the key as an environment "
                'variable and point to it with api_key_env = "NAME_OF_THE_VARIABLE".'
            )
        if isinstance(value, str) and (SECRET_VALUE.search(value) or OPAQUE.match(value)):
            raise ConfigError(
                f"The value of {where} looks like an API key or a token. Potator refuses to start with "
                "keys in the config file. Remove it, export the key as an environment variable and use "
                'api_key_env = "NAME_OF_THE_VARIABLE". (The value is not shown.)'
            )


def server_root(base_url: str) -> str:
    """base_url without a trailing /v1 (llama.cpp serves /tokenize at the root)."""
    b = base_url.rstrip("/")
    return b[:-3] if b.endswith("/v1") else b


def env_key(api_key_env: str, what: str) -> str | None:
    """The key stored in the environment variable `api_key_env` ('' -> no key needed)."""
    if not api_key_env:
        return None
    val = os.environ.get(api_key_env, "")
    if not val:
        raise ConfigError(
            f"{what}: the environment variable {api_key_env} is not set (it should hold the API key). "
            f"Set it before starting Potator, e.g. `export {api_key_env}=...`."
        )
    return val


def auth_headers(api_key_env: str, what: str) -> dict:
    key = env_key(api_key_env, what)
    return {"Authorization": f"Bearer {key}"} if key else {}


@dataclass(frozen=True)
class Role:
    name: str
    base_url: str = ""  # up to and including the API version, e.g. http://localhost:11434/v1
    model: str = ""
    context: int = 0  # tokens; 0 = unknown
    max_tokens: int = 0  # reply cap; 0 = not set
    api_key_env: str = ""  # NAME of the environment variable with the key ("" = no key)
    extra: dict = field(default_factory=dict)  # extra request parameters (temperature, reasoning_effort, ...)
    enabled: bool = True
    tokenizer: str = "auto"  # reader only: "auto" | "llamacpp" | "estimate"
    token_margin: float = (
        0.30  # reader only: safety margin added to ESTIMATED token counts (0.30 = +30 %); exact counts get none
    )

    @property
    def chat_url(self) -> str:
        return self.base_url.rstrip("/") + "/chat/completions"

    @property
    def models_url(self) -> str:
        return self.base_url.rstrip("/") + "/models"

    @property
    def server_root(self) -> str:
        return server_root(self.base_url)

    def headers(self) -> dict:
        return auth_headers(self.api_key_env, f"[models.{self.name}]")

    def body(self, messages: list, **params) -> dict:
        """A chat request: model + max_tokens + the role's `extra`, under whatever the caller passes explicitly."""
        b = {"model": self.model, "messages": messages}
        if self.max_tokens:
            b["max_tokens"] = self.max_tokens
        b.update(self.extra)
        b.update({k: v for k, v in params.items() if v is not None})
        return b


def complete(
    role: Role, messages: list, tools: list | None = None, client: httpx.Client | None = None, **params
) -> dict:
    """One chat completion against `role`'s server (any OpenAI-compatible API). Returns the parsed JSON response."""
    body = role.body(messages, **params)
    if tools:
        body["tools"] = tools
    try:
        r = (client or httpx).post(role.chat_url, json=body, headers=role.headers(), timeout=600.0)
    except httpx.HTTPError as e:
        raise ModelError(
            f"models.{role.name}: cannot reach {role.base_url} ({type(e).__name__}). "
            "Is the server running? Run `potator check`."
        ) from e
    if r.status_code >= 400:
        hint = f" (check the key in ${role.api_key_env})" if r.status_code in (401, 403) and role.api_key_env else ""
        raise ModelError(f"models.{role.name}: HTTP {r.status_code} from {role.chat_url}{hint}: {r.text[:300]!r}")
    try:
        return r.json()
    except ValueError as e:
        raise ModelError(
            f"models.{role.name}: the server answered 200 with a body that is not JSON: {r.text[:200]!r}"
        ) from e


_ROLE_KEYS = {
    "enabled",
    "base_url",
    "model",
    "context",
    "max_tokens",
    "api_key_env",
    "extra",
    "tokenizer",
    "token_margin",
}


def parse_role(name: str, d: dict) -> Role:
    unknown = set(d) - _ROLE_KEYS
    if unknown:
        raise ConfigError(f"[models.{name}]: unknown setting(s) {sorted(unknown)}. Allowed: {sorted(_ROLE_KEYS)}.")
    for k, t in (
        ("base_url", str),
        ("model", str),
        ("api_key_env", str),
        ("tokenizer", str),
        ("context", int),
        ("max_tokens", int),
        ("enabled", bool),
        ("extra", dict),
        ("token_margin", (int, float)),
    ):
        if k in d and (not isinstance(d[k], t) or (t is not bool and isinstance(d[k], bool))):
            raise ConfigError(f"[models.{name}].{k} must be a {'number' if k == 'token_margin' else t.__name__}.")
    r = Role(name=name, **d)
    if r.enabled and not r.base_url.startswith(("http://", "https://")):
        raise ConfigError(
            f"[models.{name}].base_url must start with http:// or https:// (got {r.base_url!r}). "
            'Example: base_url = "http://localhost:11434/v1".'
        )
    if r.tokenizer not in ("auto", "llamacpp", "estimate"):
        raise ConfigError(f'[models.{name}].tokenizer must be "auto", "llamacpp" or "estimate".')
    if not 0 <= r.token_margin <= 2:
        raise ConfigError(f"[models.{name}].token_margin must be between 0 and 2 (0.30 = +30 %).")
    if r.context < 0 or r.max_tokens < 0 or (r.context and r.max_tokens >= r.context):
        raise ConfigError(
            f"[models.{name}]: context and max_tokens must be positive and max_tokens must be below context."
        )
    return r


def load_roles(data: dict, require_reader: bool = True) -> dict[str, Role]:
    """The roles of a parsed config. `reader` is required; `planner` and `executor` are only needed by the agent gear.
    planner.enabled = false (or no [models.planner]) means the agent gear runs without a planner."""
    models = data.get("models")
    if not isinstance(models, dict) or (require_reader and "reader" not in models):
        raise ConfigError(
            "The config needs a [models.reader] table (the chat model behind the proxy). See config.toml."
        )
    unknown = set(models) - set(ROLES)
    if unknown:
        raise ConfigError(f"Unknown model role(s) {sorted(unknown)}. Allowed: {list(ROLES)}.")
    return {n: parse_role(n, d) for n, d in models.items()}
