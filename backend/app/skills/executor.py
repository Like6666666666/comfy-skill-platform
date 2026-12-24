"""Skill executors: Mock, ComfyUI API and safe CLI adapter."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

from app.providers.comfy import ComfyClientError, ComfyClientRouter
from app.providers.comfy.errors import ComfyTimeoutError

from .cli_adapter import build_cli_argv
from .errors import (
    SkillCanceledError,
    SkillExecutionError,
    SkillTimeoutError,
    SkillValidationError,
)
from .models import Skill
from .storage import WorkflowStorage

logger = logging.getLogger("app.skills.executor")


@dataclass
class ExecutionContext:
    job_id: str
    skill_id: str
    cancel_event: asyncio.Event
    timeout: int
    external_job_id: str | None = None
    heartbeat: Callable[[], Awaitable[None]] | None = None
    server_id: str | None = None


class SkillExecutor(Protocol):
    async def execute(
        self, skill: Skill, args: dict[str, Any], context: ExecutionContext
    ) -> list[dict[str, Any]]: ...

    async def cancel(self, job_id: str, *, server_id: str | None = None) -> None: ...


class MockSkillExecutor:
    """Deterministic executor for tests and environments without ComfyUI."""

    def __init__(
        self,
        *,
        scripted_results: dict[str, Any] | None = None,
        default_outputs: list[dict[str, Any]] | None = None,
        delay: float = 0.0,
    ) -> None:
        self.scripted_results = scripted_results or {}
        self.default_outputs = default_outputs
        self.delay = delay

    async def execute(
        self, skill: Skill, args: dict[str, Any], context: ExecutionContext
    ) -> list[dict[str, Any]]:
        if self.delay > 0:
            try:
                await asyncio.wait_for(context.cancel_event.wait(), timeout=self.delay)
            except asyncio.TimeoutError:
                pass
        if context.cancel_event.is_set():
            raise SkillCanceledError("Skill execution canceled")

        scripted = self.scripted_results.get(context.job_id)
        if scripted is not None:
            if isinstance(scripted, Exception):
                raise scripted
            return scripted if isinstance(scripted, list) else [scripted]
        if self.default_outputs is not None:
            return self.default_outputs
        return [{"type": "mock", "skill_id": skill.id, "args": args}]

    async def cancel(self, job_id: str, *, server_id: str | None = None) -> None:
        return None


class ComfySkillExecutor:
    """Execute a Skill through the existing ComfyClientRouter."""

    def __init__(self, router: ComfyClientRouter, storage: WorkflowStorage) -> None:
        self.router = router
        self.storage = storage

    @staticmethod
    def build_workflow(
        workflow: dict[str, Any],
        args: dict[str, Any],
        parameter_mapping: dict[str, Any] | None,
    ) -> dict[str, Any]:
        built = json.loads(json.dumps(workflow))
        if not parameter_mapping:
            return built

        for arg_name, target in parameter_mapping.items():
            if arg_name not in args:
                continue
            if isinstance(target, str):
                node_id, field_name = target.split(".", 1)
            elif isinstance(target, dict):
                node_id = str(target.get("node_id") or target.get("node"))
                field_name = str(target.get("field") or target.get("input"))
            else:
                raise SkillValidationError(f"Invalid parameter mapping for {arg_name}")
            node = built.get(node_id)
            if not isinstance(node, dict):
                raise SkillValidationError(f"Mapped ComfyUI node not found: {node_id}")
            inputs = node.setdefault("inputs", {})
            if not isinstance(inputs, dict):
                raise SkillValidationError(f"ComfyUI node inputs invalid: {node_id}")
            inputs[field_name] = args[arg_name]
        return built

    async def execute(
        self, skill: Skill, args: dict[str, Any], context: ExecutionContext
    ) -> list[dict[str, Any]]:
        if not skill.workflow_path:
            raise SkillExecutionError("Skill has no workflow_path")
        workflow = self.storage.read_workflow(skill.workflow_path)
        built_workflow = self.build_workflow(workflow, args, skill.parameter_mapping)
        client = await self.router.get_client(context.server_id or skill.server_id)

        try:
            submitted = await client.submit_workflow(built_workflow)
        except ComfyClientError as exc:
            raise SkillExecutionError(exc.message, details=exc.to_dict()) from exc
        context.external_job_id = submitted.job_id

        wait_task = asyncio.create_task(
            client.wait_for_job(submitted.job_id, timeout=context.timeout)
        )
        cancel_task = asyncio.create_task(context.cancel_event.wait())
        try:
            done, _ = await asyncio.wait(
                {wait_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED
            )
            if cancel_task in done:
                wait_task.cancel()
                try:
                    await client.cancel_job(submitted.job_id)
                except ComfyClientError:
                    logger.warning("Failed to cancel external ComfyUI job", exc_info=True)
                raise SkillCanceledError("Skill execution canceled")
            if wait_task in done:
                cancel_task.cancel()
                result = wait_task.result()
                if result.status == "failed":
                    raise SkillExecutionError(
                        (result.error or {}).get("message", "ComfyUI job failed"),
                        details=result.error,
                    )
                return [output.to_dict() for output in result.outputs]
            raise SkillTimeoutError("Skill execution timed out")
        except ComfyTimeoutError as exc:
            raise SkillTimeoutError(exc.message, details=exc.to_dict()) from exc
        except ComfyClientError as exc:
            raise SkillExecutionError(exc.message, details=exc.to_dict()) from exc
        finally:
            if not wait_task.done():
                wait_task.cancel()
            if not cancel_task.done():
                cancel_task.cancel()

    async def cancel(self, job_id: str, *, server_id: str | None = None) -> None:
        client = await self.router.get_client(server_id)
        await client.cancel_job(job_id)


class CliSkillExecutor:
    """Execute comfyui-skill-cli using a safe argv array."""

    def __init__(
        self,
        *,
        command: str = "comfyui-skill",
        env_allowlist: list[str] | None = None,
    ) -> None:
        self.command = command
        self.env_allowlist = env_allowlist or ["PATH", "HOME", "LANG", "LC_ALL", "TMPDIR"]
        self._processes: dict[str, asyncio.subprocess.Process] = {}

    def _filtered_env(self) -> dict[str, str]:
        return {key: os.environ[key] for key in self.env_allowlist if key in os.environ}

    async def execute(
        self, skill: Skill, args: dict[str, Any], context: ExecutionContext
    ) -> list[dict[str, Any]]:
        cli_skill_id = skill.name
        if skill.parameter_mapping and isinstance(skill.parameter_mapping.get("cli_skill_id"), str):
            cli_skill_id = skill.parameter_mapping["cli_skill_id"]
        argv = build_cli_argv(self.command, cli_skill_id, args, server_id=skill.server_id)

        process = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=self._filtered_env(),
            start_new_session=True,
        )
        self._processes[context.job_id] = process
        wait_task = asyncio.create_task(process.wait())
        cancel_task = asyncio.create_task(context.cancel_event.wait())
        timeout_task = asyncio.create_task(asyncio.sleep(context.timeout))
        try:
            done, _ = await asyncio.wait(
                {wait_task, cancel_task, timeout_task}, return_when=asyncio.FIRST_COMPLETED
            )
            if cancel_task in done:
                self._terminate_process(process)
                raise SkillCanceledError("Skill CLI execution canceled")
            if timeout_task in done:
                self._terminate_process(process)
                raise SkillTimeoutError("Skill CLI execution timed out")
            if wait_task in done:
                cancel_task.cancel()
                timeout_task.cancel()
                stdout, stderr = await process.communicate()
                if process.returncode != 0:
                    raise SkillExecutionError(
                        "comfyui-skill-cli failed",
                        details={"returncode": process.returncode, "stderr": stderr.decode(errors="replace")[:1000]},
                    )
                return self._parse_output(stdout)
            self._terminate_process(process)
            raise SkillTimeoutError("Skill CLI execution timed out")
        finally:
            for task in (wait_task, cancel_task, timeout_task):
                if not task.done():
                    task.cancel()
            self._processes.pop(context.job_id, None)

    @staticmethod
    def _parse_output(stdout: bytes) -> list[dict[str, Any]]:
        try:
            payload = json.loads(stdout.decode(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SkillExecutionError("CLI output is not valid JSON") from exc
        if isinstance(payload, dict):
            if payload.get("ok") is False:
                error = payload.get("error") or {}
                raise SkillExecutionError(
                    error.get("message", "comfyui-skill-cli returned an error"),
                    details=error if isinstance(error, dict) else {"raw": error},
                )
            data = payload.get("data", payload)
            if isinstance(data, list):
                return data
            return [data] if isinstance(data, dict) else [{"raw": data}]
        if isinstance(payload, list):
            return payload
        return [{"raw": payload}]

    @staticmethod
    def _terminate_process(process: asyncio.subprocess.Process) -> None:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            process.terminate()

    async def cancel(self, job_id: str, *, server_id: str | None = None) -> None:
        process = self._processes.get(job_id)
        if process is not None:
            self._terminate_process(process)


class SkillConcurrencyManager:
    def __init__(self) -> None:
        self._semaphores: dict[str, asyncio.Semaphore] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, skill_id: str, limit: int) -> asyncio.Semaphore:
        async with self._lock:
            semaphore = self._semaphores.get(skill_id)
            if semaphore is None:
                semaphore = asyncio.Semaphore(max(1, limit))
                self._semaphores[skill_id] = semaphore
        await semaphore.acquire()
        return semaphore

    def release(self, skill_id: str, semaphore: asyncio.Semaphore) -> None:
        semaphore.release()


class RetryPolicy:
    RETRYABLE_CODES = {"connection_failed", "rate_limited", "server_error", "job_timeout"}

    def __init__(self, max_attempts: int = 3, base_delay: float = 1.0, max_delay: float = 30.0) -> None:
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay

    def should_retry(self, error: Exception | dict[str, Any] | str | None, attempt: int) -> bool:
        if isinstance(error, str):
            code = error
        else:
            code = getattr(error, "code", None)
            if code is None and isinstance(error, dict):
                code = error.get("code")
        return attempt < self.max_attempts and code in self.RETRYABLE_CODES

    def delay(self, attempt: int) -> float:
        return min(self.base_delay * (2**attempt), self.max_delay)
