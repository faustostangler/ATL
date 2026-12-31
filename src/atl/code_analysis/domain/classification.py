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

    # Strip root package prefix when present so classification stays repo-agnostic.
    prefix = f"{root_pkg}."
    relative = module_name[len(prefix) :] if module_name.startswith(prefix) else module_name
    parts = [part for part in relative.split(".") if part]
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
    if len(parts) >= 2 and parts[1] in _HEXAGONAL_LAYERS:
        return context, parts[1]

    return context, "module"


__all__: list[str] = ["classify_context_and_layer"]
