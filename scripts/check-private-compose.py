"""Render both self-contained configurations with disposable values."""

import json
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
env = {
    "PATH": os.environ["PATH"],
    "APP_BASE_URL": "https://example.org",
    "APP_SECRET_KEY": "a" * 64,
    "ENCRYPTION_KEY": "b" * 44,
    "POSTGRES_PASSWORD": "c" * 32,
    "REDIS_PASSWORD": "d" * 32,
    "PRIVATE_BROWSER_KEY": "e" * 64,
}


def render(name):
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--env-file",
            "/dev/null",
            "-f",
            name,
            "config",
            "--format",
            "json",
        ],
        cwd=root,
        env=env,
        capture_output=True,
        check=True,
    )
    return json.loads(result.stdout)


subprocess.run(
    [sys.executable, "scripts/private-compose.py", "--check"], cwd=root, check=True
)
base = render("docker-compose.coolify.yml")
optional = render("docker-compose.coolify-browser.yml")
services = optional["services"]
assert set(services) == set(base["services"]) | {"private-browser"}
assert set(optional["volumes"]) == set(base["volumes"]) | {
    "browser-channel",
    "browser-profiles",
}
for name, s in services.items():
    assert not s.get("ports") and not s.get("privileged")
    assert not s.get("expose") or (name == "frontend" and s["expose"] == ["3000"])
    assert "private-browser" not in s.get("depends_on", {})
    if name in ("backend", "worker"):
        clean = {
            **s,
            "environment": {
                k: v
                for k, v in s["environment"].items()
                if not k.startswith(("APPLICANT_", "PRIVATE_BROWSER_"))
            },
            "volumes": [v for v in s["volumes"] if v["source"] != "browser-channel"],
        }
        assert clean == base["services"][name]
    elif name != "private-browser":
        assert s == base["services"][name]
    assert (
        s.get("environment", {}).get("APPLICATION_FIXTURE_ENABLED", "false") == "false"
    )
runtime = services["private-browser"]
assert runtime["network_mode"] == "none" and "networks" not in runtime
assert (
    runtime["cap_drop"] == ["ALL"]
    and runtime["user"] == "10001:10001"
    and runtime["read_only"]
)
assert "no-new-privileges:true" in runtime["security_opt"]
assert set(runtime["environment"]) == {
    "PRIVATE_BROWSER_KEY",
    "PRIVATE_BROWSER_HOST",
    "PRIVATE_BROWSER_DAYS",
    "PRIVATE_BROWSER_SHA256",
}
assert {v["source"] for v in runtime["volumes"]} == {
    "browser-channel",
    "browser-profiles",
}
backend = services["backend"]
assert backend["environment"]["PRIVATE_BROWSER_ENABLED"] == "false"
assert backend["environment"]["PRIVATE_BROWSER_EGRESS_VERIFIED"] == "false"
assert backend["environment"]["PRIVATE_BROWSER_USERS"] == ""
assert all(v in backend["volumes"] for v in base["services"]["backend"]["volumes"])
assert any(
    v["source"] == "browser-channel" and v["read_only"] for v in backend["volumes"]
)


for config in (base, optional):
    for name in ("backend", "worker"):
        gates = config["services"][name]["environment"]
        for operation in ("CONNECT", "VERIFIED", "TRANSFER", "SUBMIT"):
            assert gates["LEVER_" + operation] == "false"
        for pin in ("USER", "JOB", "IPV4"):
            assert not gates["LEVER_" + pin]
assert backend["environment"]["PRIVATE_BROWSER_CHALLENGE"] == "false"
for name in ("backend", "worker"):
    service = optional["services"][name]
    assert any(
        v["source"] == "browser-channel" and v["read_only"] for v in service["volumes"]
    )
    for gate in ("CONNECT", "VERIFIED", "TRANSFER", "SUBMIT", "AUTOPILOT"):
        assert service["environment"]["APPLICANT_" + gate] == "false"
print("Base and optional Coolify topology passed")
