# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""存储维护域路由：备份清单/恢复、目录布局查看、生命周期与位置迁移。

A06 后续批次（分层解耦）：把 8 条 `/storage/*` 路由与 `StorageMigrateRequest`
从 `api/app.py` 整体迁出。**只搬位置、不改行为**：函数体、状态码与错误响应形状
逐字保留；路由清单由 `scripts/route_inventory.py` 比对一致。

边界：本域只经 `core.layout`、`storage.migration`、`storage.backup_restore` 与
`investment_steward_core.paths` 操作存储维护能力，不直接读写业务域的表。
`storage_guard`（协同/整库维护互斥）由 `api/app.py` 注入，避免子路由反向 import app。
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from investment_steward_core.core_state import CoreState
from investment_steward_core.paths import clear_pointer, load_pointer, pointer_file


class StorageMigrateRequest(BaseModel):
    """存储位置迁移请求（路线图 3.1 第 3 步）。目标目录必填，制品目录可选。"""

    target_user_data: str = Field(min_length=1, max_length=500)
    target_artifacts: str | None = Field(default=None, max_length=500)


def _pointer_active() -> bool:
    return load_pointer() is not None


def build_storage_router(
    require_session: Callable[..., Any],
    audit: Callable[..., None],
    storage_guard: Callable[..., Any],
) -> APIRouter:
    """构造存储维护路由（依赖由 `api/app.py` 注入，见 `api/deps.py` 说明）。"""
    router = APIRouter()

    # —— 存储位置（路线图 3.1 第 3 步）：查看 / 预览 / 迁移 / 校验 / 恢复默认 ——
    # E03（桌面端升级路线图 2026-09-18）：备份列表与从备份恢复——用户不看源码就能回答
    # 「最多能回到哪一天、那一天有哪些表会一起回滚」（整库快照：全部表一起回滚）。
    @router.get("/storage/backups")
    def list_storage_backups(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """备份清单：文件名 / 时间点 / 大小，按时间倒序（最近在前）。"""
        import sqlite3 as _sqlite3

        backup_dir = core.layout.backups
        items: list[dict[str, object]] = []
        for path in sorted(backup_dir.glob("steward-*.sqlite3"), reverse=True):
            try:
                stat = path.stat()
            except OSError:
                continue
            # 备份内关键表行数（只读连接；让「回滚到那一天」可感知）。
            table_counts: dict[str, int | None] = {}
            try:
                raw = _sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
                try:
                    for table in ("ai_research_reports", "holdings", "audit_events"):
                        try:
                            table_counts[table] = int(raw.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                        except _sqlite3.Error:
                            table_counts[table] = None
                finally:
                    raw.close()
            except _sqlite3.Error:
                table_counts = {"ai_research_reports": None, "holdings": None, "audit_events": None}
            items.append({
                "name": path.name,
                "bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
                "table_counts": table_counts,
            })
        return {
            "ok": True,
            "directory": str(backup_dir),
            "items": items,
            "rollback_scope": "整库快照：从任一份恢复会回滚全部表（持仓/研报/学习记录/审计等）到该时点",
            "note": "启动时在线轮换备份(rotate_backup),保留最近 7 份;恢复前也会强制产生回退点备份。",
        }

    @router.post("/storage/backups/{name}/restore")
    def restore_storage_backup(name: str, core: CoreState = Depends(storage_guard)) -> dict[str, object]:
        """从指定备份恢复当前库（E03）。

        临时副本先验证及迁移，通过后生成回退点再还原；复制失败自动回退，成功写审计。
        """
        import re as _re

        if not _re.fullmatch(r"steward-\d{8}-\d{6}(?:-\d+)?\.sqlite3", name):
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"备份文件名不合法：{name}")
        backup_path = core.layout.backups / name
        if not backup_path.exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"备份不存在：{name}")
        from investment_steward_core.storage.backup_restore import restore_backup

        try:
            rollback_point = restore_backup(backup_path, core.layout.database_file)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        audit(
            core,
            "storage.backup.restored",
            "database",
            name,
            {"backup_path": str(backup_path), "rollback_point": str(rollback_point)},
        )
        return {
            "ok": True,
            "restored_from": name,
            "rollback_point": str(rollback_point),
            "note": "恢复完成。整库已回到该备份时点；刷新应用即可看到恢复后的数据。回退点备份保留在备份目录。",
        }

    @router.get("/storage/layout")
    def get_storage_layout(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """当前目录布局与占用；pointer 指示是否处于用户自选位置。"""
        from investment_steward_core.storage import migration as storage_migration

        return {
            "version": core.layout.version,
            "user_data": str(core.layout.user_data),
            "cache": str(core.layout.cache),
            "artifacts": str(core.layout.artifacts),
            "install": str(core.layout.install) if core.layout.install else None,
            "database_file": str(core.layout.database_file),
            "backups": str(core.layout.backups),
            "pointer_file": str(pointer_file()),
            "pointer_active": load_pointer() is not None,
            "usage": storage_migration.measure(core.layout),
        }

    @router.get("/storage/lifecycle")
    def get_storage_lifecycle(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """本地数据生命周期（8.6）：存储占用 / 备份检查 / 数据库完整性 / 保留规则，全部本机可复算。"""
        import sqlite3 as _sqlite3

        from investment_steward_core.storage import migration as storage_migration

        backup_dir = core.layout.backups
        backups = sorted(backup_dir.glob("steward-*.sqlite3"))
        backup_items: list[dict[str, object]] = []
        for path in backups[-7:]:
            try:
                stat = path.stat()
                backup_items.append({
                    "file": path.name,
                    "bytes": stat.st_size,
                    "modified_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
                })
            except OSError:
                continue
        integrity_value = "unknown"
        try:
            raw = _sqlite3.connect(f"file:{core.layout.database_file}?mode=ro", uri=True)
            try:
                row = raw.execute("PRAGMA integrity_check").fetchone()
                integrity_value = str(row[0]) if row else "unknown"
            finally:
                raw.close()
        except _sqlite3.Error as error:
            integrity_value = f"检查失败:{error}"
        snap_dir = core.layout.artifacts / "data_snapshots"
        snapshots = sorted(snap_dir.glob("*")) if snap_dir.exists() else []
        return {
            "usage": storage_migration.measure(core.layout),
            "backups": {
                "directory": str(backup_dir),
                "count": len(backups),
                "retention_keep": 7,
                "latest": backup_items[-1] if backup_items else None,
                # E05（2026-09-19 落地）：说明与实现一致——启动 + 每日首次写入轮换，按时间跨度保留。
                "note": "启动时与每日首次写入时在线轮换备份(rotate_backup);保留最近 7 天日份+最近 4 周每周一份+至少最近 7 份;备份目录随用户数据目录走。",
            },
            "integrity": {"result": integrity_value, "method": "PRAGMA integrity_check(只读连接)"},
            "artifacts_breakdown": {"data_snapshots": {"count": len(snapshots), "path": str(snap_dir)}},
            "retention_rules": [
                "备份:保留最近 7 天日份+最近 4 周每周一份+至少最近 7 份(启动时与每日首次写入时轮换;恢复前强制回退点)。",
                "数据快照:内容寻址,同哈希复用,不自动删除。",
                "证据查重清理:POST /evidence/dedup 由用户显式触发,不自动执行。",
                "缓存目录独立于用户数据,不进入备份。",
            ],
        }

    @router.post("/storage/layout/migrate/preview")
    def preview_storage_migrate(
        body: StorageMigrateRequest, core: CoreState = Depends(require_session)
    ) -> dict[str, object]:
        """迁移预览：源占用、目标剩余空间、可行性结论；不写任何东西。"""
        from investment_steward_core.storage import migration as storage_migration

        return storage_migration.preview(core.layout, body.target_user_data, body.target_artifacts)

    @router.post("/storage/layout/migrate")
    def migrate_storage(
        body: StorageMigrateRequest, core: CoreState = Depends(require_session)
    ) -> dict[str, object]:
        """执行迁移：临时复制 + 哈希校验 + 配置切换；失败保留原目录。需重启 Core 生效。"""
        from investment_steward_core.storage import migration as storage_migration

        try:
            result = storage_migration.migrate(core.layout, body.target_user_data, body.target_artifacts)
        except storage_migration.MigrationError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{error.code}:{error.detail}") from error
        audit(core, "storage.migrated", "storage_layout", body.target_user_data)
        return result

    @router.post("/storage/layout/verify")
    def verify_storage(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """再次校验：迁移清单复核哈希 + SQLite quick_check。"""
        from investment_steward_core.storage import migration as storage_migration

        return storage_migration.verify(core.layout)

    @router.post("/storage/layout/reset-default")
    def reset_storage_location(core: CoreState = Depends(require_session)) -> dict[str, object]:
        """恢复默认位置：把数据迁回默认目录并删除位置指针；旧目录保留待用户确认。

        「默认位置」= 宿主兜底目录（桌面壳传的 --default-data-dir，如 Electron userData/data）；
        未提供时才退回编译期默认 %LOCALAPPDATA%\\InvestmentSteward\\data。
        """
        from investment_steward_core.storage import migration as storage_migration

        fallback = core.settings.default_data_dir
        default_dir = fallback if fallback is not None else Path(
            os.environ.get("LOCALAPPDATA", ".")
        ) / "InvestmentSteward" / "data"
        if default_dir.resolve() == core.layout.user_data.resolve() and not _pointer_active():
            clear_pointer()
            return {"ok": True, "migrated": False, "restart_required": False, "user_data": str(default_dir)}
        try:
            result = storage_migration.migrate(core.layout, str(default_dir))
        except storage_migration.MigrationError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{error.code}:{error.detail}") from error
        clear_pointer()
        audit(core, "storage.reset_default", "storage_layout", str(default_dir))
        return {**result, "migrated": True}

    return router
