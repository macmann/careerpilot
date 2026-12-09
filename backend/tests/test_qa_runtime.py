from app.qa_runtime import ChildDiagnostics, deployment_revision


def test_child_diagnostics_keep_only_fixed_stages_and_sanitized_errors():
    capture = ChildDiagnostics()
    capture.observe(b"password=example-private\nJOBROVO_QA_STAGE:playwright-")
    capture.observe(b"driver\n/app/qa-python/playwright/driver/node: error while loading ")
    capture.observe(b"shared libraries: libatomic.so.1: cannot open shared object file")
    assert capture.failure_stage == "playwright-driver"
    assert capture.detail == (
        "Playwright driver requires libatomic.so.1. Rebuild the QA image with libatomic1."
    )
    capture.observe(b"\nJOBROVO_QA_STAGE:unsanctioned\n" + b"x" * 8192)
    assert capture.failure_stage == "playwright-driver"
    assert len(capture.overlap) <= 512
    assert "example-private" not in capture.detail


def test_revision_prefers_commit_override_and_uses_baked_revision(tmp_path):
    revision = tmp_path / "revision"
    assert deployment_revision("", revision) == "unknown"
    revision.write_text("a" * 40 + "\n")
    assert deployment_revision("unknown", revision) == "a" * 40
    assert deployment_revision("ABCDEF1", revision) == "abcdef1"
    assert deployment_revision("feature-branch", revision) == "a" * 40
