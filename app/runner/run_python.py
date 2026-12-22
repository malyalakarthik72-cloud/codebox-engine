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
            timeout=10,
        )
    except (subprocess.SubprocessError, OSError):
        pass


def run_python(
    code: str,
    stdin: str = "",
    timeout_ms: int = settings.exec_timeout_ms,
) -> dict[str, Any]:
    container_name = f"judge-{uuid.uuid4()}"
    tmp_dir = tempfile.mkdtemp(prefix="judge-")
    solution_path = os.path.join(tmp_dir, "solution.py")

    max_output_bytes = settings.exec_max_output_bytes
    timeout_seconds = (timeout_ms + settings.exec_startup_buffer_ms) / 1000.0

    cmd = [
        "docker",
        "run",
        "-i",
        "--name",
        container_name,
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
        f"{tmp_dir}:/code:ro",
        DOCKER_IMAGE,
        "python3",
        "-u",
        "/code/solution.py",
    ]

    timed_out = False
    oom_killed = False
    output_limit_exceeded = False
    exit_code = -1
    stdout_text = ""
    stderr_text = ""
    execution_time_ms = 0

    try:
        with open(solution_path, "w", encoding="utf-8") as f:
            f.write(code)

        os.chmod(tmp_dir, 0o755)
        os.chmod(solution_path, 0o644)

        stdout_box: dict[str, Any] = {"data": b"", "exceeded": False}
        stderr_box: dict[str, Any] = {"data": b"", "exceeded": False}

        start = time.perf_counter()
        proc = subprocess.Popen(
            cmd,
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
            _kill_container(container_name)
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

        if not timed_out:
            oom_killed = _inspect_oom_killed(container_name)
    finally:
        _remove_container(container_name)
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return {
        "stdout": stdout_text,
        "stderr": stderr_text,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "oom_killed": oom_killed,
        "output_limit_exceeded": output_limit_exceeded,
        "execution_time_ms": execution_time_ms,
    }
