"""Real-Time WebSocket Collaboration Presence & File-Sync Hub."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.auth.security import AuthenticatedUser, get_project_role, get_user_by_token
from app.logging_config import audit_log

router = APIRouter(prefix="/api/projects", tags=["collaboration-ws"])


@dataclass
class _PeerConnection:
    websocket: WebSocket
    user_id: str
    username: str
    role: str


class ProjectCollaborationHub:
    """In-memory per-project WebSocket presence and real-time event broadcaster."""

    def __init__(self) -> None:
        self._rooms: dict[str, list[_PeerConnection]] = defaultdict(list)
        self._lock = asyncio.Lock()

    async def connect(self, project_id: str, websocket: WebSocket, user: AuthenticatedUser, role: str) -> _PeerConnection:
        peer = _PeerConnection(
            websocket=websocket,
            user_id=user.id,
            username=user.username,
            role=role,
        )
        async with self._lock:
            self._rooms[project_id].append(peer)
        await self.broadcast_presence(project_id)
        return peer

    async def disconnect(self, project_id: str, peer: _PeerConnection) -> None:
        async with self._lock:
            peers = self._rooms.get(project_id)
            if peers and peer in peers:
                peers.remove(peer)
            if peers is not None and len(peers) == 0:
                self._rooms.pop(project_id, None)
        await self.broadcast_presence(project_id)

    async def _get_peers_snapshot(self, project_id: str) -> list[_PeerConnection]:
        async with self._lock:
            return list(self._rooms.get(project_id, ()))

    def _build_presence_users(self, peers: list[_PeerConnection]) -> list[dict[str, str]]:
        seen: dict[str, dict[str, str]] = {}
        for p in peers:
            if p.user_id not in seen:
                seen[p.user_id] = {
                    "user_id": p.user_id,
                    "username": p.username,
                    "role": p.role,
                }
        return list(seen.values())

    async def broadcast_presence(self, project_id: str) -> None:
        peers = await self._get_peers_snapshot(project_id)
        if not peers:
            return
        payload = {
            "type": "presence",
            "project_id": project_id,
            "users": self._build_presence_users(peers),
        }
        await self._send_to_peers(project_id, peers, payload)

    async def broadcast_event(
        self,
        project_id: str,
        payload: dict[str, Any],
        exclude: Optional[_PeerConnection] = None,
    ) -> None:
        peers = await self._get_peers_snapshot(project_id)
        targets = [p for p in peers if p is not exclude]
        if not targets:
            return
        await self._send_to_peers(project_id, targets, payload)

    async def _send_to_peers(
        self,
        project_id: str,
        targets: list[_PeerConnection],
        payload: dict[str, Any],
    ) -> None:
        dead: list[_PeerConnection] = []
        for peer in targets:
            try:
                await peer.websocket.send_json(payload)
            except Exception:
                dead.append(peer)
        if dead:
            async with self._lock:
                room = self._rooms.get(project_id)
                if room:
                    for d in dead:
                        if d in room:
                            room.remove(d)
                    if not room:
                        self._rooms.pop(project_id, None)


collab_hub = ProjectCollaborationHub()


def _extract_bearer_token(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None


@router.websocket("/{project_id}/ws")
async def project_collab_websocket(
    websocket: WebSocket,
    project_id: str,
) -> None:
    token = _extract_bearer_token(websocket.headers.get("authorization"))
    user: Optional[AuthenticatedUser] = None
    accepted = False

    if token:
        user = get_user_by_token(token)
        if not user:
            await websocket.close(code=4401, reason="Authentication required")
            return
    else:
        await websocket.accept()
        accepted = True
        try:
            raw_auth = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
            auth_msg = json.loads(raw_auth)
        except (WebSocketDisconnect, asyncio.TimeoutError, json.JSONDecodeError):
            try:
                await websocket.close(code=4401, reason="Authentication required")
            except Exception:
                pass
            return

        if not isinstance(auth_msg, dict) or auth_msg.get("type") != "auth" or not isinstance(auth_msg.get("token"), str):
            await websocket.close(code=4401, reason="Authentication required")
            return

        user = get_user_by_token(auth_msg["token"])
        if not user:
            await websocket.close(code=4401, reason="Authentication required")
            return

    role = get_project_role(project_id, user.id)
    if not role:
        await websocket.close(code=4403, reason="Not authorized for this project")
        return

    if not accepted:
        await websocket.accept()
    peer = await collab_hub.connect(project_id, websocket, user, role)
    audit_log("collab_ws_connected", project_id=project_id, user_id=user.id, role=role)

    try:
        while True:
            raw_text = await websocket.receive_text()
            try:
                msg = json.loads(raw_text)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "detail": "Invalid JSON message"})
                continue

            if not isinstance(msg, dict):
                await websocket.send_json({"type": "error", "detail": "Message must be a JSON object"})
                continue

            msg_type = msg.get("type")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if msg_type == "file_saved":
                if role not in ("owner", "editor"):
                    await websocket.send_json({"type": "error", "detail": "Viewer role is read-only"})
                    continue
                event = {
                    "type": "file_saved",
                    "project_id": project_id,
                    "path": msg.get("path", ""),
                    "revision_id": msg.get("revision_id", ""),
                    "user_id": user.id,
                    "username": user.username,
                    "role": role,
                }
                await collab_hub.broadcast_event(project_id, event, exclude=peer)
                continue

            if msg_type == "cursor":
                event = {
                    "type": "cursor",
                    "project_id": project_id,
                    "path": msg.get("path", ""),
                    "line": msg.get("line", 1),
                    "user_id": user.id,
                    "username": user.username,
                    "role": role,
                }
                if "column" in msg:
                    event["column"] = msg["column"]
                await collab_hub.broadcast_event(project_id, event, exclude=peer)
                continue

            await websocket.send_json({"type": "error", "detail": f"Unsupported message type: {msg_type}"})
    except WebSocketDisconnect:
        pass
    finally:
        await collab_hub.disconnect(project_id, peer)
        audit_log("collab_ws_disconnected", project_id=project_id, user_id=user.id, role=role)
