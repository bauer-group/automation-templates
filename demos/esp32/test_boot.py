"""Starts the firmware in the simulator and reads its serial output.

The workflow runs this file with pytest-embedded and sets FIRMWARE_VERSION, FIRMWARE_TARGET
and FIRMWARE_CONFIG. No test names a chip, so the file works for all of them. The same test
runs on a real board: pytest --embedded-services esp,idf --target esp32c3 test_boot.py
"""
import os
import re

from pytest_embedded import Dut


def test_boot(dut: Dut) -> None:
    # Without the variable, as in a run by hand, any version is right.
    version = re.escape(os.environ.get("FIRMWARE_VERSION", "")) or r"\S+"
    dut.expect(rf"demo {version}\r?\n", timeout=30)
    dut.expect_exact("DEMO_READY count=5", timeout=5)
