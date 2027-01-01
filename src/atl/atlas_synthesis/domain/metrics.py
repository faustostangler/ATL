"""Branch-isolated cumulative metrics and metadata classifiers.

Pure Functional Core module tracking per-branch churn counters and ADR/SPEC
references, docstring coverage, commit categories, and brand mark derivation.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.git_types import WORKTREE_REV, CommitRecord

_CONVENTIONAL_PREFIX_RE = re.compile(
    r"^(feat|docs|test|chore|refactor|fix)(?:\([^)]*\))?!?\s*:",
    re.IGNORECASE,
)
_BRAND_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


@dataclass(slots=True)
class CumulativeState:
    """Clonable per-commit accumulator ensuring strict sibling-branch isolation.

    Tracks distinct touching commit SHA sets alongside derived read-compatible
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
        )

    @classmethod
    def merge_from(cls, states: Sequence["CumulativeState"]) -> "CumulativeState":
        """Return an independent state unioning all supplied parent accumulators."""
        if not states:
            return cls.empty()

        # Start from an isolated copy of the first parent state.
        merged = states[0].copy()

        # Union ownership, SHA sets, references, and any manual churn counters.
        for other in states[1:]:
            for path, ctx in other.path_to_context.items():
                merged.path_to_context.setdefault(path, ctx)

            for path, shas in other.mod_touch_shas.items():
                merged.mod_touch_shas.setdefault(path, set()).update(shas)

            for ctx, shas in other.ctx_touch_shas.items():
                merged.ctx_touch_shas.setdefault(ctx, set()).update(shas)

            for cls_key, shas in other.cls_touch_shas.items():
                merged.cls_touch_shas.setdefault(cls_key, set()).update(shas)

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

        return merged


def update_cumulative_metrics(
    state: CumulativeState,
    commit: CommitRecord,
    snapshot: RepoSnapshot,
    deltas: Sequence[SymbolDelta],
) -> CumulativeState:
    """Advance cumulative churn and ADR/SPEC reference sets for one commit."""

    # Register current snapshot file-to-context ownership before attributing touches.
    for mod in snapshot.modules:
        if mod.context:
            state.path_to_context[mod.path] = mod.context

    # Carry forward prior history and ownership on renamed or copied files.
    for change in commit.changed_files:
        if change.previous_path:
            old_path = change.previous_path
            new_path = change.repo_path
            if old_path in state.mod_touch_shas:
                state.mod_touch_shas.setdefault(new_path, set()).update(
                    state.mod_touch_shas[old_path]
                )
            if old_path in state.mod_refs:
                state.mod_refs.setdefault(new_path, set()).update(state.mod_refs[old_path])
            if new_path not in state.path_to_context and old_path in state.path_to_context:
                state.path_to_context[new_path] = state.path_to_context[old_path]

    # Record distinct commit SHA touches and ADR/SPEC references per module.
    touched_contexts: set[str] = set()
    for change in commit.changed_files:
        repo_path = change.repo_path
        mod_shas = state.mod_touch_shas.setdefault(repo_path, set())
        mod_shas.add(commit.sha)
        state.mod_churn[repo_path] = len(mod_shas)
        if commit.refs:
            state.mod_refs.setdefault(repo_path, set()).update(commit.refs)
        ctx = state.path_to_context.get(repo_path)
        if ctx is not None:
            touched_contexts.add(ctx)

    # Record distinct commit SHA touches and references per bounded context.
    for ctx in touched_contexts:
        ctx_shas = state.ctx_touch_shas.setdefault(ctx, set())
        ctx_shas.add(commit.sha)
        state.ctx_churn[ctx] = len(ctx_shas)
        if commit.refs:
            state.ctx_refs.setdefault(ctx, set()).update(commit.refs)

    # Attribute class-level churn only on non-merge commits or conflict-resolution merges.
    if len(commit.parents) < 2 or commit.changed_files:
        touched_classes: set[tuple[str, str]] = set()
        for delta in deltas:
            if delta.kind == "class":
                touched_classes.add((delta.module, delta.symbol))
            elif delta.kind in {"method", "field"} and "." in delta.symbol:
                cls_name = delta.symbol.split(".", 1)[0]
                touched_classes.add((delta.module, cls_name))

        for key in touched_classes:
            cls_shas = state.cls_touch_shas.setdefault(key, set())
            cls_shas.add(commit.sha)
            state.cls_churn[key] = len(cls_shas)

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


__all__: list[str] = [
    "CumulativeState",
    "classify_commit_category",
    "compute_docstring_coverage",
    "derive_brand_mark",
    "update_cumulative_metrics",
]
