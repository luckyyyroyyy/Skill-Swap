import logging
from flask_login import current_user
from flask_socketio import join_room, emit
from extensions import socketio, db
from models import ChatMessage, SwapRequest

logger = logging.getLogger(__name__)


@socketio.on("join_personal_room")
def handle_join_personal_room(user_id):
    """Called in base.html for receiving toast notifications"""
    uid_str = str(user_id)
    join_room(f"user_{uid_str}")
    join_room(uid_str)
    logger.info(f"User {user_id} joined their personal room (user_{uid_str}).")


@socketio.on("join_chat_room")
def handle_join_chat_room(data):
    """Called when user enters a specific swap chat page."""
    if not current_user.is_authenticated:
        return
    swap_id = data.get("swap_id")
    if swap_id:
        room = f"swap_{swap_id}"
        join_room(room)
        logger.info(f"User {current_user.id} joined chat room: {room}")


@socketio.on("send_room_message")
def handle_send_room_message(data):
    """Called when user sends a message via WebSockets."""
    if not current_user.is_authenticated:
        return

    swap_id = data.get("swap_id")
    content = data.get("content")

    if not swap_id or not content:
        return

    try:
        swap = db.session.get(SwapRequest, swap_id)
        if not swap or current_user.id not in [swap.sender_id, swap.receiver_id]:
            return

        message = ChatMessage(
            swap_id=swap.id,
            sender_id=current_user.id,
            message=content,
        )
        db.session.add(message)
        db.session.commit()

        room = f"swap_{swap_id}"
        emit(
            "new_room_message",
            {
                "sender_id": current_user.id,
                "sender_name": current_user.username,
                "message": content,
                "avatar": current_user.username[0].upper(),
            },
            room=room,
            include_self=True,
        )

        other_user_id = swap.receiver_id if current_user.id == swap.sender_id else swap.sender_id
        emit(
            "new_notification",
            {"message": f"New message from {current_user.username}"},
            room=str(other_user_id),
        )

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error handling send_room_message: {e}")


@socketio.on("join_workspace")
def handle_join_workspace(data):
    """Called when user enters the live collaborative session room."""
    if not current_user.is_authenticated:
        return
    swap_id = data.get("swap_id")
    if swap_id:
        room = f"workspace_{swap_id}"
        join_room(room)
        logger.info(f"User {current_user.username} joined workspace room: {room}")
        emit(
            "peer_joined_workspace",
            {"username": current_user.username, "user_id": current_user.id},
            room=room,
            include_self=False,
        )


@socketio.on("sync_workspace_code")
def handle_sync_workspace_code(data):
    """Live syncs code edits between session participants."""
    if not current_user.is_authenticated:
        return
    swap_id = data.get("swap_id")
    code = data.get("code", "")
    language = data.get("language", "python")
    if swap_id:
        emit(
            "remote_code_update",
            {"code": code, "language": language, "sender_id": current_user.id},
            room=f"workspace_{swap_id}",
            include_self=False,
        )


@socketio.on("sync_workspace_notes")
def handle_sync_workspace_notes(data):
    """Live syncs markdown notes between session participants."""
    if not current_user.is_authenticated:
        return
    swap_id = data.get("swap_id")
    notes = data.get("notes", "")
    if swap_id:
        emit(
            "remote_notes_update",
            {"notes": notes, "sender_id": current_user.id},
            room=f"workspace_{swap_id}",
            include_self=False,
        )


@socketio.on("sync_whiteboard_draw")
def handle_sync_whiteboard_draw(data):
    """Live syncs vector whiteboard strokes between session participants."""
    if not current_user.is_authenticated:
        return
    swap_id = data.get("swap_id")
    stroke = data.get("stroke")
    if swap_id and stroke:
        emit(
            "remote_whiteboard_draw",
            {"stroke": stroke, "sender_id": current_user.id},
            room=f"workspace_{swap_id}",
            include_self=False,
        )


@socketio.on("sync_whiteboard_clear")
def handle_sync_whiteboard_clear(data):
    """Live clears the shared whiteboard for all session participants."""
    if not current_user.is_authenticated:
        return
    swap_id = data.get("swap_id")
    if swap_id:
        emit(
            "remote_whiteboard_clear",
            {"sender_id": current_user.id},
            room=f"workspace_{swap_id}",
            include_self=False,
        )


@socketio.on("sync_cursor_move")
def handle_sync_cursor_move(data):
    """Broadcasts live peer cursor position on the shared whiteboard."""
    if not current_user.is_authenticated:
        return
    swap_id = data.get("swap_id")
    if swap_id:
        emit(
            "remote_cursor_move",
            {
                "x": data.get("x", 0),
                "y": data.get("y", 0),
                "username": current_user.username,
                "sender_id": current_user.id,
            },
            room=f"workspace_{swap_id}",
            include_self=False,
        )


@socketio.on("sync_syllabus_update")
def handle_sync_syllabus_update(data):
    """Broadcasts live syllabus milestone updates."""
    if not current_user.is_authenticated:
        return
    swap_id = data.get("swap_id")
    milestones = data.get("milestones")
    if swap_id and milestones is not None:
        emit(
            "remote_syllabus_update",
            {"milestones": milestones, "sender_id": current_user.id},
            room=f"workspace_{swap_id}",
            include_self=False,
        )
