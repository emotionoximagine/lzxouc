"""插件能力目录：Core 声明的可用能力、资源边界与出网白名单。

从 `api/app.py` 下沉（分层解耦）：能力目录属于业务/策略层，既供 API 的
`/capabilities` 暴露，也供 `plugin_runtime` 聚合出网白名单；放在独立模块后，
服务模块不再反向 import `api.app`，消除二者之间的循环依赖。
"""

from __future__ import annotations

from investment_steward_core.domain import PluginCapability


def plugin_capabilities() -> list[PluginCapability]:
    empty_schema = {"type": "object", "additionalProperties": False}
    # 上下文通道（阶段5.2）：读取公开行情 / 读取持仓 / 读取投资逻辑为三个独立能力，
    # 授权粒度在安装预览中对用户可见，避免一个 `read_portfolio` 一并放开 Thesis。
    return [
        PluginCapability(
            capability_id="read_market_data",
            input_schema=empty_schema,
            output_schema={"$ref": "../schemas/candles.schema.json"},
            allowed_resource_types=["market_data"],
            scope="run",
            # E5：腾讯行情为主源、东财回退，两域均须授权（子域匹配经 runner `assert_host_allowed` 放行）。
            network_allowlist=["push2his.eastmoney.com", "web.ifzq.gtimg.cn"],
            rate_limit_per_minute=20,
        ),
        PluginCapability(
            capability_id="read_portfolio",
            input_schema=empty_schema,
            output_schema={"type": "object"},
            allowed_resource_types=["portfolio_holdings"],
            scope="user",
            requires_confirmation=True,
            retention="user_scoped",
        ),
        PluginCapability(
            capability_id="read_thesis",
            input_schema=empty_schema,
            output_schema={"type": "object"},
            allowed_resource_types=["thesis"],
            scope="user",
            requires_confirmation=True,
            retention="user_scoped",
        ),
        PluginCapability(
            capability_id="run_analysis",
            input_schema=empty_schema,
            output_schema={"type": "object"},
            allowed_resource_types=["analysis"],
            scope="run",
        ),
        PluginCapability(
            capability_id="submit_evidence",
            input_schema=empty_schema,
            output_schema={"$ref": "../schemas/evidence.schema.json"},
            allowed_resource_types=["public_evidence"],
            scope="run",
        ),
        PluginCapability(
            # 宏观雷达（official.macro-radar）：读取公开宏观经济数据（FRED/世界银行/统计局），
            # 出口域与 manifest network_allowlist 同源（D-11 拍板：FRED key 走 Core 凭据库，插件零密钥）。
            capability_id="read_public_evidence",
            input_schema=empty_schema,
            output_schema={"type": "object"},
            allowed_resource_types=["public_evidence"],
            scope="run",
            network_allowlist=["api.stlouisfed.org", "api.worldbank.org", "data.stats.gov.cn"],
            rate_limit_per_minute=20,
        ),
        PluginCapability(
            capability_id="submit_learning_unit",
            input_schema=empty_schema,
            output_schema={"type": "object"},
            allowed_resource_types=["learning"],
            scope="user",
            private_namespace_write=True,
        ),
        PluginCapability(
            # 研读图书馆（official.reading-library v0.2.0）：读取学习上下文（学习目标/复盘关键词/
            # 研究问题摘要）用于荐读与陪读；按 D-18 档案边界只读本机学习域，不改投资原则。
            capability_id="read_learning_context",
            input_schema=empty_schema,
            output_schema={"type": "object"},
            allowed_resource_types=["learning"],
            scope="user",
            retention="user_scoped",
        ),
    ]
