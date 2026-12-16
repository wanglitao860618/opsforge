"""SSH 连接、远端执行与 SFTP 文件传输。

paramiko 是唯一可选依赖：模块导入时绝不抛错，保证 ``--help`` / ``config``
在未安装 paramiko 的环境仍可运行；只有真正发起 SSH 操作时才给出安装提示（架构 §2）。

StrictHostKey 策略（架构 §7）：
- ``yes`` → load_system_host_keys() + RejectPolicy()（严格，生产推荐）；
- ``no``（默认）→ AutoAddPolicy()。
"""

from __future__ import annotations

import posixpath
import stat as stat_module
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path
from typing import Any

from opsforge.core.credentials import redact
from opsforge.core.errors import ConfigError

try:  # 缺失时不阻断 import / --help / config
    import paramiko  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - 取决于运行环境是否安装
    paramiko = None  # type: ignore[assignment]


def _require_paramiko() -> Any:
    """返回 paramiko 模块；缺失时抛带安装命令的 ConfigError。"""
    if paramiko is None:
        raise ConfigError(
            "缺少可选依赖 paramiko，SSH 相关命令无法执行。"
            "请先运行: python -m pip install -r requirements.txt"
        )
    return paramiko


def ssh_connect(host: dict[str, Any], timeout: int = 10, strict: bool = False) -> Any:
    """建立 SSH 客户端连接（密钥认证优先于密码认证）。

    Args:
        host: :func:`opsforge.core.config.resolve_hosts` 归一化后的主机条目。
        timeout: 连接超时秒数。
        strict: 是否启用严格主机密钥校验。

    Raises:
        ConfigError: paramiko 缺失或主机既无 key_path 也无 password。
    """
    pmod = _require_paramiko()
    client = pmod.SSHClient()
    if strict:
        client.load_system_host_keys()
        client.set_missing_host_key_policy(pmod.RejectPolicy())
    else:
        client.set_missing_host_key_policy(pmod.AutoAddPolicy())

    kwargs: dict[str, Any] = {
        "hostname": host["host"],
        "port": int(host.get("port") or 22),
        "username": host.get("user") or "",
        "timeout": timeout,
        "allow_agent": False,
        "look_for_keys": False,
    }
    if host.get("key_path"):
        kwargs["key_filename"] = str(Path(host["key_path"]).expanduser())
        if host.get("passphrase"):
            kwargs["passphrase"] = host["passphrase"]
    elif host.get("password"):
        kwargs["password"] = host["password"]
    else:
        raise ConfigError(f"主机 {host.get('name', host['host'])} 未配置 password 或 key_path")
    client.connect(**kwargs)
    return client


def run_remote(client: Any, command: str, timeout: int = 30) -> dict[str, Any]:
    """在已连接客户端上执行一条命令，返回退出码与输出（UTF-8 容错解码）。"""
    stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
    try:
        out = stdout.read().decode("utf-8", "replace")
        err = stderr.read().decode("utf-8", "replace")
        code = stdout.channel.recv_exit_status()
    finally:
        stdin.close()
        stdout.close()
        stderr.close()
    return {"exit_code": code, "stdout": out, "stderr": err}


def execute_on_hosts(
    hosts: list[dict[str, Any]],
    command: str,
    cfg: dict[str, Any],
    connect_timeout: int = 10,
    exec_timeout: int = 30,
    parallel: int = 5,
    display_command: str | None = None,
) -> list[dict[str, Any]]:
    """在多台主机上执行命令；单台失败不影响其他主机（架构 §5.2 批量语义）。

    Args:
        hosts: 归一化主机列表。
        command: 真实命令（可能含凭据，不写入结果）。
        cfg: 全局配置，读取 strict_host_key。
        connect_timeout: SSH 连接超时。
        exec_timeout: 远端命令超时。
        parallel: 并发上限。
        display_command: 脱敏后的展示命令；为空时对 command 调用 redact()。

    Returns:
        HostResult 列表：host/target/ok/exit_code/stdout/stderr/error/elapsed_ms/command。
    """
    strict = bool(cfg.get("strict_host_key", False))
    shown = redact(display_command if display_command is not None else command)

    def one(host: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        base = {
            "host": host["name"],
            "target": host["host"],
            "command": shown,
        }
        try:
            with closing(ssh_connect(host, connect_timeout, strict)) as client:
                result = run_remote(client, command, exec_timeout)
            return {
                **base,
                "ok": result["exit_code"] == 0,
                "exit_code": result["exit_code"],
                "stdout": result["stdout"].rstrip(),
                "stderr": result["stderr"].rstrip(),
                "error": None,
                "elapsed_ms": int((time.perf_counter() - started) * 1000),
            }
        except Exception as exc:  # noqa: BLE001 - 汇总单主机故障，不让批量中断
            return {
                **base,
                "ok": False,
                "exit_code": None,
                "stdout": "",
                "stderr": "",
                "error": redact(f"{type(exc).__name__}: {exc}"),
                "elapsed_ms": int((time.perf_counter() - started) * 1000),
            }

    if len(hosts) == 1:
        return [one(hosts[0])]
    if not hosts:
        return []
    workers = max(1, min(parallel, len(hosts)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(one, host) for host in hosts]
        return [future.result() for future in as_completed(futures)]


def sftp_put(client: Any, local: str | Path, remote: str) -> list[str]:
    """递归上传本地文件/目录到远端，返回已上传的远端路径列表。"""
    src = Path(local).expanduser()
    if not src.exists():
        raise ConfigError(f"本地路径不存在: {src}")
    uploaded: list[str] = []

    def put_tree(sftp: Any, node: Path, dest: str) -> None:
        if node.is_dir():
            try:
                sftp.mkdir(dest)
            except OSError:  # 目录已存在，忽略
                pass
            for child in node.iterdir():
                put_tree(sftp, child, posixpath.join(dest, child.name))
        else:
            sftp.put(str(node), dest)
            uploaded.append(dest)

    with closing(client.open_sftp()) as sftp:
        put_tree(sftp, src, remote)
    return uploaded


def sftp_get(client: Any, remote: str, local: str | Path) -> list[str]:
    """递归下载远端文件/目录到本地，返回已下载到本地路径列表。"""
    dst = Path(local).expanduser()

    def get_tree(sftp: Any, src: str, target: Path) -> None:
        info = sftp.stat(src)
        if stat_module.S_ISDIR(info.st_mode):
            target.mkdir(parents=True, exist_ok=True)
            for child in sftp.listdir_attr(src):
                get_tree(sftp, posixpath.join(src, child.filename), target / child.filename)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            sftp.get(src, str(target))
            downloaded.append(str(target))

    downloaded: list[str] = []
    with closing(client.open_sftp()) as sftp:
        get_tree(sftp, remote, dst)
    return downloaded


def sftp_transfer_on_hosts(
    hosts: list[dict[str, Any]],
    cfg: dict[str, Any],
    connect_timeout: int,
    local: str | Path,
    remote: str,
    direction: str,
) -> list[dict[str, Any]]:
    """封装多主机 SFTP 传输；下载多主机时自动在本地路径下按别名分目录。"""
    if direction not in ("put", "get"):
        raise ConfigError(f"未知的传输方向: {direction}")
    strict = bool(cfg.get("strict_host_key", False))
    results: list[dict[str, Any]] = []
    for host in hosts:
        started = time.perf_counter()
        target_local = Path(local).expanduser()
        if direction == "get" and len(hosts) > 1:
            target_local = target_local / host["name"]
        try:
            with closing(ssh_connect(host, connect_timeout, strict)) as client:
                if direction == "put":
                    sftp_put(client, target_local, remote)
                else:
                    sftp_get(client, remote, target_local)
            results.append(
                {
                    "host": host["name"],
                    "target": host["host"],
                    "ok": True,
                    "action": direction,
                    "local": str(target_local),
                    "remote": remote,
                    "error": None,
                    "elapsed_ms": int((time.perf_counter() - started) * 1000),
                }
            )
        except Exception as exc:  # noqa: BLE001 - 单台失败不影响其他主机
            results.append(
                {
                    "host": host["name"],
                    "target": host["host"],
                    "ok": False,
                    "action": direction,
                    "local": str(target_local),
                    "remote": remote,
                    "error": redact(f"{type(exc).__name__}: {exc}"),
                    "elapsed_ms": int((time.perf_counter() - started) * 1000),
                }
            )
    return results


__all__ = [
    "ssh_connect",
    "run_remote",
    "execute_on_hosts",
    "sftp_put",
    "sftp_get",
    "sftp_transfer_on_hosts",
]
