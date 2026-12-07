"""Exercise the isolated portal from inside its container with synthetic input."""

import argparse
import hashlib
import json
import os
import statistics
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

ORIGIN = "http://127.0.0.1:8090"
SECRET = os.environ["APP_SECRET_KEY"]


def request(path, method="GET", data=None, content_type="application/json", authenticated=True):
    headers = {"Content-Type": content_type}
    if authenticated:
        headers["Authorization"] = f"Bearer {SECRET}"
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    return urlopen(
        Request(ORIGIN + path, data=data, method=method, headers=headers), timeout=28
    ).read()


def expect_error(status, *args, **kwargs):
    try:
        request(*args, **kwargs)
    except HTTPError as error:
        assert error.code == status, error.read().decode()
    else:
        raise AssertionError(f"Expected HTTP {status}")


def send(path, identifier, data, vacancy="fixture-finance"):
    boundary = uuid4().hex
    fields = {
        "execution_id": str(identifier),
        "vacancy": vacancy,
        "full_name": "Léonie Example",
        "email": "leonie@example.com",
        "interview_available": "false",
    }
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode()
        for key, value in fields.items()
    ]
    parts.append(
        f'--{boundary}\r\nContent-Disposition: form-data; name="cv"; filename="synthetic-cv.pdf"\r\n'
        "Content-Type: application/pdf\r\n\r\n".encode()
        + data
        + b"\r\n"
    )
    content = b"".join(parts) + f"--{boundary}--\r\n".encode()
    return json.loads(request(path, "POST", content, f"multipart/form-data; boundary={boundary}"))


def review_smoke():
    identifier = uuid4()
    path = f"/v1/session/{identifier}"
    expect_error(403, path + "/start", "POST", {"vacancy": "review"}, authenticated=False)
    start = perf_counter()
    request(path + "/start", "POST", {"vacancy": "review"})
    image = request(path + "/frame")
    observed = perf_counter() - start
    assert image[:8] == b"\x89PNG\r\n\x1a\n"
    expect_error(409, path + "/input", "POST", {"key": "Tab"})
    request(path + "/takeover", "POST")
    request(path + "/input", "POST", {"key": "Tab"})
    request(path + "/input", "POST", {"text": "synthetic input"})
    request(path + "/pause", "POST")
    expect_error(409, path + "/input", "POST", {"key": "Tab"})
    request(path + "/resume", "POST")
    request(path + "/stop", "POST")
    request(path + "/profile", "DELETE")
    expect_error(404, path + "/frame")
    return round(observed, 3)


def benchmark(data, count, browser_count):
    digest = hashlib.sha256(data).hexdigest()
    results = {"api": [], "browser": []}
    first = None
    for index in range(count):
        mode = "browser" if index < browser_count else "api"
        path = "/v1/browser-apply" if mode == "browser" else "/v1/apply"
        identifier = uuid4()
        start = perf_counter()
        receipt = send(path, identifier, data)
        results[mode].append(perf_counter() - start)
        assert receipt["artifact_sha256"] == [digest], receipt
        assert json.loads(request(f"/v1/receipts/{identifier}")) == receipt
        first = first or (identifier, receipt)
    if first:
        identifier, receipt = first
        assert send("/v1/apply", identifier, data) == receipt
        try:
            send("/v1/apply", identifier, data + b"changed")
        except HTTPError as error:
            assert error.code == 409
        else:
            raise AssertionError("The fixture accepted different bytes for the same execution")
    return {
        label: {
            "count": len(times),
            "first_seconds": round(times[0], 3),
            "median_seconds": round(statistics.median(times), 3),
            "p95_seconds": round(sorted(times)[max(0, (len(times) * 95 + 99) // 100 - 1)], 3),
        }
        for label, times in results.items()
        if times
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cv", type=Path, required=True)
    parser.add_argument("--count", type=int, default=2)
    parser.add_argument("--browser-count", type=int, default=1)
    options = parser.parse_args()
    assert 1 <= options.count <= 100 and 0 <= options.browser_count <= options.count
    payload = options.cv.read_bytes()
    assert payload.startswith(b"%PDF-")
    print(
        json.dumps(
            {
                "review_start_and_frame_seconds": review_smoke(),
                "routes": benchmark(payload, options.count, options.browser_count),
            }
        )
    )
