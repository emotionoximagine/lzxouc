"""兼容导出：统一目录布局已迁至 `investment_steward_core.paths`。

分层解耦后 `config` 等基础层不再依赖 `storage` 包；本模块仅保留旧导入路径
（含外部测试与历史调用方）的重导出，新代码请直接从 `investment_steward_core.paths` 导入。
"""

from investment_steward_core.paths import (
    DATABASE_FILE,
    LAYOUT_VERSION,
    POINTER_FILENAME,
    QUANT_PARAMETER_SETS_FILE,
    QUANT_STRATEGY_PACKS_FILE,
    QUANT_TRACK_RECORDS_FILE,
    StorageLayout,
    clear_pointer,
    load_pointer,
    pointer_file,
    write_pointer,
)

__all__ = [
    "DATABASE_FILE",
    "LAYOUT_VERSION",
    "POINTER_FILENAME",
    "QUANT_PARAMETER_SETS_FILE",
    "QUANT_STRATEGY_PACKS_FILE",
    "QUANT_TRACK_RECORDS_FILE",
    "StorageLayout",
    "clear_pointer",
    "load_pointer",
    "pointer_file",
    "write_pointer",
]
