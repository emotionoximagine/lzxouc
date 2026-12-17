"""模型服务多方案域路由：用量统计、方案 CRUD/激活/连通性测试、草稿态探测。

A06 后续批次（分层解耦）：把 `/model-usage`、8 条 `/model-profiles/*` 路由及
`ModelProfileRequest` / `ModelProbeRequest` 从 `api/app.py` 整体迁出。
**只搬位置、不改行为**：函数体、状态码与错误响应形状逐字保留；
路由清单由 `scripts/route_inventory.py` 比对一致。

边界：凭据后端经 `collaborators()` 按调用时取（保留测试 patch `api.app.resolve_store`）；
模型出网调用统一经 `model_client` 模块（测试 patch 模块属性对两处同时生效）。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from investment_steward_core import model_client
from investment_steward_core.api.deps import collaborators
from investment_steward_core.core_state import CoreState
from investment_steward_core.domain import ModelProfile


class ModelProfileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(min_length=1, max_length=200)
    credential_ref: str = Field(min_length=1, max_length=200)
    # 方案级模型调用超时（秒）：None = 内置默认；推理型模型可放宽（30–1800）。
    timeout_secs: int | None = Field(default=None, ge=30, le=1800)


class ModelProbeRequest(BaseModel):
    """草稿态模型连接探测（弹窗内「测连通性 / 拉取模型」）：只读，不落库、不写凭据。

    与创建方案的区别：`credential_ref` 允许是**尚未保存的明文密钥**（先试后存），
    也允许留空（本地 Ollama / One API 等无需密钥的端点）。任何字段都不会被持久化。
    """

    base_url: str = Field(min_length=1, max_length=500)
    model: str = Field(default="", max_length=200)
    credential_ref: str = Field(default="", max_length=500)
    timeout_secs: int | None = Field(default=None, ge=30, le=1800)


def build_model_profiles_router(
    require_session: Callable[..., Any],
    audit: Callable[..., None],
) -> APIRouter:
    """构造模型方案路由（依赖由 `api/app.py` 注入，见 `api/deps.py` 说明）。"""
    router = APIRouter()

    # ---- 模型用量与多方案（G3-3）：同一时刻恰好一个「使用中」 ----

    @router.get("/model-usage")
    def model_usage(window: str = "7d", core: CoreState = Depends(require_session)) -> dict[str, object]:
        """模型用量（F01）：按方案聚合窗口内的调用次数/结果/token 三项/耗时。

        usage 缺失的调用 token 记 null（聚合 COALESCE 求和不猜 0，同时给出 usage_missing
        计数）；window 仅支持 7d / 30d。
        """
        windows = {"7d": 7, "30d": 30}
        if window not in windows:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="window 仅支持 7d | 30d")
        from datetime import timedelta

        return {
            "ok": True,
            "window": window,
            "since": (datetime.now(UTC) - timedelta(days=windows[window])).isoformat(),
            "summaries": core.database.summarize_model_usage(windows[window]),
            "recent_calls": core.database.list_recent_model_calls(windows[window]),
            "note": "保留已知用量，缺失或部分缺失会明确标注；retried_calls 为发生第二次请求的调用数，失败请求也可能计费。",
        }

    @router.get("/model-profiles", response_model=list[ModelProfile])
    def list_model_profiles(core: CoreState = Depends(require_session)) -> list[ModelProfile]:
        return core.database.list_model_profiles()

    @router.post("/model-profiles", response_model=ModelProfile, status_code=status.HTTP_201_CREATED)
    def create_model_profile(
        body: ModelProfileRequest, core: CoreState = Depends(require_session)
    ) -> ModelProfile:
        profile = ModelProfile(profile_id=uuid4(), **body.model_dump())
        core.database.upsert_model_profile(profile)
        audit(core, "model_profile.created", "model_profile", str(profile.profile_id))
        return profile

    @router.put("/model-profiles/{profile_id}", response_model=ModelProfile)
    def update_model_profile(
        profile_id: UUID, body: ModelProfileRequest, core: CoreState = Depends(require_session)
    ) -> ModelProfile:
        """编辑模型方案（名称/端点/模型/凭据引用）：保留 profile_id、状态与创建时间，updated_at 刷新。"""
        existing = core.database.get_model_profile(profile_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="model profile not found")
        updated = existing.model_copy(update={**body.model_dump(), "updated_at": datetime.now(UTC)})
        core.database.upsert_model_profile(updated)
        audit(core, "model_profile.updated", "model_profile", str(profile_id))
        return updated

    @router.post("/model-profiles/{profile_id}/activate", response_model=ModelProfile)
    def activate_model_profile(
        profile_id: UUID, core: CoreState = Depends(require_session)
    ) -> ModelProfile:
        try:
            activated = core.database.set_active_model_profile(profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        audit(core, "model_profile.activated", "model_profile", str(profile_id))
        return activated

    @router.post("/model-profiles/{profile_id}/test", response_model=dict[str, object])
    def test_model_profile(
        profile_id: UUID, core: CoreState = Depends(require_session)
    ) -> dict[str, object]:
        profile = core.database.get_model_profile(profile_id)
        if profile is None:
            raise HTTPException(status_code=404, detail="model profile not found")
        if not core.settings.model_access_enabled:
            return {"ok": False, "latency_ms": 0, "detail": "模型出网已关闭（STEWARD_MODEL_ACCESS=0），无法真实测试"}
        store = collaborators().resolve_store(core.database)
        api_key = model_client.resolve_credential(store, profile.credential_ref)
        if not api_key:
            return {
                "ok": False,
                "latency_ms": 0,
                "detail": (
                    f"关联凭据「{profile.credential_ref}」在凭据库中不存在。"
                    "三种填法任选：直接粘贴 sk- 明文密钥（自动加密存入本机凭据库）、"
                    "填 key_id（如 model_api_key）、或填凭据尾号（自动匹配）。"
                ),
            }
        try:
            reply = model_client.call_active_model(
                profile,
                store,
                model_client.format_messages(
                    "你是投资管家用于连通性测试的小助手，只回复一个词：ok。",
                    "连通性测试",
                ),
            purpose="连通性测试",
            )
        except model_client.ModelUnavailable as exc:
            return {"ok": False, "latency_ms": 0, "detail": f"模型不可用：{exc}"}
        audit(core, "model_profile.tested", "model_profile", str(profile_id))
        return {
            "ok": True,
            "latency_ms": reply.latency_ms,
            "detail": f"真实调用成功（模型 {reply.model} 应答 {len(reply.content)} 字）。",
        }

    # —— 草稿态探测（2026-09-10 用户要求）：弹窗内「测连通性看延迟」+「拉取模型」——
    # 都是只读探测：端点/模型/密钥由请求体给出（密钥可以是尚未保存的明文），
    # 不读模型方案表、不写凭据库，因此「点一下测试」不会产生任何配置副作用。
    # 路由字面量注册在 `/{profile_id}` 之前，避免被参数化路由抢先匹配。
    def _probe_target(
        core: CoreState, body: ModelProbeRequest
    ) -> tuple[str, str] | dict[str, object]:
        """解析探测目标：返回 (api_key, "") 或直接返回失败响应 dict。"""
        ref = (body.credential_ref or "").strip()
        store = collaborators().resolve_store(core.database)
        api_key = model_client.resolve_probe_api_key(store, ref)
        if ref and not api_key:
            return {
                "ok": False,
                "models": [],
                "latency_ms": 0,
                "detail": f"凭据引用「{ref}」在本机凭据库中不存在，也不像明文密钥；请粘贴 sk-… 密钥、填 key_id 或凭据尾号。",
            }
        return (api_key, "")

    @router.post("/model-profiles/probe", response_model=dict[str, object])
    def probe_model_connection(
        body: ModelProbeRequest, core: CoreState = Depends(require_session)
    ) -> dict[str, object]:
        """弹窗内「测连通性」：用当前表单参数试调一次，返回真实延迟（毫秒）。"""
        if not core.settings.model_access_enabled:
            return {"ok": False, "models": [], "latency_ms": 0, "detail": "模型出网已关闭（STEWARD_MODEL_ACCESS=0），无法真实测试"}
        model_name = (body.model or "").strip()
        if not model_name:
            return {"ok": False, "models": [], "latency_ms": 0, "detail": "请先填写模型名（可点「拉取模型」获取可选列表）"}
        resolved = _probe_target(core, body)
        if isinstance(resolved, dict):
            return resolved
        api_key = resolved[0]
        timeout = float(body.timeout_secs or model_client.MODEL_REQUEST_TIMEOUT)
        try:
            reply = model_client.probe_completion(body.base_url, model_name, api_key, timeout=timeout)
        except model_client.ModelUnavailable as exc:
            return {"ok": False, "models": [], "latency_ms": 0, "detail": f"模型不可用：{exc}"}
        except Exception as exc:  # noqa: BLE001 - 兜底：任何未预期异常都不让界面白屏
            return {"ok": False, "models": [], "latency_ms": 0, "detail": f"连通性测试失败：{exc}"}
        return {
            "ok": True,
            "models": [],
            "latency_ms": reply.latency_ms,
            "detail": f"真实调用成功（模型 {reply.model} 应答 {len(reply.content)} 字）。",
        }

    @router.post("/model-profiles/discover-models", response_model=dict[str, object])
    def discover_provider_models(
        body: ModelProbeRequest, core: CoreState = Depends(require_session)
    ) -> dict[str, object]:
        """弹窗内「拉取模型」：读取服务商 /models 列表（只读，不落库、不写凭据）。"""
        if not core.settings.model_access_enabled:
            return {"ok": False, "models": [], "latency_ms": 0, "detail": "模型出网已关闭（STEWARD_MODEL_ACCESS=0），无法拉取"}
        resolved = _probe_target(core, body)
        if isinstance(resolved, dict):
            return resolved
        api_key = resolved[0]
        timeout = float(body.timeout_secs or model_client.MODEL_REQUEST_TIMEOUT)
        try:
            models = model_client.list_provider_models(body.base_url, api_key, timeout)
        except model_client.ModelUnavailable as exc:
            return {"ok": False, "models": [], "latency_ms": 0, "detail": str(exc)}
        except Exception as exc:  # noqa: BLE001 - 网络/解析异常如实转述，不让界面白屏
            return {"ok": False, "models": [], "latency_ms": 0, "detail": f"拉取模型失败：{exc}"}
        return {"ok": True, "models": models, "latency_ms": 0, "detail": f"拉取到 {len(models)} 个模型。"}

    @router.delete("/model-profiles/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_model_profile(
        profile_id: UUID, core: CoreState = Depends(require_session)
    ) -> None:
        core.database.delete_model_profile(profile_id)
        audit(core, "model_profile.deleted", "model_profile", str(profile_id))

    return router
