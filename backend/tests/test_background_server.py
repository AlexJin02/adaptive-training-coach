import subprocess
from unittest.mock import Mock

import pytest

from app import background_server


@pytest.fixture
def built_app(tmp_path, monkeypatch):
    backend = tmp_path / "backend"
    frontend = tmp_path / "frontend" / "dist"
    backend.mkdir()
    frontend.mkdir(parents=True)
    (frontend / "index.html").write_text("<html>Coach</html>")
    monkeypatch.setattr(background_server, "BACKEND_DIR", backend)
    monkeypatch.setattr(background_server, "LOG_PATH", backend / "data" / "app.log")


def test_start_reuses_healthy_server_without_creating_a_duplicate(monkeypatch):
    spawn = Mock(side_effect=AssertionError("Must not start a second server"))
    monkeypatch.setattr(background_server, "healthy", lambda: True)
    monkeypatch.setattr(background_server.subprocess, "Popen", spawn)
    background_server.start()
    spawn.assert_not_called()


def test_background_start_detaches_terminal_and_waits_for_readiness(built_app, monkeypatch):
    health = Mock(side_effect=[False, True])
    process = Mock(pid=123)
    process.poll.return_value = None
    spawn = Mock(return_value=process)
    monkeypatch.setattr(background_server, "healthy", health)
    monkeypatch.setattr(background_server.subprocess, "Popen", spawn)
    background_server.start()
    options = spawn.call_args.kwargs
    assert options["start_new_session"] is True
    assert options["close_fds"] is True
    assert options["stdin"] == subprocess.DEVNULL
    assert options["stdout"].name == str(background_server.LOG_PATH)
    assert options["stderr"] == subprocess.STDOUT
    assert health.call_count == 2
    process.terminate.assert_not_called()


def test_failed_start_is_not_reported_as_running(built_app, monkeypatch, capsys):
    process = Mock()
    process.poll.return_value = 1
    monkeypatch.setattr(background_server, "healthy", lambda: False)
    monkeypatch.setattr(background_server.subprocess, "Popen", Mock(return_value=process))
    with pytest.raises(RuntimeError, match="exited during startup"):
        background_server.start()
    assert "running" not in capsys.readouterr().out


def test_unready_process_is_stopped_instead_of_left_behind(built_app, monkeypatch):
    process = Mock()
    monkeypatch.setattr(background_server, "healthy", lambda: False)
    monkeypatch.setattr(background_server.subprocess, "Popen", Mock(return_value=process))
    with pytest.raises(RuntimeError, match="did not become ready"):
        background_server.start(timeout=0)
    process.terminate.assert_called_once()
    process.wait.assert_called_once_with(timeout=5)
