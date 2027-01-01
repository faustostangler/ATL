"""Repo-agnostic context and Hexagonal layer classification.

Pure Functional Core module classifying dotted module names into
`(context, layer)` pairs without hardcoding any repository name.
"""

from atl.contracts.atlas_types import ZonePolicy

_ROOT_SPECIAL_CONTEXTS: frozenset[str] = frozenset(
    {"shared_kernel", "contracts", "presentation", "config"}
)
_HEXAGONAL_LAYERS: frozenset[str] = frozenset(
    {"domain", "application", "infrastructure", "presentation"}
)


def classify_context_and_layer(
    module_name: str,
    root_pkg: str,
    zone_policy: ZonePolicy | None = None,
) -> tuple[str, str]:
    """Classify a dotted module name into `(context, layer)`.

    Args:
        module_name: Dotted Python module identifier.
        root_pkg: Root package name used to strip package prefix.
        zone_policy: Optional zone classification policy for custom mapping.

    Returns:
        Tuple `(context, layer)` identifying architectural context and layer.
    """

    # Split module identifier into non-empty segments and drop matching root package.
    parts = [part for part in module_name.split(".") if part]
    if parts and parts[0] == root_pkg:
        parts = parts[1:]
    if not parts:
        return root_pkg, "module"

    context = parts[0]

    # Apply explicit ZonePolicy classification when supplied by caller.
    if zone_policy is not None:
        return context, zone_policy.classify_zone(module_name)

    # Recognize canonical root-level architectural packages.
    if context in _ROOT_SPECIAL_CONTEXTS:
        return context, context

    # Recognize standard Hexagonal sublayers inside a bounded context.
    for segment in parts[1:]:
        if segment in _HEXAGONAL_LAYERS:
            return context, segment

    return context, "module"


__all__: list[str] = ["classify_context_and_layer"]
