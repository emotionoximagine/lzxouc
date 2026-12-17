# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""插件注册表与信任锚：manifest 读取、内置清单、验签与 schema 兼容性预检。

分层解耦：从 `api/app.py` 下沉到业务层。API 层负责暴露路由与测试补丁位；
本模块只处理「注册表里有什么、是否可信」的确定性逻辑，不依赖 api。
为兼容既有测试对 `api.app._registry_entries` / `api.app._pinned_public_key_pem`
的补丁，验签入口允许注入这两个协作者。
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path

from investment_steward_core.config import CoreSettings
from investment_steward_core.domain import (
    PluginInstallation,
    PluginInstallationState,
    PluginManifest,
    PluginUiSlot,
)
from investment_steward_core.signing import verify_manifest_integrity
from investment_steward_core.slots import MOUNT_OWN_PAGE

_KNOWN_SCHEMAS = {"OHLCV", "Evidence", "Analysis", "LearningUnit", "Notification"}


def builtin_plugin_manifests() -> list[PluginManifest]:
    return [
        PluginManifest(
            publisher="investment-steward",
            plugin_id="official.cn-market-data",
            release_version="0.1.0",
            display_name="中国市场行情",
            description="提供 A 股与 ETF 的 OHLCV/K 线、交易日历与数据时效信息。",
            plugin_type="evidence_provider",
            license="official-fixture",
            capabilities=["read_market_data", "submit_evidence"],
            ui_slots=[PluginUiSlot(slot="invest.market_view", level="L3")],
            schema_versions={"OHLCV": "1.0", "Evidence": "1.0"},
            entrypoint="market.candles",
            artifact_sha256="fixture-market-data-0.1.0",
            signature="unsigned-development-fixture",
            supports_markets=["CN"],
        ),
        PluginManifest(
            publisher="investment-steward",
            plugin_id="official.portfolio-health",
            release_version="0.1.0",
            display_name="组合健康检查",
            description="分析集中度、资产暴露和已确认投资逻辑的观察条件。",
            plugin_type="analyzer",
            license="official-fixture",
            capabilities=["read_portfolio", "read_thesis", "run_analysis"],
            ui_slots=[PluginUiSlot(slot="today.brief", level="L3")],
            schema_versions={"Analysis": "1.0"},
            entrypoint="portfolio.health",
            artifact_sha256="fixture-portfolio-health-0.1.0",
            signature="unsigned-development-fixture",
            supports_markets=["CN"],
        ),
        PluginManifest(
            publisher="investment-steward",
            plugin_id="official.investing-learning",
            release_version="0.1.0",
            display_name="投资学习教练",
            description="提供课程、练习与反思任务，不改变投资原则。",
            plugin_type="learning_provider",
            license="official-fixture",
            capabilities=["submit_learning_unit"],
            ui_slots=[PluginUiSlot(slot="today.learning", level="L2")],
            schema_versions={"LearningUnit": "1.0"},
            entrypoint="learning.unit",
            artifact_sha256="fixture-investing-learning-0.1.0",
            signature="unsigned-development-fixture",
            supports_markets=["CN"],
        ),
    ]


def registry_entries() -> list[tuple[dict, PluginManifest]]:
    """读取注册表中的原始 manifest（payload, model）。原始 dict 用于签名校验，
    model 用于业务字段；签名覆盖的是原始 payload，不是模型重序列化，避免默认值漂移。"""
    default_registry = Path(__file__).resolve().parents[4] / "plugins"
    registry_dir = Path(os.environ.get("STEWARD_PLUGIN_REGISTRY_DIR", str(default_registry)))
    entries: list[tuple[dict, PluginManifest]] = []
    if registry_dir.exists():
        for manifest_path in sorted(registry_dir.rglob("manifest.json")):
            try:
                payload = json.loads(manifest_path.read_text(encoding="utf-8"))
                entries.append((payload, PluginManifest.model_validate(payload)))
            except (OSError, ValueError):
                continue
    return entries


def plugin_manifests() -> list[PluginManifest]:
    entries = registry_entries()
    return [model for _, model in entries] or builtin_plugin_manifests()


def manifest_index() -> dict[str, PluginManifest]:
    return {manifest.plugin_id: manifest for manifest in plugin_manifests()}


def manifest_slots_index() -> dict[str, list[PluginUiSlot]]:
    return {
        manifest.plugin_id: manifest.ui_slots for manifest in plugin_manifests()
    }


def enabled_own_page_plugins(installations: list[PluginInstallation]) -> list[str]:
    """当前 ENABLED 且 mount=own_page 的插件列表（用于 app.library 配额）。"""
    manifests = manifest_index()
    return [
        installation.plugin_id
        for installation in installations
        if installation.state == PluginInstallationState.ENABLED
        and manifests.get(installation.plugin_id) is not None
        and manifests[installation.plugin_id].mount == MOUNT_OWN_PAGE
    ]


def pinned_public_key_pem(settings: CoreSettings) -> str:
    try:
        return settings.plugin_public_key_file.read_text(encoding="utf-8")
    except OSError as error:
        raise ValueError(
            f"缺少插件发布者公钥文件：{settings.plugin_public_key_file}"
        ) from error


def verified_registry_manifest(
    plugin_id: str,
    settings: CoreSettings,
    *,
    entries_fn: Callable[[], list[tuple[dict, PluginManifest]]] = registry_entries,
    public_key_fn: Callable[[CoreSettings], str] = pinned_public_key_pem,
) -> PluginManifest:
    """找到注册表中该插件的原始 manifest 并通过 Ed25519 签名 + SHA-256 校验。

    仅注册表中的有签名且未篡改的 manifest 可作为安装来源；找不到或不通过一律拒绝。
    """
    entries = [entry for entry in entries_fn() if entry[1].plugin_id == plugin_id]
    if not entries:
        raise ValueError(f"插件 {plugin_id} 不在已签名注册表中，拒绝安装")
    for payload, model in entries:
        verify_manifest_integrity(payload, public_key_fn(settings))
        return model
    raise ValueError(f"插件 {plugin_id} 未通过签名/完整性校验，拒绝安装")


def verified_registry_manifest_version(
    plugin_id: str,
    version: str,
    settings: CoreSettings,
    *,
    entries_fn: Callable[[], list[tuple[dict, PluginManifest]]] = registry_entries,
    public_key_fn: Callable[[CoreSettings], str] = pinned_public_key_pem,
) -> PluginManifest:
    """按精确版本取注册表 manifest，并验签/校验哈希；找不到该版本或校验失败一律拒绝。"""
    entries = [
        entry
        for entry in entries_fn()
        if entry[1].plugin_id == plugin_id and entry[1].release_version == version
    ]
    if not entries:
        raise ValueError(f"插件 {plugin_id}@{version} 不在已签名注册表中")
    for payload, model in entries:
        verify_manifest_integrity(payload, public_key_fn(settings))
        return model
    raise ValueError(f"插件 {plugin_id}@{version} 未通过签名/完整性校验")


def schema_support_check(manifest: PluginManifest) -> None:
    """兼容性预检：插件声明的每类 schema 都必须是 Core 已知的产出 schema。

    未知 schema 说明候选与当前 Core 不兼容 → 属健康检查失败，不进入原子切换。
    """
    unknown = sorted(set(manifest.schema_versions) - _KNOWN_SCHEMAS)
    if unknown:
        raise ValueError(f"插件 {manifest.plugin_id} 声明了 Core 未知的 schema：{','.join(unknown)}")


def health_check(
    manifest: PluginManifest,
    settings: CoreSettings,
    *,
    entries_fn: Callable[[], list[tuple[dict, PluginManifest]]] = registry_entries,
    public_key_fn: Callable[[CoreSettings], str] = pinned_public_key_pem,
) -> None:
    """更新事务的健康检查：签名/哈希完整性 + schema 兼容性预检，任一失败即回滚。"""
    schema_support_check(manifest)
    # 完整性已在取 manifest 时验签，这里复用同一锚，确保切到候选前再次确认。
    verified_registry_manifest_version(
        manifest.plugin_id,
        manifest.release_version,
        settings,
        entries_fn=entries_fn,
        public_key_fn=public_key_fn,
    )
