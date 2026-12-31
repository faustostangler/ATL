# atlas_synthesis

Combines git history graphs, AST snapshots, and symbol deltas into a deterministic `schema_version: "1.1"` JSON Atlas payload with strict sibling-branch metric isolation.

## Language

**CumulativeState**:
A clonable per-commit accumulator storing path-to-context mappings, module/context/class churn counts, and ADR/SPEC reference sets cloned from each commit's parent to prevent cross-branch leakage.
_Avoid_: Global counter, shared state dict

**Atlas Payload (`schema_version: "1.1"`)**:
The deterministic JSON artifact emitted by `build_atlas_payload` containing repository metadata, `brand_mark`, `root_pkg`, branches, commits (with `parents`, metrics, edges, and snippets), and lineage history.
_Avoid_: Raw dump, export blob

**Brand Mark**:
A compact 2 to 4 character uppercase monogram derived from `repo_name` (such as `"ATL"` or `"CA"`) rendered by the Cockpit shell.
_Avoid_: Hardcoded logo

**SourceReaderPort**:
The minimal structural `Protocol` enabling `atlas_synthesis` to fetch revision source text for snippet slicing without importing `git_history`.
_Avoid_: Subprocess reader

**AtlasPayloadStorePort**:
The application-layer `Protocol` abstracting persistence of synthesized JSON payloads.
_Avoid_: Direct file helper

## Example Dialogue

**Dev:** "Can we keep one mutable churn dictionary while iterating over all branches?"
**Domain Expert:** "No. Clone `CumulativeState` from `commit.parent` on every commit so sibling branches never leak churn or ADR/SPEC references into each other."
