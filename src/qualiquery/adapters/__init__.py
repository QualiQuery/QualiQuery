"""数据源适配器。

加一个源的完整流程见 ``docs/adapter-guide.md``：实现 ``Adapter`` 子类，
放在本包下的独立子包里，重启即被 ``registry`` 自动发现。
"""

from qualiquery.adapters.base import (  # noqa: F401
    Adapter,
    Capability,
    Channel,
    LicenseDraft,
    LookupContext,
    SourceDescriptor,
)
from qualiquery.adapters.registry import all_sources, get_adapter  # noqa: F401

