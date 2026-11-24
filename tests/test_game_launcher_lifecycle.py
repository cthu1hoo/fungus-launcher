"""Direct tests for the process lifecycle of ``GameLauncher`` (CLEANUP.md 5.2).

These exist as the safety net for Phase 4: ``start()``, ``cleanup()`` and
``_kill_children()`` had no direct coverage, and Phase 4 rewrites how they get
their environment, who owns the watchdog, and where signal handlers are
installed.

The assertions deliberately look at the **environment handed to ``Popen``**, not
at ``os.environ``.  ``start()`` currently mutates ``os.environ`` and then copies
it; 4.1 replaces that with an explicit dict.  Asserting on the ``env=`` argument
pins the contract both implementations honour and ignores the mechanism.
"""

from __future__ import annotations

import logging
import os
import signal
from unittest.mock import MagicMock, patch

import pytest

from fungus.game_model import Game


# start() writes these into os.environ today, so a test that launches once
# pollutes every later launch in the same process.  4.1 removes the mutation;
# until then the suite has to undo it, which is itself evidence for the change.
LAUNCHER_CONTROLLED_KEYS = (
    "DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD", "__VK_LAYER_NV_OPTIMUS",
    "__GLX_VENDOR_LIBRARY_NAME", "GAMEID", "WINEPREFIX", "PROTONPATH",
    "PROTONFIXES_DISABLE", "UMU_LOG", "PROTON_LOG", "UMU_RUNTIME_UPDATE",
)


@pytest.fixture(autouse=True)
def clean_launcher_env():
    """Remove launcher-controlled variables for the duration of a test."""
    saved = {k: os.environ[k] for k in LAUNCHER_CONTROLLED_KEYS if k in os.environ}
    for key in saved:
        del os.environ[key]
    try:
        yield
    finally:
        for key in LAUNCHER_CONTROLLED_KEYS:
            os.environ.pop(key, None)
        os.environ.update(saved)


@pytest.fixture()
def game(tmp_path):
    """A game whose path and prefix really exist under a temp dir."""
    exe = tmp_path / "games" / "game.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("#!/bin/sh\n", encoding="utf-8")
    prefix = tmp_path / "prefix"
    prefix.mkdir()
    return Game(
        gameid="umu-4242",
        title="Lifecycle",
        path=str(exe),
        prefix=str(prefix),
        protonfix="umu-4242",
        runner="GE-Proton9-11",
    )


class FakePopen:
    """Stand-in for ``subprocess.Popen`` that records how it was called."""

    def __init__(self, cmd, **kwargs):
        self.cmd = cmd
        self.kwargs = kwargs
        self.pid = 4242
        self.stdout = MagicMock()
        self.stderr = MagicMock()

    def poll(self):
        return None


class Recorder:
    """Callback stand-in that records the argument tuple of every call."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def __call__(self, *args) -> None:
        self.calls.append(args)


def make_launcher(game, **callbacks):
    """Build a GameLauncher with ConfigManager stubbed out.

    *callbacks* are keyword names of :class:`LauncherCallbacks`.
    """
    from fungus.game_launcher import GameLauncher, LauncherCallbacks

    cfg = MagicMock()
    cfg.get_bool.return_value = False
    cfg.get.return_value = ""
    with patch("fungus.game_launcher.ConfigManager", return_value=cfg):
        return GameLauncher(game, igpu=False, callbacks=LauncherCallbacks(**callbacks))


def launch(game, *, runtime_ok=True, proton_ok=True, popen_error=None, **callbacks):
    """Run ``start()`` with validation and Popen stubbed; returns (handle, fake)."""
    launcher = make_launcher(game, **callbacks)

    popen_calls = {}

    def fake_popen(cmd, **kwargs):
        popen_calls["cmd"] = cmd
        popen_calls["kwargs"] = kwargs
        if popen_error is not None:
            raise popen_error
        return FakePopen(cmd, **kwargs)

    with (
        patch.object(launcher, "_check_steam_runtime", return_value=runtime_ok),
        patch.object(launcher, "_check_proton_path", return_value=proton_ok),
        patch("fungus.game_launcher.subprocess.Popen", side_effect=fake_popen),
    ):
        handle = launcher.start()

    return handle, popen_calls


class TestStartValidation:
    """``start()`` must bail out through the right callback, without spawning."""

    def test_steam_runtime_missing(self, game):
        splash_closed, missing = Recorder(), Recorder()
        handle, calls = launch(
            game,
            runtime_ok=False,
            on_splash_close=splash_closed,
            on_steam_runtime_missing=missing,
        )
        assert handle.process is None and handle.pid == 0
        assert splash_closed.calls == [()] and missing.calls == [()]
        assert "cmd" not in calls, "must not spawn when the runtime is missing"

    def test_proton_missing_with_no_proton_installed(self, game):
        splash_closed, missing = Recorder(), Recorder()
        with patch("fungus.game_launcher.has_proton_installed", return_value=False):
            handle, calls = launch(
                game,
                proton_ok=False,
                on_splash_close=splash_closed,
                on_proton_missing=missing,
            )
        assert handle.process is None
        assert splash_closed.calls == [()] and missing.calls == [()]
        assert "cmd" not in calls

    def test_proton_path_missing_with_proton_installed(self, game):
        path_missing = Recorder()
        with patch("fungus.game_launcher.has_proton_installed", return_value=True):
            handle, calls = launch(
                game,
                proton_ok=False,
                on_proton_path_missing=path_missing,
            )
        assert handle.process is None
        assert path_missing.calls == [("GE-Proton9-11",)], "the runner name must be reported"
        assert "cmd" not in calls

    def test_spawn_error_reports_and_returns_empty_handle(self, game):
        spawn_error = Recorder()
        handle, _ = launch(
            game,
            popen_error=FileNotFoundError("bwrap missing"),
            on_spawn_error=spawn_error,
        )
        assert handle.process is None and handle.pid == 0
        assert len(spawn_error.calls) == 1
        assert "bwrap missing" in spawn_error.calls[0][0]


class TestStartEnvironment:
    """The environment handed to ``Popen`` is the launch contract."""

    def test_umu_variables_are_passed_to_popen(self, game):
        _, calls = launch(game)
        env = calls["kwargs"]["env"]
        # GAMEID is "protonfix or gameid"; WINEPREFIX and PROTONPATH follow the game.
        assert env["GAMEID"] == "umu-4242"
        assert env["WINEPREFIX"] == game.prefix
        assert env["PROTONPATH"] == "GE-Proton9-11"
        assert env["UMU_RUNTIME_UPDATE"] == "0"

    def test_cwd_is_the_executable_directory(self, game):
        _, calls = launch(game)
        assert calls["kwargs"]["cwd"] == os.path.dirname(game.path)

    def test_discrete_gpu_values_are_applied(self, game):
        launcher = make_launcher(game)
        launcher.discrete_gpu = True
        with (
            patch.object(launcher, "_check_steam_runtime", return_value=True),
            patch.object(launcher, "_check_proton_path", return_value=True),
            patch("fungus.game_launcher.subprocess.Popen", side_effect=FakePopen),
        ):
            launcher.start()
        proc = launcher.process
        assert isinstance(proc, FakePopen)
        env = proc.kwargs["env"]
        assert env["DRI_PRIME"] == "1"
        assert env["__NV_PRIME_RENDER_OFFLOAD"] == "1"
        assert env["__VK_LAYER_NV_OPTIMUS"] == "NVIDIA_only"
        assert env["__GLX_VENDOR_LIBRARY_NAME"] == "nvidia"

    def test_discrete_gpu_off_leaves_prime_unset(self, game):
        _, calls = launch(game)
        env = calls["kwargs"]["env"]
        # discrete-gpu is off in this fixture, so the GPU offload variables must
        # stay empty rather than being forced on.
        assert env.get("DRI_PRIME", "") == ""
        assert env.get("__GLX_VENDOR_LIBRARY_NAME", "") == ""

    def test_protonfixes_disabled_for_non_numeric_gameid(self, game):
        game.protonfix = ""
        game.gameid = "some-title"
        _, calls = launch(game)
        assert calls["kwargs"]["env"]["PROTONFIXES_DISABLE"] == "1"

    def test_protonfixes_left_alone_for_numeric_gameid(self, game):
        game.protonfix = ""
        game.gameid = "12345"
        _, calls = launch(game)
        assert calls["kwargs"]["env"].get("PROTONFIXES_DISABLE", "") == ""

    def test_debug_logging_turns_on_umu_logging(self, game):
        root = logging.root.level
        logging.root.setLevel(logging.DEBUG)
        try:
            _, calls = launch(game)
        finally:
            logging.root.setLevel(root)
        env = calls["kwargs"]["env"]
        assert env["UMU_LOG"] == "debug"
        assert env["PROTON_LOG"] == "1"

    def test_start_does_not_mutate_the_process_environment(self, game):
        """4.1: the launcher keeps its decisions in a dict, not in os.environ."""
        before = dict(os.environ)
        launch(game)
        leaked = {k: v for k, v in os.environ.items() if before.get(k) != v}
        assert leaked == {}, f"start() leaked {leaked} into os.environ"

    def test_global_and_per_game_env_reach_the_sandbox(self, game):
        game.environment = ["CUSTOM_VAR=from-game", "OVERRIDE=2"]
        launcher = make_launcher(game)
        with (
            patch.object(launcher, "_check_steam_runtime", return_value=True),
            patch.object(launcher, "_check_proton_path", return_value=True),
            patch.object(launcher, "load_global_env", return_value={"GLOBAL_VAR": "1", "OVERRIDE": "1"}),
            patch("fungus.game_launcher.subprocess.Popen", side_effect=FakePopen),
        ):
            launcher.start()
        proc = launcher.process
        assert isinstance(proc, FakePopen)
        env = proc.kwargs["env"]
        assert env["GLOBAL_VAR"] == "1"
        assert env["CUSTOM_VAR"] == "from-game"
        assert env["OVERRIDE"] == "2", "per-game values must win over global ones"


class TestCleanup:
    """``cleanup()`` kills the tree, saves playtime, and picks one callback."""

    def test_success_calls_on_process_exit(self, game):
        exited, failed = Recorder(), Recorder()
        launcher = make_launcher(game, on_process_exit=exited, on_process_fail=failed)
        launcher.cleanup(0)
        assert exited.calls == [()] and failed.calls == []

    def test_failure_calls_on_process_fail_with_code(self, game):
        exited, failed = Recorder(), Recorder()
        launcher = make_launcher(game, on_process_exit=exited, on_process_fail=failed)
        launcher.cleanup(3)
        assert exited.calls == [] and failed.calls == [(3,)]

    def test_playtime_is_saved_under_the_gameid(self, game):
        saved = []
        stored = Game(gameid=game.gameid, title=game.title, playtime=100)
        library = MagicMock()
        library.load.return_value = stored
        library.save.side_effect = saved.append

        launcher = make_launcher(game)
        launcher.start_time = 0.0
        with patch("fungus.game_launcher.GameLibrary", return_value=library):
            launcher.cleanup(0)

        assert len(saved) == 1
        assert saved[0].playtime > 100, "playtime must accumulate"

    def test_playtime_survives_a_protonfix_gameid(self, game):
        """GAMEID is "protonfix or gameid"; the library key must still be gameid."""
        game.protonfix = "fix-me"
        looked_up = []
        library = MagicMock()
        library.load.side_effect = lambda gid: looked_up.append(gid) or None

        launcher = make_launcher(game)
        with patch("fungus.game_launcher.GameLibrary", return_value=library):
            launcher.cleanup(0)

        assert looked_up == [game.gameid]

    def test_playtime_failure_does_not_break_cleanup(self, game):
        exited = Recorder()
        launcher = make_launcher(game, on_process_exit=exited)
        with patch("fungus.game_launcher.GameLibrary", side_effect=OSError("disk gone")):
            launcher.cleanup(0)
        assert exited.calls == [()], "a playtime write error must not skip the callbacks"

    def test_cleanup_stops_the_watchdog(self, game):
        launcher = make_launcher(game)
        assert not launcher._cleanup_event.is_set()
        launcher.cleanup(0)
        assert launcher._cleanup_event.is_set()


class TestKillChildren:
    """``_kill_children()`` must SIGTERM first and SIGKILL stragglers."""

    def test_no_process_is_a_no_op(self, game):
        launcher = make_launcher(game)
        launcher._kill_children()  # must not raise

    def test_sigterm_then_sigkill_order(self, game):
        launcher = make_launcher(game)
        launcher.process = MagicMock()
        launcher.process.poll.return_value = None
        launcher.process.pid = 4242

        child = MagicMock()
        child.is_running.return_value = True
        child.status.return_value = "running"
        parent = MagicMock()
        parent.children.return_value = [child]
        parent.is_running.return_value = True
        parent.status.return_value = "running"

        with patch("fungus.game_launcher.psutil.Process", return_value=parent), \
             patch("fungus.game_launcher.time.sleep"):
            launcher._kill_children()

        parent.send_signal.assert_called_once_with(signal.SIGTERM)
        child.send_signal.assert_called_once_with(signal.SIGTERM)
        child.kill.assert_called_once()  # stragglers must be SIGKILLed

    def test_already_exited_process_is_not_signalled(self, game):
        launcher = make_launcher(game)
        launcher.process = MagicMock()
        launcher.process.poll.return_value = 0
        with patch("fungus.game_launcher.psutil.Process") as proc_cls:
            launcher._kill_children()
        proc_cls.assert_not_called()


class TestWatchdog:
    """The watchdog only acts on an exited process, and stops on request."""

    def test_loop_exits_when_cleanup_event_is_set(self, game):
        launcher = make_launcher(game)
        launcher._cleanup_event.set()
        launcher._watchdog_loop()  # returns immediately

    def test_running_process_is_left_alone(self, game):
        launcher = make_launcher(game)
        launcher.process = MagicMock()
        launcher.process.poll.return_value = None
        launcher.process.pid = 1

        with patch("fungus.game_launcher.psutil.Process") as proc_cls, \
             patch.object(launcher._cleanup_event, "wait", side_effect=[None, KeyboardInterrupt]):
            try:
                launcher._watchdog_loop()
            except KeyboardInterrupt:
                pass
        proc_cls.assert_not_called()

    def test_orphaned_process_is_killed(self, game):
        launcher = make_launcher(game)
        launcher.process = MagicMock()
        launcher.process.poll.return_value = 0
        launcher.process.pid = 4242

        orphan = MagicMock()
        orphan.is_running.return_value = True
        orphan.status.return_value = "running"
        orphan.pid = 4242

        with patch("fungus.game_launcher.psutil.Process", return_value=orphan), \
             patch.object(launcher._cleanup_event, "wait", side_effect=[None, KeyboardInterrupt]):
            try:
                launcher._watchdog_loop()
            except KeyboardInterrupt:
                pass

        orphan.kill.assert_called_once()


class TestSignalHandlerOwnership:
    """Signal handlers are process-wide, so the constructor must not set them (4.2)."""

    def test_constructor_does_not_touch_signal_handlers(self, game):
        with patch("fungus.game_launcher.signal.signal") as sig:
            make_launcher(game)
        assert sig.call_args_list == [], (
            "GameLauncher.__init__ must not register SIGUSR1/SIGTERM for the whole "
            "process; the entry point that owns the game decides that"
        )

    def test_start_does_not_touch_signal_handlers(self, game):
        with patch("fungus.game_launcher.signal.signal") as sig:
            launch(game)
        assert sig.call_args_list == []

    def test_install_signal_handlers_registers_both(self, game):
        from fungus.game_launcher import install_signal_handlers

        launcher = make_launcher(game)
        with patch("fungus.game_launcher.signal.signal") as sig:
            install_signal_handlers(launcher)

        registered = [call.args[0] for call in sig.call_args_list]
        assert registered == [signal.SIGUSR1, signal.SIGTERM]
        handlers = {call.args[0]: call.args[1] for call in sig.call_args_list}
        assert handlers[signal.SIGUSR1] == launcher.on_sigusr1
        assert handlers[signal.SIGTERM] == launcher.on_sigterm


class TestWatchdogOwnership:
    """The child watch owns the exit path; the watchdog is a post-spawn sweep (4.5)."""

    def _start(self, launcher):
        with (
            patch.object(launcher, "_check_steam_runtime", return_value=True),
            patch.object(launcher, "_check_proton_path", return_value=True),
            patch("fungus.game_launcher.subprocess.Popen", side_effect=FakePopen),
        ):
            return launcher.start()

    def test_constructor_does_not_start_the_watchdog(self, game):
        launcher = make_launcher(game)
        assert launcher._watchdog_thread is None, (
            "a thread that watches a process which does not exist yet is overhead"
        )

    def test_watchdog_starts_after_a_successful_spawn(self, game):
        launcher = make_launcher(game)
        handle = self._start(launcher)
        try:
            assert handle.process is not None
            thread = launcher._watchdog_thread
            assert thread is not None and thread.is_alive()
        finally:
            launcher._cleanup_event.set()

    def test_watchdog_never_starts_when_the_spawn_fails(self, game):
        launcher = make_launcher(game)
        with (
            patch.object(launcher, "_check_steam_runtime", return_value=True),
            patch.object(launcher, "_check_proton_path", return_value=True),
            patch("fungus.game_launcher.subprocess.Popen", side_effect=OSError("no bwrap")),
        ):
            handle = launcher.start()
        assert handle.process is None
        assert launcher._watchdog_thread is None

    def test_start_watchdog_is_idempotent(self, game):
        launcher = make_launcher(game)
        launcher._start_watchdog()
        first = launcher._watchdog_thread
        launcher._start_watchdog()
        assert launcher._watchdog_thread is first
        launcher._cleanup_event.set()
