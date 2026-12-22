"""适配器自动发现：扫描 ``qualiquery.adapters`` 下的子包，收集 ``Adapter`` 子类。"""

from __future__ import annotations

import importlib
import pkgutil
from functools import lru_cache

from qualiquery.adapters.base import Adapter, Channel


@lru_cache(maxsize=1)
def _loaded() -> dict[str, Adapter]:
    instances: dict[str, Adapter] = {}
    package = importlib.import_module("qualiquery.adapters")
    for module_info in pkgutil.iter_modules(package.__path__):
        if not module_info.ispkg or module_info.name in {"base", "registry"}:
            continue
        module = importlib.import_module(f"qualiquery.adapters.{module_info.name}")
        for attr in vars(module).values():
            if (
                isinstance(attr, type)
                and issubclass(attr, Adapter)
                and attr is not Adapter
                and getattr(attr, "id", None)
            ):
                instances[attr.id] = attr()
    return instances


def reload_registry() -> None:
    _loaded.cache_clear()


def get_adapter(source_id: str) -> Adapter | None:
    return _loaded().get(source_id)


def all_sources() -> list[Adapter]:
    return list(_loaded().values())


def lookup_sources() -> list[Adapter]:
    return [a for a in _loaded().values() if a.channel is Channel.LOOKUP]


def index_sources() -> list[Adapter]:
    return [a for a in _loaded().values() if a.channel is Channel.INDEX]

