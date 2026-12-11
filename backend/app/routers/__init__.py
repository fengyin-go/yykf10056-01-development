"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import business, irrigation, resource

# 轮灌专用路由必须排在通用 /api/{module} 之前，否则 /api/irrigation/board
# 会被通用路由当成“模块 irrigation 的记录 board”抢先匹配。
ROUTERS = [irrigation, resource, business]
