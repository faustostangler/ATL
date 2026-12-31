"""Branch-isolated cumulative metrics and metadata classifiers.

Pure Functional Core module tracking per-branch churn counters and ADR/SPEC
references, docstring coverage, commit categories, and brand mark derivation.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from atl.contracts.ast_types import ModuleSnapshot, RepoSnapshot, SymbolDelta
from atl.contracts.git_types import WORKTREE_REV, CommitRecord

_CONVENTIONAL_PREFIX_RE = re.compile(
    r"^(feat|docs|test|chore|refactor|fix)(?:\([^)]*\))?!?\s*:",
    re.IGNORECASE,
)
_BRAND_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


@dataclass(slots=True)
class CumulativeState:
    """Clonable per-commit accumulator ensuring strict sibling-branch isolation."""

    path_to_context: dict[str, str]
    mod_churn: dict[str, int]
    ctx_churn: dict[str, int]
    cls_churn: dict[tuple[str, str], int]
    mod_refs: dict[str, set[str]]
    ctx_refs: dict[str, set[str]]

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
        )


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

    # Increment module and context churn/refs once per commit touching each target.
    touched_paths = {change.repo_path for change in commit.changed_files}
    touched_contexts: set[str] = set()
    for repo_path in touched_paths:
        state.mod_churn[repo_path] = state.mod_churn.get(repo_path, 0) + 1
        if commit.refs:
            state.mod_refs.setdefault(repo_path, set()).update(commit.refs)
        ctx = state.path_to_context.get(repo_path)
        if ctx is not None:
            touched_contexts.add(ctx)

    for ctx in touched_contexts:
        state.ctx_churn[ctx] = state.ctx_churn.get(ctx, 0) + 1
        if commit.refs:
            state.ctx_refs.setdefault(ctx, set()).update(commit.refs)

    # Attribute class-level churn once per commit when a class or its members change.
    touched_classes: set[tuple[str, str]] = set()
    for delta in deltas:
        if delta.kind == "class":
            touched_classes.add((delta.module, delta.symbol))
        elif delta.kind in {"method", "field"} and "." in delta.symbol:
            cls_name = delta.symbol.split(".", 1)[0]
            touched_classes.add((delta.module, cls_name))

    for key in touched_classes:
        state.cls_churn[key] = state.cls_churn.get(key, 0) + 1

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
