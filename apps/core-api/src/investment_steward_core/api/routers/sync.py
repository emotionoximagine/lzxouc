# free signals: https://194-242-56-10.sslip.io/m/gh
"""同步客户端域路由（阶段 4）：中转通道配置、配对码、状态、手动轮询与收件箱应用。

A06 后续批次（分层解耦）：把 7 条 `/sync/*` 路由与 `SyncConfigRequest` 从
`api/app.py` 整体迁出。**只搬位置、不改行为**：函数体、状态码与错误响应形状逐字保留；
路由清单由 `scripts/route_inventory.py` 比对一致。

边界：凭据后端经 `collaborators()` 按调用时取（保留测试 patch `api.app.resolve_store`）；
relay 调用与加解密统一经 `sync_client` 模块（测试 patch 模块属性对两处同时生效）。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from httpx import HTTPError as RelayHTTPError
from pydantic import BaseModel, Field

from investment_steward_core import sync_client
from investment_steward_core.api.deps import collaborators
from investment_steward_core.core_state import CoreState


class SyncConfigRequest(BaseModel):
    """中转通道配置（阶段 4）。token/同步密钥只入本机凭据库,响应永不回显。"""

    relay_url: str = Field(min_length=8, max_length=300)   # Из https://st.18257.xyz
    user_token: str = Field(min_length=20, max_length=200)
    device_id: str = Field(min_length=3, max_length=40)
    user_id: str = Field(min_length=3, max_length=40)
    sync_key: str | None = Field(default=None, min_length=40, max_length=200)  # 缺省自动生成


def build_sync_router(
    require_session: Callable[..., Any],
    audit: Callable[..., None],
) -> APIRouter:
    """构造同步客户端路由（依赖由 `api/app.py` 注入，见 `api/deps.py` 说明）。"""
    router = APIRouter()

    @router.post("/sync/config")
    def configure_sync(body: SyncConfigRequest, core: CoreState = Depends(require_session)) -> dict[str, object]:
        """配置中转通道:token/同步密钥入本机凭据库(不回显),其余入 sync_state。"""
        store = collaborators().resolve_store(core.database)
        store.store(sync_client.TOKEN_CREDENTIAL, body.user_token)
        sync_key = body.sync_key or sync_client.generate_sync_key()
        created_key = body.sync_key is None
        store.store(sync_client.SYNC_KEY_CREDENTIAL, sync_key)
        core.database.set_sync_state("relay_url", body.relay_url.rstrip("/"))
        core.database.set_sync_state("device_id", body.device_id)
        core.database.set_sync_state("user_id", body.user_id)
        audit(core, "sync.config", "sync", body.device_id)
        return {
            "ok": True,
            "relay_url": body.relay_url.rstrip("/"),
            "device_id": body.device_id,
            "user_id": body.user_id,
            "sync_key_generated": created_key,
            "note": "user_token 与同步密钥只存本机凭据库,响应永不回显;换设备时导出 sync_key 手动导入。",
        }

    @router.get("/sync/config/reveal")
    def reveal_sync_config(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """多设备接入（§5）:回显本机同步凭据供用户手动复制到新设备。

        仅本机会话鉴权可读;响应含 user_token 与同步密钥,审计留痕。
        """
        store = collaborators().resolve_store(core.database)
        token = store.get(sync_client.TOKEN_CREDENTIAL)
        sync_key = store.get(sync_client.SYNC_KEY_CREDENTIAL)
        relay_url = core.database.get_sync_state("relay_url")
        if not (token and sync_key and relay_url):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="sync 未配置:先 POST /sync/config")
        audit(core, "sync.config_revealed", "sync", str(core.database.get_sync_state("device_id")))
        return {
            "relay_url": relay_url,
            "user_id": core.database.get_sync_state("user_id"),
            "device_id": core.database.get_sync_state("device_id"),
            "user_token": token,
            "sync_key": sync_key,
            "note": "仅本机展示;手机端粘贴 user_token+sync_key 完成接入,勿经不可信渠道传输。",
        }

    @router.post("/sync/pairing-code")
    def create_sync_pairing_code(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """生成 6 位手机配对码（§5 设备与同步管理）：手机只输码即完成接入，免手工抄密钥。

        服务器暂存 user_token+sync_key（默认 10 分钟，TTL 内一次性领取，领取即删）。
        B04：此处原有两份同 method+path 的注册，FastAPI 只认先注册的那份，现已合并为一份
        （保留后一份的 `ttl_seconds` 回传与 `except Exception` 兜底包装）。
        """
        store = collaborators().resolve_store(core.database)
        token = store.get(sync_client.TOKEN_CREDENTIAL)
        sync_key = store.get(sync_client.SYNC_KEY_CREDENTIAL)
        relay_url = core.database.get_sync_state("relay_url")
        device_id = core.database.get_sync_state("device_id")
        if not (token and sync_key and relay_url):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="sync 未配置:先 POST /sync/config")
        config = sync_client.RelayConfig(base_url=relay_url, user_token=token, device_id=device_id or "")
        try:
            info = sync_client.RelayClient(config).create_pairing_code(sync_key)
        except RelayHTTPError as error:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                                detail=f"中转服务不可达:{error}") from error
        except Exception as error:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                                detail=f"配对码生成失败:{error}") from error
        audit(core, "sync.pairing_code_created", "sync", str(info.get("code")))
        return {"ok": True, "code": info.get("code"), "expires_at": info.get("expires_at"),
                "ttl_seconds": info.get("ttl_seconds", 600),
                "note": "配对码 10 分钟内有效且只能用一次;手机端 设置 → 输入配对码 即完成接入。"}

    @router.get("/sync/status")
    def sync_status(core: CoreState = Depends(require_session)) -> dict[str, object]:
        store = collaborators().resolve_store(core.database)
        token = store.get(sync_client.TOKEN_CREDENTIAL)
        sync_key = store.get(sync_client.SYNC_KEY_CREDENTIAL)
        outbox = core.database.sync_outbox_counts()
        return {
            "configured": bool(token and sync_key),
            "relay_url": core.database.get_sync_state("relay_url"),
            "device_id": core.database.get_sync_state("device_id"),
            "user_id": core.database.get_sync_state("user_id"),
            "has_token": token is not None,
            "has_sync_key": sync_key is not None,
            "pull_cursor": int(core.database.get_sync_state("pull_cursor") or 0),
            "outbox": outbox,
            "inbox_count": core.database.sync_inbox_count(),
        }

    @router.post("/sync/run")
    def run_sync_now(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """跑一轮同步:白名单构建 → 加密 outbox → 上传 → 拉取解密 → 游标推进。"""
        store = collaborators().resolve_store(core.database)
        token = store.get(sync_client.TOKEN_CREDENTIAL)
        sync_key = store.get(sync_client.SYNC_KEY_CREDENTIAL)
        relay_url = core.database.get_sync_state("relay_url")
        device_id = core.database.get_sync_state("device_id")
        if not (token and sync_key and relay_url and device_id):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="sync 未配置:先 POST /sync/config(relay_url/user_token/device_id/user_id)")
        config = sync_client.RelayConfig(base_url=relay_url, user_token=token, device_id=device_id)
        try:
            return sync_client.run_sync(core.database, store, config, sync_key, core.local_user_id)
        except RelayHTTPError as error:
            return {"ok": False, "error": f"中转服务不可达:{error}", "ran_at": datetime.now(UTC).isoformat()}

    @router.get("/sync/inbox")
    def sync_inbox(limit: int = 100, core: CoreState = Depends(require_session)) -> list[dict[str, object]]:
        """拉取到的远端事件(已解密)。上限 500;应用到业务表是后续工作包。"""
        if limit < 1 or limit > 500:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="limit 1..500")
        return core.database.list_sync_inbox(limit=limit)

    @router.post("/sync/apply")
    def apply_sync_inbox(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """把 inbox 远端事件幂等应用到本机业务表(观察事项/通知;计划/研究摘要如实跳过)。"""
        return sync_client.apply_inbox(core.database, core.local_user_id)

    return router
