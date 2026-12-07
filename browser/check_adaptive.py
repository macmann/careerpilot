"""Run denial and step-limit checks with Browser Use and local Chromium."""

import asyncio

import fixture  # noqa: F401 - Initialize the fixture service before importing its router.
from adaptive import ControlledModel, inspect_layout


class UnapprovedModel(ControlledModel):
    def __init__(self, tool):
        self.tool = tool

    async def ainvoke(self, messages, output_format=None, **kwargs):
        from browser_use.llm.views import ChatInvokeCompletion

        value = {
            "memory": "",
            "action": [{self.tool: {"url": "http://backend:8000", "path": "/etc/passwd"}}],
        }
        return ChatInvokeCompletion(completion=output_format.model_validate(value), usage=None)


async def main():
    for tool in ("navigate", "upload_file", "submit"):
        assert await inspect_layout("contact", UnapprovedModel(tool)) == {
            "state": "blocked",
            "steps": 0,
        }
    assert await inspect_layout("multistep", ControlledModel(), max_steps=1) == {
        "state": "blocked",
        "steps": 1,
    }


if __name__ == "__main__":
    asyncio.run(main())
