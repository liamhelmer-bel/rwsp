"""Read-only operational preflight; never a benchmark or training feasibility test."""

from datetime import datetime, timezone
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

MAX_RESPONSE_BYTES = 1024 * 1024


def local_base_url(value: str) -> str:
    """Accept HTTP loopback literals only; never resolve user-controlled DNS."""
    parts = urlsplit(value)
    host = parts.hostname
    if host == "localhost":
        host = "127.0.0.1"
    try:
        local = ipaddress.ip_address(host or "").is_loopback
        port = 80 if parts.port is None else parts.port
    except ValueError:
        raise ValueError("base URL must use a loopback IP and valid port") from None
    if (parts.scheme != "http" or not local or parts.username is not None
            or parts.password is not None or parts.query or parts.fragment
            or parts.path.rstrip("/") != "/v1" or not 1 <= port <= 65535):
        raise ValueError("base URL must be http://<loopback>:<port>/v1 without credentials/query/fragment")
    authority = f"[{host}]" if ":" in host else host
    return f"http://{authority}:{port}/v1"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("endpoint redirect refused")


def request_json(url: str, timeout: float, payload: dict | None = None) -> dict:
    """Bound bytes and socket inactivity; the caller also bounds total worker time."""
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(url, data=body, headers={"Content-Type": "application/json"})
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("endpoint response exceeds 1 MiB")
    try:
        value = json.loads(raw)
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError("endpoint returned malformed JSON") from None
    if not isinstance(value, dict):
        raise ValueError("endpoint JSON must be an object")
    return value


def model_ids(response: dict) -> list[str]:
    data = response.get("data")
    if not isinstance(data, list) or not 1 <= len(data) <= 100:
        raise ValueError("models response needs 1..100 model records")
    ids = []
    for item in data:
        if (not isinstance(item, dict) or not isinstance(item.get("id"), str)
                or not item["id"].strip() or len(item["id"]) > 256):
            raise ValueError("model record requires a nonempty ID of at most 256 characters")
        ids.append(item["id"])
    return ids


def smoke_completion(base_url: str, timeout: float, model: str) -> None:
    response = request_json(base_url + "/chat/completions", timeout, {
        "model": model, "messages": [{"role": "user", "content": "Reply with OK."}],
        "max_tokens": 16, "temperature": 0, "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    })
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("completion response requires a choice")
    message = choices[0].get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str) or not message["content"].strip():
        raise ValueError("completion response requires nonempty message content")
    # Content, reasoning, usage and arbitrary endpoint metadata are not logged.


def endpoint_probe(base_url: str, timeout: float, smoke: bool, model: str | None) -> dict:
    """Check discovery and optionally one tiny, unscored completion."""
    result = {"status": "error", "models": [], "smoke": "not_requested"}
    try:
        base_url = local_base_url(base_url)
        result["models"] = model_ids(request_json(base_url + "/models", timeout))
        if model is not None and model not in result["models"]:
            raise ValueError("requested model is absent from endpoint discovery")
        if smoke:
            result["smoke"] = "error"
            selected = model or result["models"][0]
            smoke_completion(base_url, timeout, selected)
            result["smoke"] = "ok"
            result["smoke_model"] = selected
        result["status"] = "ok"
    except HTTPError as error:
        result["error"] = f"endpoint HTTP status {error.code}"
    except (URLError, TimeoutError, OSError, http.client.HTTPException):
        result["error"] = "endpoint network failure or socket timeout"
    except ValueError as error:
        result["error"] = str(error)
    return result


def bounded_probe(base_url: str, timeout: float, smoke: bool, model: str | None) -> dict:
    """A subprocess deadline bounds DNS-free connect, headers, reads and parsing together."""
    settings = json.dumps(dict(base_url=base_url, timeout=timeout, smoke=smoke, model=model))
    try:
        process = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve())], input=settings,
            capture_output=True, text=True, timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired:
        return {"status": "error", "error": "endpoint probe exceeded total wall-clock deadline"}
    if process.returncode:
        return {"status": "error", "error": "endpoint probe worker failed"}
    try:
        result = json.loads(process.stdout)
    except (ValueError, RecursionError):
        return {"status": "error", "error": "endpoint probe worker returned malformed output"}
    if not isinstance(result, dict) or result.get("status") not in ("ok", "error"):
        return {"status": "error", "error": "endpoint probe worker returned invalid result status"}
    return result


def resource_snapshot(disk_path: Path) -> dict:
    """Describe resources without importing frameworks, probing GPUs, or reading environment."""
    warnings = []
    memory = None
    try:
        fields = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        memory = {key: int(fields[name].split()[0]) * 1024 for key, name in
                  (("total_bytes", "MemTotal"), ("available_bytes", "MemAvailable"))}
    except (OSError, ValueError, KeyError, IndexError):
        warnings.append("Linux memory counters unavailable or malformed")
    disk = None
    try:
        usage = shutil.disk_usage(disk_path)
        disk = dict(total_bytes=usage.total, free_bytes=usage.free)
    except OSError:
        warnings.append("disk counters unavailable for requested path")
    if os.cpu_count() is None:
        warnings.append("logical CPU count unavailable")
    tools = {name: shutil.which(name) is not None for name in
             ("uv", "rocminfo", "rocm-smi", "nvidia-smi", "llama-server", "docker", "bwrap")}
    return {
        "cpu": {"architecture": platform.machine(), "logical_count": os.cpu_count()},
        "memory": memory, "disk": disk,
        "backend_indicators": {"cpu": True, "kfd_device_present": Path("/dev/kfd").exists(),
                               "dri_present": Path("/dev/dri").exists(), "tools_on_path": tools},
        "training_backend": "untested", "warnings": warnings,
    }


def doctor(base_url: str, timeout: float, smoke: bool, model: str | None, disk_path: Path) -> dict:
    if not math.isfinite(timeout) or not 0.1 <= timeout <= 60:
        raise ValueError("timeout must be finite and between 0.1 and 60 seconds")
    normalized = local_base_url(base_url)
    resources = resource_snapshot(disk_path)
    endpoint = bounded_probe(normalized, timeout, smoke, model)
    return {
        "schema_version": 1, "evidence": "operational_observation",
        "observed_utc": datetime.now(timezone.utc).isoformat(),
        "status": "ok" if endpoint["status"] == "ok" and not resources["warnings"] else "error",
        "endpoint": endpoint, "resources": resources,
        "limits": {"total_endpoint_seconds": timeout, "response_bytes": MAX_RESPONSE_BYTES,
                   "smoke_max_tokens": 16 if smoke else None},
    }


if __name__ == "__main__":
    print(json.dumps(endpoint_probe(**json.loads(sys.stdin.read()))))
