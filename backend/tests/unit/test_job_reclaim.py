import os
import subprocess

from app.jobs.worker import pid_is_alive, should_reclaim_running_job


def test_current_pid_is_alive():
    assert pid_is_alive(os.getpid()) is True


def test_dead_pid_is_not_alive():
    proc = subprocess.Popen(["sleep", "30"])
    proc.kill()
    proc.wait()
    assert pid_is_alive(proc.pid) is False


def test_reclaim_when_owner_pid_is_dead():
    assert (
        should_reclaim_running_job({"worker_pid": 999_999}, my_pid=os.getpid(), alive=lambda _pid: False)
        is True
    )


def test_do_not_reclaim_while_other_worker_is_alive():
    assert (
        should_reclaim_running_job({"worker_pid": 8}, my_pid=os.getpid(), alive=lambda _pid: True)
        is False
    )


def test_do_not_reclaim_job_owned_by_this_process():
    me = os.getpid()
    assert should_reclaim_running_job({"worker_pid": me}, my_pid=me, alive=lambda _pid: True) is False


def test_reclaim_running_job_with_no_pid_stamp():
    """Jobs claimed before pid stamping (or killed before stamp) are orphans."""
    assert should_reclaim_running_job({}, my_pid=os.getpid(), alive=lambda _pid: True) is True
