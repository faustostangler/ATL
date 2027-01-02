"""Branch-isolated cumulative metrics and metadata classifiers.

Pure Functional Core module tracking per-branch churn counters and ADR/SPEC
references, docstring coverage, commit categories, and brand mark derivation.
"""

import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.git_types import WORKTREE_REV, CommitRecord

_SECONDS_PER_DAY = 86_400
_CONVENTIONAL_PREFIX_RE = re.compile(
    r"^(feat|docs|test|chore|refactor|fix)(?:\([^)]*\))?!?\s*:",
    re.IGNORECASE,
)
_BRAND_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")

TouchMetaEntry = tuple[int, str, int]


@dataclass(slots=True)
class CumulativeState:
    """Clonable per-commit accumulator ensuring strict sibling-branch isolation.

    Tracks distinct touching commit SHA sets and per-SHA touch metadata
    `(commit_index, short_sha, unix_ts)` alongside derived read-compatible
    integer churn dicts so multi-parent merges compute exact ancestor unions
    without double-counting shared commits.
    """

    path_to_context: dict[str, str]
    mod_churn: dict[str, int]
    ctx_churn: dict[str, int]
    cls_churn: dict[tuple[str, str], int]
    mod_refs: dict[str, set[str]]
    ctx_refs: dict[str, set[str]]
    mod_touch_shas: dict[str, set[str]] = field(default_factory=dict)
    ctx_touch_shas: dict[str, set[str]] = field(default_factory=dict)
    cls_touch_shas: dict[tuple[str, str], set[str]] = field(default_factory=dict)
    mod_touch_meta: dict[str, dict[str, TouchMetaEntry]] = field(default_factory=dict)
    ctx_touch_meta: dict[str, dict[str, TouchMetaEntry]] = field(default_factory=dict)
    cls_touch_meta: dict[tuple[str, str], dict[str, TouchMetaEntry]] = field(default_factory=dict)
    fn_touch_shas: dict[tuple[str, str], set[str]] = field(default_factory=dict)
    fn_touch_meta: dict[tuple[str, str], dict[str, TouchMetaEntry]] = field(default_factory=dict)
    fn_churn: dict[tuple[str, str], int] = field(default_factory=dict)

    @classmethod
    def empty(cls) -> "CumulativeState":
        """Create a zeroed accumulator for root commits."""
        return cls(
            path_to_context={},
            mod_churn={},
            ctx_churn={},
            cls_churn={},
            mod_refs={},
            ctx_refs={},
            mod_touch_shas={},
            ctx_touch_shas={},
            cls_touch_shas={},
            mod_touch_meta={},
            ctx_touch_meta={},
            cls_touch_meta={},
            fn_touch_shas={},
            fn_touch_meta={},
            fn_churn={},
        )

    def copy(self) -> "CumulativeState":
        """Return an independent deep clone of all internal dicts and sets."""
        return CumulativeState(
            path_to_context=dict(self.path_to_context),
            mod_churn=dict(self.mod_churn),
            ctx_churn=dict(self.ctx_churn),
            cls_churn=dict(self.cls_churn),
            mod_refs={key: set(val) for key, val in self.mod_refs.items()},
            ctx_refs={key: set(val) for key, val in self.ctx_refs.items()},
            mod_touch_shas={key: set(val) for key, val in self.mod_touch_shas.items()},
            ctx_touch_shas={key: set(val) for key, val in self.ctx_touch_shas.items()},
            cls_touch_shas={key: set(val) for key, val in self.cls_touch_shas.items()},
            mod_touch_meta={key: dict(val) for key, val in self.mod_touch_meta.items()},
            ctx_touch_meta={key: dict(val) for key, val in self.ctx_touch_meta.items()},
            cls_touch_meta={key: dict(val) for key, val in self.cls_touch_meta.items()},
            fn_touch_shas={key: set(val) for key, val in self.fn_touch_shas.items()},
            fn_touch_meta={key: dict(val) for key, val in self.fn_touch_meta.items()},
            fn_churn=dict(self.fn_churn),
        )

    @classmethod
    def merge_from(cls, states: Sequence["CumulativeState"]) -> "CumulativeState":
        """Return an independent state unioning all supplied parent accumulators."""
        if not states:
            return cls.empty()

        # Start from an isolated copy of the first parent state.
        merged = states[0].copy()

        # Union ownership, SHA sets, touch metadata, references, and any manual churn counters.
        for other in states[1:]:
            for path, ctx in other.path_to_context.items():
                merged.path_to_context.setdefault(path, ctx)

            for path, shas in other.mod_touch_shas.items():
                merged.mod_touch_shas.setdefault(path, set()).update(shas)

            for ctx, shas in other.ctx_touch_shas.items():
                merged.ctx_touch_shas.setdefault(ctx, set()).update(shas)

            for cls_key, shas in other.cls_touch_shas.items():
                merged.cls_touch_shas.setdefault(cls_key, set()).update(shas)

            for path, meta_map in other.mod_touch_meta.items():
                target_meta = merged.mod_touch_meta.setdefault(path, {})
                for sha, meta_tup in meta_map.items():
                    target_meta.setdefault(sha, meta_tup)

            for ctx, meta_map in other.ctx_touch_meta.items():
                target_meta = merged.ctx_touch_meta.setdefault(ctx, {})
                for sha, meta_tup in meta_map.items():
                    target_meta.setdefault(sha, meta_tup)

            for cls_key, meta_map in other.cls_touch_meta.items():
                target_meta = merged.cls_touch_meta.setdefault(cls_key, {})
                for sha, meta_tup in meta_map.items():
                    target_meta.setdefault(sha, meta_tup)

            for fn_key, shas in other.fn_touch_shas.items():
                merged.fn_touch_shas.setdefault(fn_key, set()).update(shas)

            for fn_key, meta_map in other.fn_touch_meta.items():
                target_meta = merged.fn_touch_meta.setdefault(fn_key, {})
                for sha, meta_tup in meta_map.items():
                    target_meta.setdefault(sha, meta_tup)

            for path, count in other.mod_churn.items():
                if path not in merged.mod_touch_shas and path not in merged.mod_churn:
                    merged.mod_churn[path] = count

            for ctx, count in other.ctx_churn.items():
                if ctx not in merged.ctx_touch_shas and ctx not in merged.ctx_churn:
                    merged.ctx_churn[ctx] = count

            for cls_key, count in other.cls_churn.items():
                if cls_key not in merged.cls_touch_shas and cls_key not in merged.cls_churn:
                    merged.cls_churn[cls_key] = count

            for path, refs in other.mod_refs.items():
                merged.mod_refs.setdefault(path, set()).update(refs)

            for ctx, refs in other.ctx_refs.items():
                merged.ctx_refs.setdefault(ctx, set()).update(refs)

        # Recompute read-compatible integer churn dicts from distinct SHA sets.
        for path, shas in merged.mod_touch_shas.items():
            merged.mod_churn[path] = len(shas)

        for ctx, shas in merged.ctx_touch_shas.items():
            merged.ctx_churn[ctx] = len(shas)

        for cls_key, shas in merged.cls_touch_shas.items():
            merged.cls_churn[cls_key] = len(shas)

        for fn_key, shas in merged.fn_touch_shas.items():
            merged.fn_churn[fn_key] = len(shas)

        return merged


def update_cumulative_metrics(
    state: CumulativeState,
    commit: CommitRecord,
    snapshot: RepoSnapshot,
    deltas: Sequence[SymbolDelta],
    commit_index: int = 0,
) -> CumulativeState:
    """Advance cumulative churn, touch metadata, and ADR/SPEC reference sets for one commit."""

    # Register current snapshot file-to-context ownership before attributing touches.
    for mod in snapshot.modules:
        if mod.context:
            state.path_to_context[mod.path] = mod.context

    # Carry forward prior history, touch metadata, and ownership on renamed or copied files.
    for change in commit.changed_files:
        if change.previous_path:
            old_path = change.previous_path
            new_path = change.repo_path
            if old_path in state.mod_touch_shas:
                state.mod_touch_shas.setdefault(new_path, set()).update(
                    state.mod_touch_shas[old_path]
                )
            if old_path in state.mod_touch_meta:
                target_meta = state.mod_touch_meta.setdefault(new_path, {})
                for sha, meta_tup in state.mod_touch_meta[old_path].items():
                    target_meta.setdefault(sha, meta_tup)
            if old_path in state.mod_refs:
                state.mod_refs.setdefault(new_path, set()).update(state.mod_refs[old_path])
            if new_path not in state.path_to_context and old_path in state.path_to_context:
                state.path_to_context[new_path] = state.path_to_context[old_path]

    # Record distinct commit SHA touches, touch metadata, and ADR/SPEC references per module.
    touch_entry: TouchMetaEntry = (commit_index, commit.short_sha, commit.file_ts)
    touched_contexts: set[str] = set()
    for change in commit.changed_files:
        repo_path = change.repo_path
        mod_shas = state.mod_touch_shas.setdefault(repo_path, set())
        mod_shas.add(commit.sha)
        state.mod_touch_meta.setdefault(repo_path, {}).setdefault(commit.sha, touch_entry)
        state.mod_churn[repo_path] = len(mod_shas)
        if commit.refs:
            state.mod_refs.setdefault(repo_path, set()).update(commit.refs)
        ctx = state.path_to_context.get(repo_path)
        if ctx is not None:
            touched_contexts.add(ctx)

    # Record distinct commit SHA touches, touch metadata, and references per bounded context.
    for ctx in touched_contexts:
        ctx_shas = state.ctx_touch_shas.setdefault(ctx, set())
        ctx_shas.add(commit.sha)
        state.ctx_touch_meta.setdefault(ctx, {}).setdefault(commit.sha, touch_entry)
        state.ctx_churn[ctx] = len(ctx_shas)
        if commit.refs:
            state.ctx_refs.setdefault(ctx, set()).update(commit.refs)

    # Attribute class-level and callable-level churn only on non-merge or conflict merges.
    if len(commit.parents) < 2 or commit.changed_files:
        touched_classes: set[tuple[str, str]] = set()
        touched_functions: set[tuple[str, str]] = set()
        for delta in deltas:
            if delta.kind == "class":
                touched_classes.add((delta.module, delta.symbol))
            elif delta.kind in {"method", "field"} and "." in delta.symbol:
                cls_name = delta.symbol.split(".", 1)[0]
                touched_classes.add((delta.module, cls_name))
            if delta.kind in {"function", "method"}:
                touched_functions.add((delta.module, delta.symbol))

        for key in touched_classes:
            cls_shas = state.cls_touch_shas.setdefault(key, set())
            cls_shas.add(commit.sha)
            state.cls_touch_meta.setdefault(key, {}).setdefault(commit.sha, touch_entry)
            state.cls_churn[key] = len(cls_shas)

        for fn_key in touched_functions:
            fn_shas = state.fn_touch_shas.setdefault(fn_key, set())
            fn_shas.add(commit.sha)
            state.fn_touch_meta.setdefault(fn_key, {}).setdefault(commit.sha, touch_entry)
            state.fn_churn[fn_key] = len(fn_shas)

    return state


def compute_docstring_coverage(module: ModuleSnapshot) -> float:
    """Compute fraction of documented classes, methods, and functions in `[0.0, 1.0]`."""

    # Count total and documented classes, methods, and module-level functions.
    total_items = len(module.classes) + len(module.functions)
    doc_items = sum(1 for c in module.classes if c.doc.summary) + sum(
        1 for f in module.functions if f.doc.summary
    )
    for cls in module.classes:
        total_items += len(cls.methods)
        doc_items += sum(1 for m in cls.methods if m.doc.summary)

    # Fall back to module-level docstring summary when module has no symbols.
    if total_items == 0:
        return 1.0 if module.doc.summary else 0.0
    return round(doc_items / total_items, 3)


def classify_commit_category(sha: str, subject: str) -> str:
    """Return Conventional Commit category or `'worktree'` / `'other'`."""

    # Mark synthetic working-tree snapshot explicitly before checking prefixes.
    if sha == WORKTREE_REV:
        return "worktree"

    match = _CONVENTIONAL_PREFIX_RE.match(subject.strip())
    if match:
        return match.group(1).lower()
    return "other"


def derive_brand_mark(repo_name: str) -> str:
    """Derive a clean 2-to-4 character uppercase brand mark from `repo_name`."""
    tokens: list[str] = _BRAND_TOKEN_RE.findall(repo_name)
    if not tokens:
        return "AT"
    if len(tokens) == 1:
        return tokens[0][:4].upper()
    return "".join(token[0] for token in tokens)[:4].upper()


def summarize_touch_window(
    touch_meta: dict[str, TouchMetaEntry] | None,
    *,
    current_index: int,
    current_ts: int,
    window_commits: int = 20,
    window_days: int = 30,
) -> dict[str, Any]:
    """Summarize recency and bounded sliding-window churn from SHA-keyed touch metadata."""
    if not touch_meta:
        return {
            "first_seen_sha": "",
            "first_seen_ts": 0,
            "first_seen_index": -1,
            "last_touch_sha": "",
            "last_touch_ts": 0,
            "last_touch_index": -1,
            "age_commits": 0,
            "age_days": 0,
            "commits_since_last_touch": 0,
            "days_since_last_touch": 0,
            "recent_churn_20": 0,
            "recent_churn_30d": 0,
            "touch_indices": [],
            "touch_timestamps": [],
        }

    # Sort touch records chronologically by commit index, unix timestamp, and short SHA.
    entries = sorted(touch_meta.values(), key=lambda item: (item[0], item[2], item[1]))
    first_idx, first_short, first_ts = entries[0]
    last_idx, last_short, last_ts = entries[-1]

    # Compute age and inactivity distances in commits and whole days.
    age_commits = max(0, current_index - first_idx)
    age_days = (
        max(0, (current_ts - first_ts) // _SECONDS_PER_DAY)
        if (current_ts > 0 and first_ts > 0)
        else 0
    )
    commits_since_last = max(0, current_index - last_idx)
    days_since_last = (
        max(0, (current_ts - last_ts) // _SECONDS_PER_DAY)
        if (current_ts > 0 and last_ts > 0)
        else 0
    )

    # Count distinct touches inside bounded commit and day sliding windows.
    min_window_idx = current_index - window_commits + 1
    min_window_ts = current_ts - window_days * _SECONDS_PER_DAY
    recent_churn_20 = sum(1 for idx, _sha, _ts in entries if min_window_idx <= idx <= current_index)
    recent_churn_30d = (
        sum(1 for _idx, _sha, ts in entries if ts > 0 and min_window_ts <= ts <= current_ts)
        if current_ts > 0
        else 0
    )

    return {
        "first_seen_sha": first_short,
        "first_seen_ts": first_ts,
        "first_seen_index": first_idx,
        "last_touch_sha": last_short,
        "last_touch_ts": last_ts,
        "last_touch_index": last_idx,
        "age_commits": age_commits,
        "age_days": age_days,
        "commits_since_last_touch": commits_since_last,
        "days_since_last_touch": days_since_last,
        "recent_churn_20": recent_churn_20,
        "recent_churn_30d": recent_churn_30d,
        "touch_indices": sorted(idx for idx, _sha, _ts in entries),
        "touch_timestamps": sorted(ts for _idx, _sha, ts in entries),
    }


def _format_utc_iso_date(unix_ts: int) -> str:
    """Format a positive Unix timestamp as a UTC `YYYY-MM-DD` date string."""
    if unix_ts <= 0:
        return ""
    return datetime.fromtimestamp(unix_ts, tz=UTC).strftime("%Y-%m-%d")


def compute_temporal_intervals(
    touch_meta: dict[str, TouchMetaEntry] | None,
    *,
    snapshot_ts: int,
    history_completeness: str = "complete",
) -> dict[str, Any]:
    """Compute snapshot-anchored temporal interval metrics matching SPEC-0032.

    All age and recency values are computed strictly against `snapshot_ts`
    (`commit.file_ts`), never wall-clock `now`.

    Args:
        touch_meta: Mapping from full commit SHA to `(commit_index, short_sha, unix_ts)`.
        snapshot_ts: Snapshot commit Unix timestamp in seconds.
        history_completeness: `"complete"` or `"partial"` when history exists.

    Returns:
        Dictionary containing `birth_sha`, `birth_date`, `last_touch_sha`,
        `last_touch_date`, `age_days_at_snapshot`, `last_touch_days_at_snapshot`,
        `median_days_between_changes`, `mean_days_between_changes`,
        `change_interval_count`, `max_silence_days`, and `history_completeness`.
    """
    if not touch_meta:
        return {
            "birth_sha": "",
            "birth_date": "",
            "last_touch_sha": "",
            "last_touch_date": "",
            "age_days_at_snapshot": None,
            "last_touch_days_at_snapshot": None,
            "median_days_between_changes": None,
            "mean_days_between_changes": None,
            "change_interval_count": 0,
            "max_silence_days": None,
            "history_completeness": "unavailable",
        }

    # Sort touch entries deterministically by commit index, timestamp, and short SHA.
    entries = sorted(touch_meta.values(), key=lambda item: (item[0], item[2], item[1]))
    _first_idx, first_short, first_ts = entries[0]
    _last_idx, last_short, last_ts = entries[-1]

    age_days: int | None = (
        max(0, (snapshot_ts - first_ts) // _SECONDS_PER_DAY)
        if (snapshot_ts > 0 and first_ts > 0)
        else None
    )
    last_touch_days: int | None = (
        max(0, (snapshot_ts - last_ts) // _SECONDS_PER_DAY)
        if (snapshot_ts > 0 and last_ts > 0)
        else None
    )

    # Compute consecutive inter-change day intervals from sorted positive timestamps.
    sorted_ts = sorted(ts for _idx, _sha, ts in entries if ts > 0)
    if len(sorted_ts) >= 2:
        intervals = [
            max(0.0, (sorted_ts[i] - sorted_ts[i - 1]) / float(_SECONDS_PER_DAY))
            for i in range(1, len(sorted_ts))
        ]
        change_interval_count = len(intervals)
        median_days: float | None = round(float(statistics.median(intervals)), 2)
        mean_days: float | None = round(sum(intervals) / len(intervals), 2)
        max_silence: int | None = int(max(intervals))
    else:
        change_interval_count = 0
        median_days = None
        mean_days = None
        max_silence = None

    return {
        "birth_sha": first_short,
        "birth_date": _format_utc_iso_date(first_ts),
        "last_touch_sha": last_short,
        "last_touch_date": _format_utc_iso_date(last_ts),
        "age_days_at_snapshot": age_days,
        "last_touch_days_at_snapshot": last_touch_days,
        "median_days_between_changes": median_days,
        "mean_days_between_changes": mean_days,
        "change_interval_count": change_interval_count,
        "max_silence_days": max_silence,
        "history_completeness": history_completeness,
    }


__all__: list[str] = [
    "CumulativeState",
    "TouchMetaEntry",
    "classify_commit_category",
    "compute_docstring_coverage",
    "compute_temporal_intervals",
    "derive_brand_mark",
    "summarize_touch_window",
    "update_cumulative_metrics",
]
