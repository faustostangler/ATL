"""Unit tests for `atl.atlas_synthesis.domain.events_analyzer`."""

from __future__ import annotations

import json
from typing import Any

from atl.atlas_synthesis.domain.events_analyzer import (
    CHANNEL_KINDS,
    DELIVERY_NOTICE,
    ORPHAN_STATES,
    analyze_commit_events,
)


def _mod(module_name: str, repo_path: str, source: str | None) -> dict[str, Any]:
    """Build a module input record for events analysis."""
    return {
        "module_name": module_name,
        "repo_path": repo_path,
        "source": source,
    }


def test_matches_producers_and_handlers_with_dto_and_undeclared_delivery() -> None:
    """Match literal event producers and handlers with DTO name and undeclared delivery."""
    pub_src = (
        "class OrderCreatedEvent:\n"
        "    order_id: str\n"
        "\n"
        "def create_order(bus) -> None:\n"
        '    bus.publish("order.created", OrderCreatedEvent(order_id="1"))\n'
    )
    sub_src = (
        "def register(bus) -> None:\n"
        '    @bus.subscribe("order.created")\n'
        "    def handle_order(event: OrderCreatedEvent) -> None:\n"
        "        pass\n"
    )
    emap = analyze_commit_events(
        [
            _mod("atl.pub", "src/atl/pub.py", pub_src),
            _mod("atl.sub", "src/atl/sub.py", sub_src),
        ]
    )

    assert emap["delivery_notice"] == DELIVERY_NOTICE
    assert len(emap["events"]) == 1
    evt = emap["events"][0]
    assert evt["name"] == "order.created"
    assert evt["channel_kind"] in CHANNEL_KINDS
    assert evt["dto_name"] == "OrderCreatedEvent"
    assert evt["orphan_state"] == "matched"
    assert evt["delivery_guarantee"] == "undeclared"
    assert evt["external_caveat"] == ""
    assert len(evt["producers"]) == 1
    assert len(evt["handlers"]) == 1
    assert emap["summary"] == {
        "total_events": 1,
        "matched_count": 1,
        "orphan_published_count": 0,
        "orphan_handled_count": 0,
        "unresolved_dynamic_count": 0,
    }


def test_orphan_published_and_handled_carry_external_caveat() -> None:
    """Attach external-repo caveat to orphan_published and orphan_handled events."""
    pub_src = (
        "def emit_only(emitter) -> None:\n"
        '    emitter.emit("invoice.issued", delivery_guarantee="at_least_once")\n'
    )
    sub_src = (
        "@app.on_event('startup')\n"
        "def on_start() -> None:\n"
        "    pass\n"
    )
    emap = analyze_commit_events(
        [
            _mod("atl.pub", "src/atl/pub.py", pub_src),
            _mod("atl.sub", "src/atl/sub.py", sub_src),
        ]
    )
    by_name = {e["name"]: e for e in emap["events"]}

    inv = by_name["invoice.issued"]
    assert inv["orphan_state"] == "orphan_published"
    assert inv["delivery_guarantee"] == "at_least_once"
    assert "external" in inv["external_caveat"].lower()

    startup = by_name["startup"]
    assert startup["channel_kind"] == "hook"
    assert startup["orphan_state"] == "orphan_handled"
    assert startup["delivery_guarantee"] == "undeclared"
    assert "external" in startup["external_caveat"].lower()

    assert emap["summary"]["orphan_published_count"] == 1
    assert emap["summary"]["orphan_handled_count"] == 1


def test_detects_cli_commands_routes_and_queues() -> None:
    """Detect `@app.command`, `@router.*` routes, and `Queue` producers/handlers."""
    src = (
        "from queue import Queue\n"
        "job_queue: Queue = Queue()\n"
        "\n"
        "@app.command()\n"
        "def sync() -> None:\n"
        "    job_queue.put('task')\n"
        "\n"
        "def worker() -> None:\n"
        "    job_queue.get()\n"
        "\n"
        '@router.get("/health")\n'
        "def health() -> dict:\n"
        '    return {"ok": True}\n'
    )
    emap = analyze_commit_events([_mod("atl.api", "src/atl/api.py", src)])
    by_name = {e["name"]: e for e in emap["events"]}

    assert by_name["sync"]["channel_kind"] == "command"
    assert by_name["sync"]["orphan_state"] == "orphan_handled"
    assert by_name["GET /health"]["channel_kind"] == "route"
    assert by_name["GET /health"]["orphan_state"] == "orphan_handled"
    assert by_name["job_queue"]["channel_kind"] == "queue"
    assert by_name["job_queue"]["orphan_state"] == "matched"


def test_detects_event_command_dto_calls_and_dynamic_topics() -> None:
    """Detect `*Event`/`*Command` dispatch calls and record dynamic topics."""
    src = (
        "class CreateUserCommand:\n"
        "    pass\n"
        "\n"
        "def send_cmd(bus, topic_var: str) -> None:\n"
        "    bus.dispatch(CreateUserCommand())\n"
        "    bus.publish(topic_var, {'x': 1})\n"
    )
    emap = analyze_commit_events([_mod("atl.cmd", "src/atl/cmd.py", src)])

    assert len(emap["events"]) == 1
    evt = emap["events"][0]
    assert evt["name"] == "CreateUserCommand"
    assert evt["channel_kind"] == "command"
    assert evt["dto_name"] == "CreateUserCommand"
    assert evt["orphan_state"] in ORPHAN_STATES
    assert emap["summary"]["unresolved_dynamic_count"] == 1
    assert emap["unresolved_dynamic"][0]["expression"] == "topic_var"


def test_empty_and_unparseable_sources_are_safe_and_deterministic() -> None:
    """Return deterministic empty map for empty or unparseable source inputs."""
    inputs = [
        _mod("atl.empty", "src/atl/empty.py", ""),
        _mod("atl.none", "src/atl/none.py", None),
        _mod("atl.bad", "src/atl/bad.py", "def broken(:\n"),
    ]
    emap1 = analyze_commit_events(inputs)
    emap2 = analyze_commit_events(inputs)
    assert emap1["events"] == []
    assert emap1["unresolved_dynamic"] == []
    assert emap1["delivery_notice"] == DELIVERY_NOTICE
    assert emap1["summary"] == {
        "total_events": 0,
        "matched_count": 0,
        "orphan_published_count": 0,
        "orphan_handled_count": 0,
        "unresolved_dynamic_count": 0,
    }
    assert json.dumps(emap1, sort_keys=True) == json.dumps(emap2, sort_keys=True)
