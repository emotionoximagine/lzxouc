# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Core 运行态装配：设置、数据库、本机身份与默认插件引导。

分层解耦：`CoreState` 原先定义在 `api/app.py`，使路由只能以 `Any` 标注 `core`，
也让应用状态初始化与路由模块耦合。迁到业务/装配层后，路由可直接依赖真实类型，
`api.app` 仍 re-export `CoreState` 以保留既有测试补丁点（`monkeypatch.setattr
(app_module, "CoreState", ...)`）。
"""

from __future__ import annotations

from uuid import NAMESPACE_URL, uuid5

from investment_steward_core import plugin_registry, quant_pool
from investment_steward_core.config import CoreSettings
from investment_steward_core.domain import PluginInstallation, PluginInstallationState
from investment_steward_core.storage import Database


class CoreState:
    def __init__(self, settings: CoreSettings):
        if not settings.session_token:
            raise ValueError("STEWARD_SESSION_TOKEN must be provided by the Host")
        self.settings = settings
        # 统一目录布局（路线图 3.1）：转发 CoreSettings.layout，模块一律经它取路径，
        # 不再从 CoreState 自行拼接。
        self.layout = settings.layout
        self.database = Database(settings.layout.database_file)
        # 旧版单文件 quant_parameter_sets.json 一次性导入(幂等;原文件改名 .imported.bak 保留)。
        quant_pool.import_legacy_pool(self.database, settings.layout)
        # A device-local identity is a migration placeholder, not a cloud account model.
        self.local_user_id = uuid5(NAMESPACE_URL, str(settings.layout.user_data.resolve()))
        default_market = next(
            (
                manifest
                for manifest in plugin_registry.plugin_manifests()
                if manifest.plugin_id == "official.cn-market-data"
            ),
            None,
        )
        if default_market is None:
            raise ValueError("official.cn-market-data manifest is required")
        if self.database.get_plugin_installation(default_market.plugin_id) is None:
            # 引导安装也过签名/哈希校验；未通过则拒绝启用（阶段 9 信任锚）。
            plugin_registry.verified_registry_manifest(default_market.plugin_id, self.settings)
            self.database.upsert_plugin_installation(
                PluginInstallation(
                    plugin_id=default_market.plugin_id,
                    release_version=default_market.release_version,
                    state=PluginInstallationState.ENABLED,
                    granted_capabilities=default_market.capabilities,
                    artifact_sha256=default_market.artifact_sha256,
                )
            )
