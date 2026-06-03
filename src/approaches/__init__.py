"""Pluggable UML-pruning approaches.

Every approach implements the :class:`ApproachRunner` protocol defined in
:mod:`src.core.types`. New approaches register themselves in the
:data:`REGISTRY` dictionary so that they can be selected by name from the
benchmark / CLI scripts.

Layout
------
::

    src/approaches/
    ├── __init__.py            # this file: registry + dispatch
    ├── anchor_neighbors/      # RAG anchor + neighbor expansion + LLM prune
    ├── human_like_agent/      # MCP-based agentic exploration (stub)
    └── baselines/             # empty / full_diagram / random_subset / top_degree / bm25

Each approach's package exposes:
    - ``build_runner(cfg) -> ApproachRunner``
    - ``NAME``: short string identifier used in the registry.
"""

from __future__ import annotations

from typing import Any, Callable

from src.core.types import ApproachInputs, ApproachResult, ApproachRunner

# Lazy registry: name -> factory(cfg) -> ApproachRunner.
# Factories are imported lazily so that an approach with optional dependencies
# (e.g. agent frameworks) doesn't break the registry import for other users.
_FactoryFn = Callable[[Any], ApproachRunner]


def _factory_anchor_neighbors() -> _FactoryFn:
    from src.approaches.anchor_neighbors import build_runner

    return build_runner


def _factory_human_like_agent() -> _FactoryFn:
    from src.approaches.human_like_agent.settings import build_runner

    return build_runner


# Lightweight baselines. Query-agnostic ones have no model dependencies; bm25
# uses rank_bm25 (small, pure-Python). All run in CI without external services.
def _factory_empty() -> _FactoryFn:
    from src.approaches.baselines import build_empty

    return build_empty


def _factory_full_diagram() -> _FactoryFn:
    from src.approaches.baselines import build_full_diagram

    return build_full_diagram


def _factory_random_subset() -> _FactoryFn:
    from src.approaches.baselines import build_random_subset

    return build_random_subset


def _factory_top_degree() -> _FactoryFn:
    from src.approaches.baselines import build_top_degree

    return build_top_degree


def _factory_bm25() -> _FactoryFn:
    from src.approaches.baselines import build_bm25

    return build_bm25


REGISTRY: dict[str, Callable[[], _FactoryFn]] = {
    "anchor_neighbors": _factory_anchor_neighbors,
    "human_like_agent": _factory_human_like_agent,
    "empty": _factory_empty,
    "full_diagram": _factory_full_diagram,
    "random_subset": _factory_random_subset,
    "top_degree": _factory_top_degree,
    "bm25": _factory_bm25,
}


def list_approaches() -> list[str]:
    """Return registered approach names."""
    return sorted(REGISTRY.keys())


def get_runner(name: str, cfg: Any | None = None) -> ApproachRunner:
    """Instantiate the runner for the given approach name."""
    if name not in REGISTRY:
        raise KeyError(
            f"Unknown approach '{name}'. Available: {', '.join(list_approaches())}"
        )
    factory = REGISTRY[name]()
    return factory(cfg)


__all__ = [
    "ApproachInputs",
    "ApproachResult",
    "ApproachRunner",
    "REGISTRY",
    "list_approaches",
    "get_runner",
]
