"""TCU-dialog helpers and the run watchdog (safe: nothing is running, so nothing is killed)."""
import time

from hecras_mcp import tcu


def test_find_tcu_windows_returns_a_list():
    wins = tcu.find_tcu_windows()
    assert isinstance(wins, list)
    for hwnd, pid, title in wins:
        assert isinstance(hwnd, int) and isinstance(pid, int) and "Terms and Conditions" in title


def test_watchdog_times_out_without_touching_pre_existing_processes():
    wd = tcu.RunWatchdog(accept=True, timeout_s=0.5, interval_s=0.1)
    wd.start()
    time.sleep(1.2)
    wd.stop()
    assert wd.timed_out is True
    assert any(e["event"] == "timeout" for e in wd.events)
    # nothing new was started, so nothing may have been targeted
    assert wd._new_pids() == []


def test_watchdog_stop_before_timeout():
    wd = tcu.RunWatchdog(accept=False, timeout_s=60, interval_s=0.1)
    wd.start()
    time.sleep(0.3)
    wd.stop()
    assert wd.timed_out is False and not [e for e in wd.events if e["event"] == "timeout"]


def test_ras_pids_is_a_list_of_ints():
    assert all(isinstance(p, int) for p in tcu.ras_pids())
