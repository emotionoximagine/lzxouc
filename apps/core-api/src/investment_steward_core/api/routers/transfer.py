# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""量化制品申请制中转域路由（阶段 5）：申请、审批、封包上传与解包领取。

A06 后续批次（分层解耦）：把 5 条 `/transfer/*` 路由与 4 个请求模型从
`api/app.py` 整体迁出。**只搬位置、不改行为**：函数体、状态码与错误响应形状逐字保留；
路由清单由 `scripts/route_inventory.py` 比对一致。

边界：凭据后端经 `collaborators()` 按调用时取（保留测试 patch `api.app.resolve_store`）；
中转调用与封包/验签统一经 `sync_client` 模块（测试 patch 模块属性对两处同时生效）。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from httpx import HTTPError as RelayHTTPError
from pydantic import BaseModel, Field

from investment_steward_core import sync_client
from investment_steward_core.api.deps import collaborators
from investment_steward_core.core_state import CoreState


class TransferRequestCreate(BaseModel):
    """接收方申请（阶段 5 / §7.1）。类型白名单冻结。"""

    artifact_type: str = Field(pattern="^(parameter_set|model_weights|strategy_pack|dataset|backtest_result)$")
    note: str = Field(default="", max_length=500)


class TransferDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")


class TransferSendRequest(BaseModel):
    """发送方封包上传。payload 为制品明文结构,本模块负责加密与签名。"""

    artifact_type: str = Field(pattern="^(parameter_set|model_weights|strategy_pack|dataset|backtest_result)$")
    version: int = Field(default=1, ge=1, le=10000)
    payload: dict[str, Any]
    snapshot_hash: str | None = Field(default=None, max_length=120)  # 数据快照口径(如 data_snapshot 哈希)


class TransferReceiveRequest(BaseModel):
    """接收方开包。元数据缺省时自动取收件箱 transfer.announced 公告。"""

    artifact_type: str | None = None
    version: int | None = None
    sha256: str | None = None
    signature: str | None = None
    snapshot_hash: str | None = None


def build_transfer_router(
    require_session: Callable[..., Any],
    audit: Callable[..., None],
) -> APIRouter:
    """构造申请制中转路由（依赖由 `api/app.py` 注入，见 `api/deps.py` 说明）。"""
    router = APIRouter()

    def _transfer_client(core: CoreState) -> tuple[sync_client.TransferClient, str]:
        store = collaborators().resolve_store(core.database)
        token = store.get(sync_client.TOKEN_CREDENTIAL)
        relay_url = core.database.get_sync_state("relay_url")
        device_id = core.database.get_sync_state("device_id")
        if not (token and relay_url and device_id):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="sync 未配置:先 POST /sync/config")
        return sync_client.TransferClient(sync_client.RelayConfig(
            base_url=relay_url, user_token=token, device_id=device_id
        )), (store.get(sync_client.SYNC_KEY_CREDENTIAL) or "")

    @router.post("/transfer/requests")
    def create_transfer_request(body: TransferRequestCreate,
                                core: CoreState = Depends(require_session)) -> dict[str, object]:
        """接收方向中转登记申请(类型白名单);未获显式同意前无人可上传。"""
        client, _ = _transfer_client(core)
        try:
            return client.create_request(body.artifact_type, body.note)
        except RelayHTTPError as error:
            return {"ok": False, "error": f"中转服务不可达:{error}"}

    @router.get("/transfer/requests")
    def list_transfer_requests(core: CoreState = Depends(require_session)) -> list[dict[str, object]]:
        client, _ = _transfer_client(core)
        return client.list_requests()

    @router.post("/transfer/requests/{request_id}/decide")
    def decide_transfer(request_id: str, body: TransferDecisionRequest,
                        core: CoreState = Depends(require_session)) -> dict[str, object]:
        client, _ = _transfer_client(core)
        try:
            return client.decide(request_id, body.decision)
        except RelayHTTPError as error:
            return {"ok": False, "error": f"中转服务拒绝:{error}"}

    @router.post("/transfer/requests/{request_id}/send")
    def send_transfer(request_id: str, body: TransferSendRequest,
                      core: CoreState = Depends(require_session)) -> dict[str, object]:
        """对已批准申请封包上传:本地加密 + HMAC 签名;完成后登记 transfer.announced 公告事件。"""
        if body.artifact_type not in sync_client.ALLOWED_ARTIFACT_TYPES:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                                detail=f"artifact_type 必须是 {list(sync_client.ALLOWED_ARTIFACT_TYPES)} 之一")
        client, sync_key = _transfer_client(core)
        if not sync_key:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="同步密钥缺失(先 /sync/config)")
        envelope = sync_client.seal_transfer(sync_key, artifact_type=body.artifact_type,
                                             version=body.version, payload=body.payload)
        try:
            result = client.send_approved(request_id, envelope)
        except RelayHTTPError as error:
            return {"ok": False, "error": f"上传被拒:{error}"}
        # 公告事件(加密):接收方下一轮 /sync/run 拉取后即可自动获得验签元数据
        core.database.enqueue_sync_event(
            "transfer.announced", f"transfer:{request_id}",
            sync_client.seal_payload(sync_key, {
                "request_id": request_id, "artifact_type": body.artifact_type,
                "version": body.version, "sha256": envelope["sha256"],
                "signature": envelope["signature"],
                "snapshot_hash": body.snapshot_hash or "",
            }),
        )
        return {"ok": True, "request_id": request_id, **result,
                "sha256": envelope["sha256"], "signature": envelope["signature"],
                "note": "公告事件已入 outbox,下一轮 /sync/run 上传;接收方 receive 将自动核对元数据。"}

    @router.post("/transfer/requests/{request_id}/receive")
    def receive_transfer(request_id: str, body: TransferReceiveRequest,
                         core: CoreState = Depends(require_session)) -> dict[str, object]:
        """领取一次性令牌下载密文 → 重算哈希 + 验 HMAC 签名 + 解密;元数据优先取公告事件。"""
        client, sync_key = _transfer_client(core)
        if not sync_key:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="同步密钥缺失(先 /sync/config)")
        meta = {k: getattr(body, k) for k in ("artifact_type", "version", "sha256", "signature", "snapshot_hash")}
        if not meta["sha256"] or not meta["signature"]:
            announced = None
            for event in core.database.list_sync_inbox(limit=500):
                if event["kind"] != "transfer.announced":
                    continue
                try:
                    payload = sync_client.open_payload(sync_key, event["payload"])
                except ValueError:
                    continue
                if payload.get("request_id") == request_id:
                    announced = payload
                    break
            if announced is None:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                    detail="收件箱中无该申请的公告事件;请先跑 /sync/run 或在请求中显式提供元数据")
            meta = {k: announced.get(k) for k in ("artifact_type", "version", "sha256", "signature", "snapshot_hash")}
        try:
            blob = client.receive_ready(request_id)
            opened = sync_client.open_transfer(sync_key, {
                "artifact_type": meta["artifact_type"], "version": int(meta["version"] or 1),
                "ciphertext": blob["ciphertext"], "sha256": meta["sha256"], "signature": meta["signature"],
            })
        except ValueError as error:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error
        except RelayHTTPError as error:
            return {"ok": False, "error": f"下载失败:{error}"}
        snapshot_note = str(meta.get("snapshot_hash") or "")
        return {
            "ok": True,
            "artifact_type": opened["artifact_type"],
            "version": opened["version"],
            "sha256": opened["sha256"],
            "signature_verified": True,
            "snapshot_hash": snapshot_note or None,
            "snapshot_note": (f"数据快照口径以发送方 metadata 为准:{snapshot_note}" if snapshot_note
                              else "发送方未提供快照口径,如实标注缺失"),
            "payload": opened["payload"],
            "note": "明文仅回传本机会话;导入业务表(参数集/策略包)是显式的后续操作。",
        }

    return router
