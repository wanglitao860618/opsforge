"""周期巡检调度器：纯标准库、任务函数由调用方注入。

本模块只负责「按固定间隔重复执行一个可调用任务」并记录每轮结果，
不直接依赖 inspectors / ssh（依赖铁律：core 不依赖上层）。真正的巡检动作
由 CLI 以 ``task`` 回调注入，便于单测时无需真实等待。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class CycleRecord:
    """单轮调度记录。"""

    cycle: int
    started_at: str
    ok: bool
    result: Any = None
    error: str | None = None


class Scheduler:
    """按固定间隔执行任务的调度器（单线程循环）。

    Args:
        interval_seconds: 两轮之间的等待秒数（可为 0，用于测试）。
        task: 无参可调用对象；每轮执行一次，返回值写入 CycleRecord.result。
        max_cycles: 最多执行轮数；None 表示不限（常驻模式）。
        sleep: 等待函数，默认 ``time.sleep``，测试可注入空函数避免真实等待。
        on_cycle: 每轮结束后的回调 ``(record) -> None``，用于打印进度日志。
    """

    def __init__(
        self,
        interval_seconds: float,
        task: Callable[[], Any],
        *,
        max_cycles: int | None = None,
        sleep: Callable[[float], None] = time.sleep,
        on_cycle: Callable[[CycleRecord], None] | None = None,
    ) -> None:
        if interval_seconds < 0:
            raise ValueError("interval_seconds 不能为负数")
        if max_cycles is not None and max_cycles < 1:
            raise ValueError("max_cycles 必须 >= 1 或为 None")
        self.interval_seconds = interval_seconds
        self.task = task
        self.max_cycles = max_cycles
        self._sleep = sleep
        self._on_cycle = on_cycle

    def run(self, stop_event: threading.Event | None = None) -> list[CycleRecord]:
        """开始循环；``stop_event`` 被置位时在本轮结束后退出。

        任务抛出的异常会被捕获并记入 ``CycleRecord.error``，不中断后续轮次。
        """
        records: list[CycleRecord] = []
        cycle = 0
        while stop_event is None or not stop_event.is_set():
            cycle += 1
            started = datetime.now().isoformat(timespec="seconds")
            try:
                result = self.task()
                record = CycleRecord(cycle=cycle, started_at=started, ok=True, result=result)
            except Exception as exc:  # noqa: BLE001 - 单轮失败不得终止常驻调度
                record = CycleRecord(
                    cycle=cycle, started_at=started, ok=False, error=f"{type(exc).__name__}: {exc}"
                )
            records.append(record)
            if self._on_cycle is not None:
                self._on_cycle(record)
            if self.max_cycles is not None and cycle >= self.max_cycles:
                break
            if stop_event is not None:
                if stop_event.wait(self.interval_seconds):
                    break
            else:
                self._sleep(self.interval_seconds)
        return records


__all__ = ["CycleRecord", "Scheduler"]
