"""Adapter client interface and the deterministic mock adapter.

The mock adapter implements the same protocol surface as process adapters but
in-process, for fast, deterministic integration tests (ADR-0006 layer 2). It
models a tiny "save-compatible" game with quests, inventory, abilities and
crafting so full run pipelines can be exercised without Godot.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Protocol

from ..core.errors import AdapterError
from ..core.canonical import state_hash
from .protocol import (
    HelloResult,
    PROTOCOL_VERSION,
    validate_action_list,
    validate_hello_result,
    validate_observation_result,
)


class AdapterClient(Protocol):
    """Minimal surface the session layer needs from any adapter."""

    def hello(self) -> HelloResult: ...

    def request(self, method: str, params: dict[str, Any] | None = None,
                timeout: float | None = None) -> Any: ...

    def terminate(self) -> None: ...

    @property
    def log_path(self): ...


# ---------------------------------------------------------------------------
# Mock game state
# ---------------------------------------------------------------------------

MOCK_PROFILE = {
    "schema": "cl-game-profile/1",
    "game_id": "mock-game",
    "observation_schema": "mock-observations/1",
    "queries": [
        {"name": "quest_status", "kind": "path", "path": "quests.{quest_id}.status"},
        {"name": "ability_unlocked", "kind": "membership", "path": "abilities.unlocked"},
        {"name": "item_count", "kind": "path", "path": "inventory.items.{item_id}.count"},
    ],
    "set_paths": [{"pattern": "abilities.unlocked"}],
    "actions": [
        {"action_id": "explore", "description": "Explore the current area", "category": "move"},
        {"action_id": "collect_scrap", "description": "Collect scrap", "category": "gather"},
        {"action_id": "craft_coil", "description": "Craft a coil from 2 scrap",
         "category": "craft",
         "params": [{"name": "amount", "type": "integer", "required": False}]},
        {"action_id": "talk_ren", "description": "Talk to Engineer Ren", "category": "dialogue"},
        {"action_id": "restore_power", "description": "Restore reactor power",
         "category": "quest"},
        {"action_id": "save_game", "description": "Save the game", "category": "persistence"},
    ],
}

#: Set paths of the mock profile (abilities.unlocked is an unordered set);
#: used to canonicalise observation hashes recorded in session logs.
_MOCK_SET_PATHS = tuple(sp["pattern"] for sp in MOCK_PROFILE["set_paths"])


def initial_mock_state() -> dict[str, Any]:
    return {
        "quests": {
            "q_reactor": {"status": "active", "stage": 1},
            "q_comms": {"status": "locked"},
        },
        "inventory": {"items": {"scrap": {"count": 4}, "coil": {"count": 0}}},
        "abilities": {"unlocked": []},
        "world": {"regions": {"dock": {"accessible": True}, "lab": {"accessible": False}}},
        "energy": {"current": 80, "max": 100},
        "npc": {"dialogue": {"ren": {"stage": 0}}},
    }


class MockGameState:
    """Mutable state of the mock game, with the same semantic actions the
    demo game exposes (subset)."""

    def __init__(self, *, regressions: bool = False) -> None:
        self.state = initial_mock_state()
        self.regressions = regressions
        self.save_count = 0
        self.loaded_from: str | None = None

    def execute(self, action_id: str, params: dict[str, Any]) -> tuple[bool, str | None]:
        s = self.state
        if action_id == "explore":
            s["world"]["regions"]["lab"]["accessible"] = True
            s["energy"]["current"] = max(0, s["energy"]["current"] - 5)
            return True, None
        if action_id == "collect_scrap":
            s["inventory"]["items"]["scrap"]["count"] += 2
            return True, None
        if action_id == "craft_coil":
            amount = int(params.get("amount", 1))
            scrap = s["inventory"]["items"]["scrap"]["count"]
            if scrap < 2 * amount:
                return False, "not enough scrap"
            s["inventory"]["items"]["scrap"]["count"] -= 2 * amount
            s["inventory"]["items"]["coil"]["count"] += amount
            if s["inventory"]["items"]["coil"]["count"] >= 1:
                s["abilities"]["unlocked"] = sorted(
                    set(s["abilities"]["unlocked"]) | {"override"}
                )
            return True, None
        if action_id == "talk_ren":
            stage = s["npc"]["dialogue"]["ren"]["stage"]
            s["npc"]["dialogue"]["ren"]["stage"] = min(stage + 1, 3)
            if stage >= 1 and s["quests"]["q_reactor"]["status"] == "active":
                s["quests"]["q_comms"]["status"] = "active"
            return True, None
        if action_id == "restore_power":
            q = s["quests"]["q_reactor"]
            if q["status"] != "active":
                return False, "quest not active"
            if s["inventory"]["items"]["coil"]["count"] < 1:
                return False, "needs a coil"
            s["inventory"]["items"]["coil"]["count"] -= 1
            q["status"] = "completed"
            q["stage"] = 3
            if not self.regressions:
                # Regression variant: the scan ability is silently lost.
                s["abilities"]["unlocked"] = sorted(
                    set(s["abilities"]["unlocked"]) | {"scan"}
                )
            return True, None
        if action_id == "save_game":
            self.save_count += 1
            return True, None
        return False, f"unknown action: {action_id}"

    def observe(self) -> dict[str, Any]:
        return copy.deepcopy(self.state)

    def save_snapshot(self, path: Path) -> None:
        import json

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.state, sort_keys=True), encoding="utf-8")

    def load(self, path: str) -> None:
        self.loaded_from = path
        p = Path(path)
        if p.is_file():
            import json

            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict) and "quests" in data:
                    self.state = data
                    return
            except (json.JSONDecodeError, OSError):
                pass
        # Not a readable save: start fresh (regression builds reset progress).
        self.state = initial_mock_state()
        if self.regressions:
            self.state["quests"]["q_comms"] = {"status": "locked"}


class MockAdapter:
    """In-process adapter implementing the protocol surface directly.

    ``session_log`` (a :class:`~continuitylab.recording.writer.SessionLogWriter`)
    enables cl-session/1 semantic action logging (ADR 0008): every
    ``execute_action`` invocation is appended to the session log with its
    action id, params, resulting observation hash, step index and timestamp.
    The recorder injects the writer after the ``hello`` handshake (the meta
    and catalog records are written first); protocol semantics are unchanged —
    a session-logging failure never breaks ``execute_action`` (it is surfaced
    via ``events`` and the recorder's read-back count instead).
    """

    def __init__(
        self,
        *,
        regressions: bool = False,
        game_version: str = "mock-1.0",
        workdir: Path | None = None,
        session_log: Any = None,
        nondeterministic: bool = False,
        request_delay: float = 0.0,
    ) -> None:
        self.game = MockGameState(regressions=regressions)
        self.game_version = game_version
        self.workdir = Path(workdir) if workdir else None
        self.session_log = session_log
        self._terminated = False
        self.events: list[dict[str, Any]] = []
        # Test-support knobs (opt-in via version metadata; default behaviour is
        # unchanged):
        # * ``nondeterministic``: every ``observe_state`` carries a monotonic
        #   ``mock_tick`` counter, so repeated observations of the same state
        #   differ — used to exercise the determinism substrate (capability 9)
        #   without a game binary.
        # * ``request_delay``: seconds slept per request — used to make jobs
        #   slow enough to exercise cooperative cancellation deterministically.
        self.nondeterministic = nondeterministic
        self.request_delay = request_delay
        self._tick = 0

    @property
    def log_path(self):
        return None

    def hello(self) -> HelloResult:
        return validate_hello_result({
            "engine": {"name": "mock", "version": "1"},
            "game": {"id": "mock-game", "version": self.game_version},
            "save_schema_version": "1",
            "capabilities": {
                "checkpoint_restore": False,
                "migration": True,
                "action_enumeration": True,
                "state_hash": True,
            },
            "profile": MOCK_PROFILE,
            "protocol_version": PROTOCOL_VERSION,
        })

    def request(self, method: str, params: dict[str, Any] | None = None,
                timeout: float | None = None) -> Any:
        params = params or {}
        if self.request_delay > 0:
            import time

            time.sleep(self.request_delay)
        if method == "health":
            return {"status": "ok", "loaded": self.game.loaded_from is not None}
        if method == "load_save":
            self.game.load(str(params.get("path", "")))
            return {"state_hash": None, "migrated": False, "migration": None}
        if method == "migrate_save":
            return {
                "output_path": params.get("path", ""),
                "migration_report": {"steps": ["none"], "from": params.get("from_schema_version"),
                                     "to": params.get("to_schema_version")},
                "to_schema_version": params.get("to_schema_version", ""),
            }
        if method == "enumerate_actions":
            return {"actions": MOCK_PROFILE["actions"]}
        if method == "observe_state":
            observations = self.game.observe()
            if self.nondeterministic:
                self._tick += 1
                observations["mock_tick"] = self._tick
            return validate_observation_result({
                "schema": "cl-observation/1",
                "observations": observations,
            })
        if method == "execute_action":
            action_id = str(params.get("action_id", ""))
            raw_params = params.get("params", {})
            action_params = raw_params if isinstance(raw_params, dict) else {}
            ok, err = self.game.execute(action_id, action_params)
            result: dict[str, Any] = {
                "ok": ok,
                "error": err,
                "observation": self.game.observe() if ok else None,
            }
            if ok and action_id == "save_game" and self.workdir is not None:
                save_path = self.workdir / "saved_game.json"
                self.game.save_snapshot(save_path)
                result["save_path"] = str(save_path)
            self._log_session_action(action_id, action_params, result)
            return result
        if method == "checkpoint":
            raise AdapterError("mock adapter does not support checkpoints")
        if method == "restore_checkpoint":
            raise AdapterError("mock adapter does not support checkpoints")
        if method == "terminate":
            self._terminated = True
            return {"ok": True}
        raise AdapterError(f"mock adapter: unknown method {method!r}")

    def terminate(self) -> None:
        self._terminated = True

    # -- session logging (cl-session/1, ADR 0008) --------------------------------

    def _log_session_action(
        self, action_id: str, params: dict[str, Any], result: dict[str, Any]
    ) -> None:
        """Append this execute_action invocation to the session log, if enabled.

        Logging must never break the protocol: failures are recorded as events
        (the recorder's read-back count surfaces incomplete logs honestly).
        """
        if self.session_log is None:
            return
        observation_hash = None
        if result.get("ok") and isinstance(result.get("observation"), dict):
            observation_hash = state_hash(
                result["observation"], set_paths=_MOCK_SET_PATHS
            )
        try:
            self.session_log.record_action(
                action_id,
                params,
                observation_hash=observation_hash,
                ok=bool(result.get("ok")),
                error=result.get("error") if not result.get("ok") else None,
            )
        except Exception as exc:  # noqa: BLE001 - logging must not break protocol
            self.events.append({
                "event": "session_log_error",
                "data": {"message": str(exc), "action_id": action_id},
            })