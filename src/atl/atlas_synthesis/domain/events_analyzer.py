"""Deterministic AST-based Events, Queues & Handlers Map analyzer (`N4`).

Responsibility:
    Extract static event channels, topics, queues, CLI commands, HTTP routes,
    lifecycle hooks, producers, handlers, DTO names, orphan classifications,
    explicitly declared delivery guarantees, and unresolved dynamic channel
    expressions strictly from repository source ASTs.

Key dependencies:
    Standard library only (`ast`, `collections.abc`, `dataclasses`, `typing`).

Public exports:
    `DELIVERY_NOTICE`, `CHANNEL_KINDS`, `ORPHAN_STATES`, `EXTERNAL_CAVEAT`,
    `analyze_commit_events`.

Import side effects:
    None.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

DELIVERY_NOTICE: str = (
    "Delivery ordering, retry, and failure guarantees are shown only when explicitly declared."
)

CHANNEL_KINDS: tuple[str, ...] = (
    "event",
    "queue",
    "topic",
    "command",
    "route",
    "hook",
)

ORPHAN_STATES: tuple[str, ...] = (
    "matched",
    "orphan_published",
    "orphan_handled",
)

EXTERNAL_CAVEAT: str = (
    "Counterpart producers or handlers may live in external repositories "
    "or dynamic dispatch layers."
)

_PRODUCER_METHODS: frozenset[str] = frozenset({"publish", "emit", "dispatch", "send"})
_HANDLER_METHODS: frozenset[str] = frozenset(
    {"subscribe", "on_event", "on", "add_handler", "register_handler"}
)
_ROUTE_METHODS: frozenset[str] = frozenset(
    {"get", "post", "put", "delete", "patch", "options", "head", "route"}
)
_HANDLER_DECORATORS: frozenset[str] = frozenset({"subscribe", "on_event", "on", "hook", "receiver"})
_QUEUE_CONSTRUCTORS: frozenset[str] = frozenset(
    {"Queue", "LifoQueue", "PriorityQueue", "SimpleQueue", "asyncio.Queue", "queue.Queue"}
)
_DELIVERY_KWARGS: frozenset[str] = frozenset({"delivery_guarantee", "guarantee"})
_DYNAMIC_REASON = "Dynamic event or channel name cannot be resolved statically"


@dataclass(slots=True)
class _EventAccumulator:
    """Mutable accumulator for one discovered event/channel record."""

    event_id: str
    name: str
    channel_kind: str
    dto_name: str = ""
    producers: list[dict[str, Any]] = field(default_factory=list)
    handlers: list[dict[str, Any]] = field(default_factory=list)
    delivery_guarantee: str = "undeclared"


def _dotted_name(node: ast.AST) -> str | None:
    """Return dotted attribute chain for `Name`/`Attribute` nodes."""
    parts: list[str] = []
    cur: ast.AST | None = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def _safe_unparse(node: ast.AST) -> str:
    """Return bounded source text for an AST expression node."""
    try:
        text = ast.unparse(node)
    except Exception:
        return "<expr>"
    return text if len(text) <= 120 else text[:117] + "..."


def _extract_constants(tree: ast.Module) -> dict[str, str]:
    """Collect module-level string constants for literal channel resolution."""
    constants: dict[str, str] = {}
    for stmt in tree.body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
        ):
            constants[stmt.targets[0].id] = stmt.value.value
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.value is not None
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
        ):
            constants[stmt.target.id] = stmt.value.value
    return constants


def _detect_queue_vars(tree: ast.Module) -> set[str]:
    """Discover variable names bound to queue constructors or annotations."""
    queues: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Call):
                cname = _dotted_name(node.value.func) or ""
                if cname in _QUEUE_CONSTRUCTORS or cname.endswith(".Queue"):
                    queues.add(node.targets[0].id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            ann = _dotted_name(node.annotation) or ""
            if ann in _QUEUE_CONSTRUCTORS or ann.endswith("Queue"):
                queues.add(node.target.id)
            elif isinstance(node.value, ast.Call):
                cname = _dotted_name(node.value.func) or ""
                if cname in _QUEUE_CONSTRUCTORS or cname.endswith(".Queue"):
                    queues.add(node.target.id)
    return queues


def _extract_dto_name(node: ast.AST) -> str:
    """Extract `*Event` / `*Command` / DTO class name from an expression node."""
    if isinstance(node, ast.Call):
        name = (_dotted_name(node.func) or "").rsplit(".", 1)[-1]
        if name and name[0].isupper():
            return name
    if isinstance(node, ast.Name) and node.id.endswith(("Event", "Command", "Message")):
        return node.id
    return ""


def _extract_delivery_guarantee(call: ast.Call) -> str:
    """Extract explicitly declared delivery guarantee keyword argument when literal."""
    for kw in call.keywords:
        if (
            kw.arg in _DELIVERY_KWARGS
            and isinstance(kw.value, ast.Constant)
            and isinstance(kw.value.value, str)
        ):
            value = kw.value.value.strip()
            if value:
                return value
    return ""


def _resolve_channel_str(node: ast.AST, constants: Mapping[str, str]) -> str | None:
    """Resolve literal or module-constant string channel name."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in constants:
        return constants[node.id]
    return None


def _get_or_create_event(
    events: dict[str, _EventAccumulator],
    *,
    name: str,
    channel_kind: str,
) -> _EventAccumulator:
    """Fetch or create a canonical event accumulator keyed by name."""
    norm_name = name.strip()
    existing = events.get(norm_name)
    if existing is None:
        existing = _EventAccumulator(
            event_id=f"evt:{channel_kind}:{norm_name}",
            name=norm_name,
            channel_kind=channel_kind,
        )
        events[norm_name] = existing
    elif existing.channel_kind == "event" and channel_kind != "event":
        existing.channel_kind = channel_kind
        existing.event_id = f"evt:{channel_kind}:{norm_name}"
    return existing


def _extract_handler_dto(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Extract DTO type annotation name from a handler function's first parameter."""
    for arg in fn_node.args.args:
        if arg.arg in ("self", "cls"):
            continue
        if arg.annotation is not None:
            ann = (_dotted_name(arg.annotation) or "").rsplit(".", 1)[-1]
            if ann.endswith(("Event", "Command", "Message")):
                return ann
    return ""


def _scan_module_events(
    *,
    module_name: str,
    repo_path: str,
    source: str,
    events: dict[str, _EventAccumulator],
    unresolved_dynamic: list[dict[str, Any]],
) -> None:
    """Scan one Python module AST for event/queue/command/route/hook sites."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return

    constants = _extract_constants(tree)
    queue_vars = _detect_queue_vars(tree)
    decorator_call_ids: set[int] = set()

    # Scan decorated handler functions (`@app.command`, `@router.*`, `@bus.subscribe`, etc.).
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        handler_dto = _extract_handler_dto(node)
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call):
                decorator_call_ids.add(id(dec))
                dec_name = (_dotted_name(dec.func) or "").rsplit(".", 1)[-1]
                owner_name = (
                    _dotted_name(dec.func.value) if isinstance(dec.func, ast.Attribute) else None
                )
                if dec_name == "command":
                    cmd_name = (
                        _resolve_channel_str(dec.args[0], constants) if dec.args else node.name
                    )
                    if cmd_name is None:
                        unresolved_dynamic.append(
                            {
                                "module": module_name,
                                "path": repo_path,
                                "lineno": dec.lineno,
                                "api": dec_name,
                                "expression": _safe_unparse(dec.args[0]),
                                "reason": _DYNAMIC_REASON,
                            }
                        )
                        continue
                    evt = _get_or_create_event(events, name=cmd_name, channel_kind="command")
                    evt.handlers.append(
                        {
                            "module": module_name,
                            "path": repo_path,
                            "lineno": dec.lineno,
                            "api": f"@{owner_name}.command" if owner_name else "@command",
                            "dto_name": handler_dto,
                        }
                    )
                    if handler_dto and not evt.dto_name:
                        evt.dto_name = handler_dto
                    continue

                if dec_name in _ROUTE_METHODS and dec.args:
                    route_path = _resolve_channel_str(dec.args[0], constants)
                    if route_path is None:
                        unresolved_dynamic.append(
                            {
                                "module": module_name,
                                "path": repo_path,
                                "lineno": dec.lineno,
                                "api": dec_name,
                                "expression": _safe_unparse(dec.args[0]),
                                "reason": _DYNAMIC_REASON,
                            }
                        )
                        continue
                    method = "ROUTE" if dec_name == "route" else dec_name.upper()
                    route_name = f"{method} {route_path}"
                    evt = _get_or_create_event(events, name=route_name, channel_kind="route")
                    evt.handlers.append(
                        {
                            "module": module_name,
                            "path": repo_path,
                            "lineno": dec.lineno,
                            "api": f"@{owner_name}.{dec_name}" if owner_name else f"@{dec_name}",
                            "dto_name": handler_dto,
                        }
                    )
                    if handler_dto and not evt.dto_name:
                        evt.dto_name = handler_dto
                    continue

                if dec_name in _HANDLER_DECORATORS and dec.args:
                    chan = _resolve_channel_str(dec.args[0], constants)
                    if chan is None:
                        unresolved_dynamic.append(
                            {
                                "module": module_name,
                                "path": repo_path,
                                "lineno": dec.lineno,
                                "api": dec_name,
                                "expression": _safe_unparse(dec.args[0]),
                                "reason": _DYNAMIC_REASON,
                            }
                        )
                        continue
                    kind = "hook" if dec_name in ("on_event", "hook") else "event"
                    evt = _get_or_create_event(events, name=chan, channel_kind=kind)
                    evt.handlers.append(
                        {
                            "module": module_name,
                            "path": repo_path,
                            "lineno": dec.lineno,
                            "api": f"@{owner_name}.{dec_name}" if owner_name else f"@{dec_name}",
                            "dto_name": handler_dto,
                        }
                    )
                    if handler_dto and not evt.dto_name:
                        evt.dto_name = handler_dto
                    guarantee = _extract_delivery_guarantee(dec)
                    if guarantee:
                        evt.delivery_guarantee = guarantee
            else:
                dec_name = (_dotted_name(dec) or "").rsplit(".", 1)[-1]
                if dec_name == "command":
                    evt = _get_or_create_event(events, name=node.name, channel_kind="command")
                    evt.handlers.append(
                        {
                            "module": module_name,
                            "path": repo_path,
                            "lineno": node.lineno,
                            "api": "@command",
                            "dto_name": handler_dto,
                        }
                    )

    # Scan non-decorator call sites for publish/emit/dispatch/subscribe/queue ops.
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or id(node) in decorator_call_ids:
            continue
        func = node.func
        api_name = func.attr if isinstance(func, ast.Attribute) else (_dotted_name(func) or "")
        lineno = node.lineno

        # Queue put/get operations.
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id in queue_vars
            and func.attr in ("put", "put_nowait", "get", "get_nowait")
        ):
            evt = _get_or_create_event(events, name=func.value.id, channel_kind="queue")
            dto = _extract_dto_name(node.args[0]) if node.args else ""
            site = {
                "module": module_name,
                "path": repo_path,
                "lineno": lineno,
                "api": f"Queue.{func.attr}",
                "dto_name": dto,
            }
            if func.attr.startswith("put"):
                evt.producers.append(site)
            else:
                evt.handlers.append(site)
            if dto and not evt.dto_name:
                evt.dto_name = dto
            continue

        # Event/command producer calls (`publish`, `emit`, `dispatch`, `send`).
        if api_name in _PRODUCER_METHODS and node.args:
            first_arg = node.args[0]
            chan = _resolve_channel_str(first_arg, constants)
            dto = ""
            if chan is None:
                dto = _extract_dto_name(first_arg)
                if dto:
                    chan = dto
                    kind = "command" if dto.endswith("Command") else "event"
                else:
                    unresolved_dynamic.append(
                        {
                            "module": module_name,
                            "path": repo_path,
                            "lineno": lineno,
                            "api": api_name,
                            "expression": _safe_unparse(first_arg),
                            "reason": _DYNAMIC_REASON,
                        }
                    )
                    continue
            else:
                kind = "topic" if "." in chan and api_name == "send" else "event"
                if len(node.args) >= 2:
                    dto = _extract_dto_name(node.args[1])
                if not dto:
                    for kw in node.keywords:
                        if kw.arg in ("payload", "event", "message"):
                            dto = _extract_dto_name(kw.value)
                            if dto:
                                break
            evt = _get_or_create_event(events, name=chan, channel_kind=kind)
            evt.producers.append(
                {
                    "module": module_name,
                    "path": repo_path,
                    "lineno": lineno,
                    "api": api_name,
                    "dto_name": dto,
                }
            )
            if dto and not evt.dto_name:
                evt.dto_name = dto
            guarantee = _extract_delivery_guarantee(node)
            if guarantee:
                evt.delivery_guarantee = guarantee
            continue

        # Handler registration calls (`subscribe`, `on_event`, `add_handler`, etc.).
        if api_name in _HANDLER_METHODS and node.args:
            first_arg = node.args[0]
            chan = _resolve_channel_str(first_arg, constants)
            if chan is None:
                unresolved_dynamic.append(
                    {
                        "module": module_name,
                        "path": repo_path,
                        "lineno": lineno,
                        "api": api_name,
                        "expression": _safe_unparse(first_arg),
                        "reason": _DYNAMIC_REASON,
                    }
                )
                continue
            kind = "hook" if api_name == "on_event" else "event"
            evt = _get_or_create_event(events, name=chan, channel_kind=kind)
            evt.handlers.append(
                {
                    "module": module_name,
                    "path": repo_path,
                    "lineno": lineno,
                    "api": api_name,
                    "dto_name": "",
                }
            )
            guarantee = _extract_delivery_guarantee(node)
            if guarantee:
                evt.delivery_guarantee = guarantee


def analyze_commit_events(
    module_inputs: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Analyze events, queues, commands, routes, and hooks for one snapshot.

    Args:
        module_inputs: Sequence of mappings with keys ``module_name``,
            ``repo_path``, and ``source`` (``str | None``).

    Returns:
        Dictionary matching the Wave 23 ``commit["events_map"]`` JSON contract.
    """
    events: dict[str, _EventAccumulator] = {}
    unresolved_dynamic: list[dict[str, Any]] = []

    for mod in sorted(module_inputs, key=lambda item: str(item.get("module_name", ""))):
        source = mod.get("source")
        if not isinstance(source, str) or not source.strip():
            continue
        _scan_module_events(
            module_name=str(mod.get("module_name", "")),
            repo_path=str(mod.get("repo_path", "")),
            source=source,
            events=events,
            unresolved_dynamic=unresolved_dynamic,
        )

    events_payload: list[dict[str, Any]] = []
    matched_count = 0
    orphan_published_count = 0
    orphan_handled_count = 0

    for acc in sorted(events.values(), key=lambda e: (e.name, e.event_id)):
        if acc.producers and acc.handlers:
            orphan_state = "matched"
            caveat = ""
            matched_count += 1
        elif acc.producers:
            orphan_state = "orphan_published"
            caveat = EXTERNAL_CAVEAT
            orphan_published_count += 1
        else:
            orphan_state = "orphan_handled"
            caveat = EXTERNAL_CAVEAT
            orphan_handled_count += 1

        events_payload.append(
            {
                "id": acc.event_id,
                "name": acc.name,
                "channel_kind": acc.channel_kind,
                "dto_name": acc.dto_name,
                "producers": sorted(
                    acc.producers,
                    key=lambda s: (
                        str(s["module"]),
                        str(s["path"]),
                        int(s["lineno"]),
                        str(s["api"]),
                    ),
                ),
                "handlers": sorted(
                    acc.handlers,
                    key=lambda s: (
                        str(s["module"]),
                        str(s["path"]),
                        int(s["lineno"]),
                        str(s["api"]),
                    ),
                ),
                "orphan_state": orphan_state,
                "delivery_guarantee": acc.delivery_guarantee,
                "external_caveat": caveat,
            }
        )

    unresolved_sorted = sorted(
        unresolved_dynamic,
        key=lambda u: (
            str(u["module"]),
            str(u["path"]),
            int(u["lineno"]),
            str(u["api"]),
            str(u["expression"]),
        ),
    )

    return {
        "events": events_payload,
        "unresolved_dynamic": unresolved_sorted,
        "summary": {
            "total_events": len(events_payload),
            "matched_count": matched_count,
            "orphan_published_count": orphan_published_count,
            "orphan_handled_count": orphan_handled_count,
            "unresolved_dynamic_count": len(unresolved_sorted),
        },
        "delivery_notice": DELIVERY_NOTICE,
    }


__all__: list[str] = [
    "CHANNEL_KINDS",
    "DELIVERY_NOTICE",
    "EXTERNAL_CAVEAT",
    "ORPHAN_STATES",
    "analyze_commit_events",
]
