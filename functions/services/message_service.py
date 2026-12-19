import time
import uuid
from api.providers.firebase import FirestoreRepository

connections_repo = FirestoreRepository("connections")
followers_repo = FirestoreRepository("followers")
profiles_repo = FirestoreRepository("profiles")
rooms_repo = FirestoreRepository("conversationRooms")
messages_repo = FirestoreRepository("messages")

class MessageService:

    @staticmethod
    def _are_peers_allowed(uid_a: str, uid_b: str) -> bool:
        conn_id = f"{min(uid_a, uid_b)}_{max(uid_a, uid_b)}"
        conn = connections_repo.get(conn_id)
        if conn and conn.get("status") == "active":
            return True
        if followers_repo.get(f"{uid_a}_{uid_b}") or followers_repo.get(f"{uid_b}_{uid_a}"):
            return True
        return False

    @classmethod
    def send_message(cls, sender_uid: str, room_id: str, message_text: str, message_type: str = "text", attachments: list = None):
        room = rooms_repo.get(room_id)
        if not room:
            # Try to auto-create room if participants are connected or follow/following
            parts = room_id.split("_")
            if len(parts) == 2 and sender_uid in parts:
                receiver_uid = parts[0] if parts[1] == sender_uid else parts[1]
                if not cls._are_peers_allowed(sender_uid, receiver_uid):
                    raise Exception("Permission Denied: You can only message students in your connections or follower/following network.")

                room = {
                    "roomId": room_id,
                    "participants": [sender_uid, receiver_uid],
                    "createdAt": time.time(),
                    "updatedAt": time.time()
                }
                rooms_repo.set(room_id, room)
            else:
                raise Exception("Conversation room not found")

        msg_id = str(uuid.uuid4())
        msg_doc = {
            "messageId": msg_id,
            "roomId": room_id,
            "senderUID": sender_uid,
            "messageType": message_type,
            "message": message_text,
            "attachments": attachments or [],
            "createdAt": time.time()
        }
        messages_repo.set(msg_id, msg_doc)

        room["lastMessage"] = message_text
        room["lastMessageTime"] = time.time()
        rooms_repo.set(room_id, room)

        return msg_doc

    @classmethod
    def list_room_messages(cls, user_uid: str, room_id: str):
        room = rooms_repo.get(room_id)
        if not room:
            parts = room_id.split("_")
            if len(parts) == 2 and user_uid in parts:
                peer_uid = parts[0] if parts[1] == user_uid else parts[1]
                if cls._are_peers_allowed(user_uid, peer_uid):
                    room = {
                        "roomId": room_id,
                        "participants": [user_uid, peer_uid],
                        "createdAt": time.time(),
                        "updatedAt": time.time()
                    }
                    rooms_repo.set(room_id, room)
        if not room or user_uid not in room.get("participants", []):
            raise Exception("Room not found or unauthorized")

        msgs = messages_repo.query(filters=[("roomId", "==", room_id)], limit=100)
        msgs.sort(key=lambda x: x.get("createdAt", 0))
        return msgs

    @staticmethod
    def list_user_rooms(user_uid: str):
        all_profiles = profiles_repo.query(limit=300)
        prof_map = {}
        for p in all_profiles:
            p_uid = p.get("studentUID") or p.get("profileId") or p.get("id")
            if p_uid:
                prof_map[p_uid] = p

        all_rooms = rooms_repo.query(limit=100)
        rooms_by_id = {}
        for r in all_rooms:
            participants = r.get("participants", [])
            if user_uid in participants:
                peer_uid = next((p for p in participants if p != user_uid), "")
                peer_prof = prof_map.get(peer_uid) or (profiles_repo.get(peer_uid) if peer_uid else {}) or {}
                rooms_by_id[r.get("roomId")] = {
                    **r,
                    "peerUID": peer_uid,
                    "peerName": peer_prof.get("fullName", "Student Peer"),
                    "peerSpn": peer_prof.get("spn", ""),
                    "relationType": "Conversation"
                }

        # Include all active connections, followers, and following so they are immediately messageable
        raw_conns = connections_repo.query(filters=[("studentA", "==", user_uid)]) + connections_repo.query(filters=[("studentB", "==", user_uid)])
        followers = followers_repo.query(filters=[("followingUID", "==", user_uid)])
        following = followers_repo.query(filters=[("followerUID", "==", user_uid)])

        peer_entries = []
        for c in raw_conns:
            p_uid = c.get("studentB") if c.get("studentA") == user_uid else c.get("studentA")
            if p_uid and p_uid != user_uid:
                peer_entries.append((p_uid, "Connected"))
        for f in followers:
            p_uid = f.get("followerUID")
            if p_uid and p_uid != user_uid:
                peer_entries.append((p_uid, "Follower"))
        for f in following:
            p_uid = f.get("followingUID")
            if p_uid and p_uid != user_uid:
                peer_entries.append((p_uid, "Following"))

        for peer_uid, rel in peer_entries:
            room_id = f"{min(user_uid, peer_uid)}_{max(user_uid, peer_uid)}"
            if room_id not in rooms_by_id:
                peer_prof = prof_map.get(peer_uid) or profiles_repo.get(peer_uid) or {}
                rooms_by_id[room_id] = {
                    "roomId": room_id,
                    "participants": [user_uid, peer_uid],
                    "peerUID": peer_uid,
                    "peerName": peer_prof.get("fullName", "Student Peer"),
                    "peerSpn": peer_prof.get("spn", ""),
                    "relationType": rel,
                    "lastMessage": f"{rel} • Click to start messaging",
                    "lastMessageTime": 0
                }

        user_rooms = list(rooms_by_id.values())
        user_rooms.sort(key=lambda x: x.get("lastMessageTime", 0), reverse=True)
        return user_rooms
