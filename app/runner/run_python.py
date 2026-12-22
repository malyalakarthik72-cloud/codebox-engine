import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from typing import Any

from app.core.config import settings

DOCKER_IMAGE = "python:3.12-alpine"
CONTAINER_SANDBOX_DIR = "/sandbox"
CONTAINER_SOLUTION_PATH = f"{CONTAINER_SANDBOX_DIR}/solution.py"
CONTAINER_IDLE_SECONDS = "60"


def _read_stream_capped(stream: Any, limit: int, result_box: dict[str, Any]) -> None:
    chunks: list[bytes] = []
    total = 0
    exceeded = False
    chunk_size = 4096

    try:
        while True:
            data = stream.read(chunk_size)
            if not data:
                break
            remaining = limit - total
            if remaining > 0:
                to_keep = data[:remaining]
                chunks.append(to_keep)
                total += len(to_keep)
                if len(data) > remaining:
                    exceeded = True
            else:
                exceeded = True
    finally:
        try:
            stream.close()
        except OSError:
            pass

    result_box["data"] = b"".join(chunks)
    result_box["exceeded"] = exceeded


def _write_stdin(stream: Any, text: str) -> None:
    try:
        if text:
            stream.write(text.encode("utf-8"))
            stream.flush()
    except (BrokenPipeError, OSError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


def _inspect_oom_killed(container_name: str) -> bool:
    try:
        res = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.OOMKilled}}", container_name],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.returncode == 0 and res.stdout.strip().lower() == "true"
    except (subprocess.SubprocessError, OSError):
        return False


def _kill_container(container_name: str) -> None:
    try:
        subprocess.run(
            ["docker", "kill", container_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    except (subprocess.SubprocessError, OSError):
        pass


def _remove_container(container_name: str) -> None:
    try:
        subprocess.run(
            ["docker", "rm", "-f", container_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
    except (subprocess.SubprocessError, OSError):
        pass


class PythonSandbox:
    """Single hardened, detached container reused across test cases via docker exec."""

    def __init__(self, code: str) -> None:
        self.code = code
        self.container_name = f"judge-{uuid.uuid4()}"
        self.tmp_dir = ""
        self._cleaned_up = False

    def __enter__(self) -> "PythonSandbox":
        try:
            self.tmp_dir = tempfile.mkdtemp(prefix="judge-")
            solution_path = os.path.join(self.tmp_dir, "solution.py")

            with open(solution_path, "w", encoding="utf-8") as f:
                f.write(self.code)

            os.chmod(self.tmp_dir, 0o755)
            os.chmod(solution_path, 0o644)

            start_cmd = [
                "docker",
                "run",
                "-d",
                "--name",
                self.container_name,
                "--user",
                "65534:65534",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges",
                "--network",
                "none",
                "--dns",
                "127.0.0.1",
                "--dns-opt",
                "attempts:1",
                "--dns-opt",
                "timeout:1",
                "--read-only",
                "--memory",
                settings.exec_memory_limit,
                "--memory-swap",
                settings.exec_memory_limit,
                "--cpus",
                str(settings.exec_cpu_limit),
                "--pids-limit",
                str(settings.exec_pids_limit),
                "-v",
                f"{self.tmp_dir}:{CONTAINER_SANDBOX_DIR}:ro",
                DOCKER_IMAGE,
                "sleep",
                CONTAINER_IDLE_SECONDS,
            ]

            res = subprocess.run(
                start_cmd,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f"Failed to start sandbox container: {res.stderr.strip() or res.stdout.strip()}"
                )
            return self
        except Exception:
            self.cleanup()
            raise

    def run(
        self,
        stdin: str = "",
        timeout_ms: int = settings.exec_timeout_ms,
    ) -> dict[str, Any]:
        max_output_bytes = settings.exec_max_output_bytes
        timeout_seconds = (timeout_ms + settings.exec_startup_buffer_ms) / 1000.0

        exec_cmd = [
            "docker",
            "exec",
            "-i",
            self.container_name,
            "python3",
            "-u",
            CONTAINER_SOLUTION_PATH,
        ]

        stdout_box: dict[str, Any] = {"data": b"", "exceeded": False}
        stderr_box: dict[str, Any] = {"data": b"", "exceeded": False}
        timed_out = False

        start = time.perf_counter()
        proc = subprocess.Popen(
            exec_cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        stdin_thread = threading.Thread(
            target=_write_stdin, args=(proc.stdin, stdin), daemon=True
        )
        stdout_thread = threading.Thread(
            target=_read_stream_capped,
            args=(proc.stdout, max_output_bytes, stdout_box),
            daemon=True,
        )
        stderr_thread = threading.Thread(
            target=_read_stream_capped,
            args=(proc.stderr, max_output_bytes, stderr_box),
            daemon=True,
        )

        stdin_thread.start()
        stdout_thread.start()
        stderr_thread.start()

        try:
            proc.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_container(self.container_name)
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

        execution_time_ms = int((time.perf_counter() - start) * 1000)

        stdin_thread.join(timeout=2)
        stdout_thread.join(timeout=2)
        stderr_thread.join(timeout=2)

        exit_code = proc.returncode if proc.returncode is not None else -1
        stdout_text = stdout_box["data"].decode("utf-8", errors="replace")
        stderr_text = stderr_box["data"].decode("utf-8", errors="replace")
        output_limit_exceeded = bool(
            stdout_box["exceeded"] or stderr_box["exceeded"]
        )

        oom_killed = False
        if not timed_out and exit_code != 0:
            oom_killed = (
                exit_code == 137
                or "MemoryError" in stderr_text
                or _inspect_oom_killed(self.container_name)
            )

        return {
            "stdout": stdout_text,
            "stderr": stderr_text,
            "exit_code": exit_code,
            "timed_out": timed_out,
            "oom_killed": oom_killed,
            "output_limit_exceeded": output_limit_exceeded,
            "execution_time_ms": execution_time_ms,
        }

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        try:
            _remove_container(self.container_name)
        finally:
            if self.tmp_dir:
                shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.cleanup()


def run_python(
    code: str,
    stdin: str = "",
    timeout_ms: int = settings.exec_timeout_ms,
) -> dict[str, Any]:
    with PythonSandbox(code) as sandbox:
        return sandbox.run(stdin=stdin, timeout_ms=timeout_ms)
