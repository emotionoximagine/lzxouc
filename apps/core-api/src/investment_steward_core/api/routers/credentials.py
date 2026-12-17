# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""本机凭据库域路由（G3-1/G3-4）：响应永不回传明文，只回 last4 + updated_at + 后端。

A06 后续批次（分层解耦）：把 5 条 `/credentials/*` 路由与 `CredentialUpsertRequest`
从 `api/app.py` 整体迁出。**只搬位置、不改行为**：函数体、状态码与错误响应形状逐字保留；
路由清单由 `scripts/route_inventory.py` 比对一致。

边界：本域只经 `resolve_store`（经 `collaborators()` 按调用时取，保留测试补丁位）与
`probe_credential` 操作凭据库，不直接触碰业务域的表。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from investment_steward_core.api.deps import collaborators
from investment_steward_core.core_state import CoreState
from investment_steward_core.domain import CredentialRecord
from investment_steward_core.probe import probe_credential


class CredentialUpsertRequest(BaseModel):
    secret: str = Field(min_length=1, max_length=4096)


def build_credentials_router(
    require_session: Callable[..., Any],
    audit: Callable[..., None],
) -> APIRouter:
    """构造本机凭据库路由（依赖由 `api/app.py` 注入，见 `api/deps.py` 说明）。"""
    router = APIRouter()

    @router.get("/credentials", response_model=list[CredentialRecord])
    def list_credentials(core: CoreState = Depends(require_session)) -> list[CredentialRecord]:
        return collaborators().resolve_store(core.database).list_records()

    @router.get("/credentials/{key_id}", response_model=CredentialRecord)
    def get_credential(key_id: str, core: CoreState = Depends(require_session)) -> CredentialRecord:
        record = next(
            (
                item
                for item in collaborators().resolve_store(core.database).list_records()
                if item.key_id == key_id
            ),
            None,
        )
        if record is None:
            raise HTTPException(status_code=404, detail="credential not found")
        return record

    @router.put("/credentials/{key_id}", response_model=CredentialRecord)
    def upsert_credential(
        key_id: str,
        body: CredentialUpsertRequest,
        core: CoreState = Depends(require_session),
    ) -> CredentialRecord:
        record = collaborators().resolve_store(core.database).store(key_id, body.secret)
        audit(core, "credential.upserted", "credential", key_id)
        return record

    @router.delete("/credentials/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_credential(
        key_id: str, core: CoreState = Depends(require_session)
    ) -> None:
        collaborators().resolve_store(core.database).delete(key_id)
        audit(core, "credential.deleted", "credential", key_id)

    @router.post("/credentials/{key_id}/test", response_model=dict[str, object])
    def test_credential(key_id: str, core: CoreState = Depends(require_session)) -> dict[str, object]:
        secret = collaborators().resolve_store(core.database).get(key_id)
        result = probe_credential(key_id, secret)
        audit(core, "credential.tested", "credential", key_id)
        return result

    return router
