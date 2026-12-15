"""Тесты доставки результата AsyncTask в главный поток (нужен PyQt5)."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt5.QtCore import QEventLoop, QThread, QTimer
    from PyQt5.QtWidgets import QApplication

    from astral_linux.controller import AsyncTask

    _QT_ERROR = None
except ImportError as exc:  # pragma: no cover - окружение без PyQt5
    _QT_ERROR = exc


@unittest.skipIf(_QT_ERROR is not None, f"PyQt5 недоступен: {_QT_ERROR}")
class AsyncTaskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _run_task(self, fn, timeout_ms: int = 8000):
        results = []
        threads = []
        loop = QEventLoop()

        def finish(kind, value):
            results.append((kind, value))
            threads.append(QThread.currentThread() is self.app.thread())
            loop.quit()

        task = AsyncTask(fn)
        task.done.connect(lambda value: finish("done", value))
        task.failed.connect(lambda message: finish("failed", message))
        task.start()
        QTimer.singleShot(timeout_ms, loop.quit)
        loop.exec_()
        task.wait(2000)
        return results, threads

    def test_result_is_delivered_in_main_thread(self):
        results, threads = self._run_task(lambda: 42)
        self.assertEqual(results, [("done", 42)])
        self.assertEqual(threads, [True])

    def test_error_is_delivered_in_main_thread(self):
        def boom():
            raise RuntimeError("boom")

        results, threads = self._run_task(boom)
        self.assertEqual(results, [("failed", "boom")])
        self.assertEqual(threads, [True])


if __name__ == "__main__":
    unittest.main()
