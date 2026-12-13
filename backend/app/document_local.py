"""Run untrusted document operations without exposing application credentials to the parser."""

import json
import os
import signal
import subprocess
import sys
from pathlib import Path


def run_local(path, mime, *, timeout=10, **options):
    env = {
        key: os.environ[key]
        for key in ("PATH", "TESSDATA_PREFIX", "LANG", "LD_LIBRARY_PATH")
        if key in os.environ
    }
    cwd = str(Path(__file__).resolve().parents[1])
    with subprocess.Popen(
        [sys.executable, "-m", "app.document_extract", str(path), mime, json.dumps(options)],
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
    ) as child:
        try:
            stdout, _ = child.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise ValueError("The document exceeded its local processing timeout") from None
        finally:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.communicate()
    try:
        result = json.loads(stdout)
    except ValueError:
        raise ValueError("The local document parser stopped before completing") from None
    if child.returncode or not isinstance(result, dict):
        raise ValueError(
            result.get("error", "Local document processing failed")
            if isinstance(result, dict)
            else "Local document processing failed"
        )
    return result
