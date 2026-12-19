import datetime
import time
from api.providers.firebase import FirestoreRepository

students_repo = FirestoreRepository("students")
profiles_repo = FirestoreRepository("profiles")
links_repo = FirestoreRepository("linked_ecosystems")
quotas_repo = FirestoreRepository("search_quotas")


def _norm(val) -> str:
    return " ".join(str(val or "").strip().lower().split())


def _ist_today_str() -> str:
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    return datetime.datetime.now(ist).strftime("%Y-%m-%d")


class EcosystemService:
    @staticmethod
    def get_links(uid: str) -> dict:
        doc = links_repo.get(uid) or {}
        if not doc:
            student = students_repo.get(uid) or {}
            doc = student.get("linkedAccounts") or {}
        return {
            "uid": uid,
            "dpgnotes": doc.get("dpgnotes") or {"linked": False},
            "anh": doc.get("anh") or {"linked": False},
            "cookie2faEnabled": bool(doc.get("cookie2faEnabled", True)),
        }

    @staticmethod
    def _save_links(uid: str, links_doc: dict):
        links_doc["uid"] = uid
        links_doc["updatedAt"] = time.time()
        links_repo.set(uid, links_doc)
        student = students_repo.get(uid) or {}
        if student:
            student["linkedAccounts"] = {
                "dpgnotes": links_doc.get("dpgnotes") or {"linked": False},
                "anh": links_doc.get("anh") or {"linked": False},
                "cookie2faEnabled": bool(links_doc.get("cookie2faEnabled", True)),
            }
            student["updatedAt"] = time.time()
            students_repo.set(uid, student)

    @classmethod
    def link_dpgnotes(cls, uid: str, payload: dict) -> dict:
        student = students_repo.get(uid)
        if not student:
            raise ValueError("DigiIndia student account not found.")
        if _norm(student.get("verificationStatus")) != "verified":
            raise ValueError("Only verified DigiIndia Student accounts can link with DPGNotes.")
        if _norm(student.get("role", "student")) not in ("student", ""):
            raise ValueError("Only DigiIndia Student accounts can link with DPGNotes.")

        dpg_uid = str(payload.get("dpgUid") or payload.get("uid") or "").strip()
        dpg_email = _norm(payload.get("email"))
        dpg_role = _norm(payload.get("userType") or payload.get("role") or "student")
        dpg_status = _norm(payload.get("status") or "active")
        is_verified = bool(
            payload.get("isVerified")
            or payload.get("emailVerified")
            or payload.get("isContributor")
            or dpg_status == "active"
        )

        if not dpg_uid:
            raise ValueError("Missing DPGNotes User ID.")
        if dpg_role in ("faculty", "teacher", "staff", "professor") or (dpg_role and dpg_role != "student"):
            raise ValueError("Faculty/Teacher DPGNotes accounts cannot be linked. Only Student DPGNotes accounts are allowed.")
        if dpg_status in ("suspended", "blocked", "disabled") or not is_verified:
            raise ValueError("DPGNotes account is not active/verified.")
        if not dpg_email or dpg_email != _norm(student.get("email")):
            raise ValueError("DPGNotes email must match your verified DigiIndia Student email.")

        # 1-to-1 exclusivity check
        current_links = cls.get_links(uid)
        existing_dpg = current_links.get("dpgnotes") or {}
        if existing_dpg.get("linked") and existing_dpg.get("dpgUid") and existing_dpg.get("dpgUid") != dpg_uid:
            raise ValueError("This DigiIndia account is already linked to another DPGNotes account.")

        all_links = links_repo.query(limit=500)
        for row in all_links:
            row_uid = row.get("uid")
            row_dpg = (row.get("dpgnotes") or {})
            if row_uid and row_uid != uid and row_dpg.get("linked") and row_dpg.get("dpgUid") == dpg_uid:
                raise ValueError("This DPGNotes account is already linked to another DigiIndia account.")

        # Name match (required); College / Course / Graduation Year matched only when both sides have values
        profile = profiles_repo.get(uid) or {}
        digi_name = _norm(profile.get("fullName"))
        digi_college = _norm(profile.get("college"))
        digi_course = _norm(profile.get("course"))
        digi_grad = _norm(profile.get("graduationYear"))

        dpg_name = _norm(payload.get("name") or payload.get("fullName"))
        dpg_college = _norm(payload.get("collegeName") or payload.get("universityName") or payload.get("college"))
        dpg_course = _norm(payload.get("course"))
        dpg_grad = _norm(payload.get("graduationYear"))

        if digi_name and dpg_name and digi_name != dpg_name:
            raise ValueError(
                f"Full Name mismatch: DigiIndia ('{profile.get('fullName', '')}') must match DPGNotes ('{payload.get('name', '')}')."
            )
        if digi_college and dpg_college and digi_college != dpg_college:
            raise ValueError(
                f"College/University mismatch: DigiIndia ('{profile.get('college', '')}') must match DPGNotes ('{payload.get('collegeName') or payload.get('universityName') or ''}')."
            )
        if digi_course and dpg_course and digi_course != dpg_course:
            raise ValueError(
                f"Course mismatch: DigiIndia ('{profile.get('course', '')}') must match DPGNotes ('{payload.get('course', '')}')."
            )
        if digi_grad and dpg_grad and digi_grad != dpg_grad:
            raise ValueError(
                f"Graduation Year mismatch: DigiIndia ('{profile.get('graduationYear', '')}') must match DPGNotes ('{payload.get('graduationYear', '')}')."
            )

        dpg_link_data = {
            "linked": True,
            "dpgUid": dpg_uid,
            "email": payload.get("email", student.get("email")),
            "name": payload.get("name") or profile.get("fullName"),
            "userType": "Student",
            "collegeName": payload.get("collegeName") or payload.get("universityName") or profile.get("college"),
            "course": payload.get("course") or profile.get("course"),
            "studentId": payload.get("studentId") or "",
            "profilePic": payload.get("profilePic") or "",
            "dpgCoins": int(payload.get("dpgCoins") or 0),
            "linkedAt": time.time(),
            "lastSyncedAt": time.time(),
        }

        updated = {
            "dpgnotes": dpg_link_data,
            "anh": current_links.get("anh") or {"linked": False},
            "cookie2faEnabled": current_links.get("cookie2faEnabled", True),
        }
        cls._save_links(uid, updated)
        return cls.get_links(uid)

    @classmethod
    def unlink_dpgnotes(cls, uid: str) -> dict:
        current_links = cls.get_links(uid)
        updated = {
            "dpgnotes": {"linked": False},
            "anh": current_links.get("anh") or {"linked": False},
            "cookie2faEnabled": current_links.get("cookie2faEnabled", True),
        }
        cls._save_links(uid, updated)
        return cls.get_links(uid)

    @classmethod
    def link_anh(cls, uid: str, payload: dict) -> dict:
        student = students_repo.get(uid)
        if not student:
            raise ValueError("DigiIndia student account not found.")
        if _norm(student.get("verificationStatus")) != "verified":
            raise ValueError("Only verified DigiIndia Student accounts can link with ANH Dashboard.")

        anh_uid = str(payload.get("anhUid") or payload.get("uid") or "").strip()
        anh_email = _norm(payload.get("email"))
        if not anh_uid:
            raise ValueError("Missing ANH Dashboard User ID.")
        if not anh_email or anh_email != _norm(student.get("email")):
            raise ValueError("ANH Dashboard email must match your verified DigiIndia Student email.")

        current_links = cls.get_links(uid)
        existing_anh = current_links.get("anh") or {}
        if existing_anh.get("linked") and existing_anh.get("anhUid") and existing_anh.get("anhUid") != anh_uid:
            raise ValueError("This DigiIndia account is already linked to another ANH Dashboard account.")

        all_links = links_repo.query(limit=500)
        for row in all_links:
            row_uid = row.get("uid")
            row_anh = (row.get("anh") or {})
            if row_uid and row_uid != uid and row_anh.get("linked") and row_anh.get("anhUid") == anh_uid:
                raise ValueError("This ANH Dashboard account is already linked to another DigiIndia account.")

        anh_link_data = {
            "linked": True,
            "anhUid": anh_uid,
            "anhUserId": payload.get("user_id") or payload.get("anhUserId") or "",
            "email": payload.get("email", student.get("email")),
            "fullName": payload.get("full_name") or payload.get("fullName") or "",
            "linkedAt": time.time(),
            "lastSyncedAt": time.time(),
        }

        updated = {
            "dpgnotes": current_links.get("dpgnotes") or {"linked": False},
            "anh": anh_link_data,
            "cookie2faEnabled": current_links.get("cookie2faEnabled", True),
        }
        cls._save_links(uid, updated)

        # Auto-connect DPGNotes if ANH Dashboard is linked with DPGNotes
        dpg_auto_result = {"attempted": False, "linked": False, "reason": ""}
        dpg_payload = payload.get("dpgPayload")
        if isinstance(dpg_payload, dict) and (dpg_payload.get("dpgUid") or dpg_payload.get("uid")):
            dpg_auto_result["attempted"] = True
            try:
                cls.link_dpgnotes(uid, dpg_payload)
                dpg_auto_result["linked"] = True
            except Exception as exc:
                dpg_auto_result["linked"] = False
                dpg_auto_result["reason"] = str(exc)

        res = cls.get_links(uid)
        res["dpgAutoLink"] = dpg_auto_result
        return res

    @classmethod
    def unlink_anh(cls, uid: str) -> dict:
        current_links = cls.get_links(uid)
        updated = {
            "dpgnotes": current_links.get("dpgnotes") or {"linked": False},
            "anh": {"linked": False},
            "cookie2faEnabled": current_links.get("cookie2faEnabled", True),
        }
        cls._save_links(uid, updated)
        return cls.get_links(uid)

    @classmethod
    def check_2fa_eligibility(cls, identifier: str) -> dict:
        ident = _norm(identifier)
        if not ident:
            return {"eligible": False, "dpgLinked": False, "anhLinked": False}
        all_students = students_repo.query(limit=500)
        target_student = None
        for s in all_students:
            if ident in (
                _norm(s.get("spn")),
                _norm(s.get("email")),
                _norm(s.get("securityEmail")),
                _norm(s.get("phone")),
                _norm(s.get("uid")),
            ):
                target_student = s
                break
        if not target_student:
            return {"eligible": False, "dpgLinked": False, "anhLinked": False}

        uid = target_student["uid"]
        links = cls.get_links(uid)
        dpg = links.get("dpgnotes") or {}
        anh = links.get("anh") or {}
        return {
            "eligible": bool(dpg.get("linked") or anh.get("linked")),
            "uid": uid,
            "email": target_student.get("email", ""),
            "dpgLinked": bool(dpg.get("linked")),
            "dpgUid": dpg.get("dpgUid", ""),
            "anhLinked": bool(anh.get("linked")),
            "anhUid": anh.get("anhUid", ""),
            "cookie2faEnabled": bool(links.get("cookie2faEnabled", True)),
        }

    @classmethod
    def get_search_quota(cls, uid: str = "", guest_id: str = "", feature: str = "search") -> dict:
        today = _ist_today_str()
        feat = "ai_overview" if feature == "ai_overview" else "search"
        prefix = "ai_" if feat == "ai_overview" else ""
        coin_cost = 1200 if feat == "ai_overview" else 800
        is_verified_student = False
        dpg_linked = False
        if uid:
            student = students_repo.get(uid) or {}
            is_verified_student = _norm(student.get("verificationStatus")) == "verified"
            links = cls.get_links(uid)
            dpg_linked = bool((links.get("dpgnotes") or {}).get("linked"))
            key = f"{prefix}user_{uid}_{today}"
            limit = 5 if is_verified_student else 3
        else:
            safe_guest = "".join(c for c in str(guest_id or "anon") if c.isalnum() or c in ("-", "_"))[:64] or "anon"
            key = f"{prefix}guest_{safe_guest}_{today}"
            limit = 3

        doc = quotas_repo.get(key) or {"key": key, "feature": feat, "dateIst": today, "used": 0, "coinQueries": 0}
        used = int(doc.get("used", 0))
        remaining = max(0, limit - used)
        return {
            "key": key,
            "feature": feat,
            "dateIst": today,
            "isAuthenticated": bool(uid),
            "isVerifiedStudent": is_verified_student,
            "dpgLinked": dpg_linked,
            "limit": limit,
            "used": used,
            "remaining": remaining,
            "quotaExceeded": used >= limit,
            "coinCostPerQuery": coin_cost,
            "resetAt": "00:00:00 IST",
        }

    @classmethod
    def consume_search_quota(cls, uid: str = "", guest_id: str = "", paid_with_dpg_coins: bool = False, feature: str = "search") -> dict:
        status = cls.get_search_quota(uid=uid, guest_id=guest_id, feature=feature)
        key = status["key"]
        doc = quotas_repo.get(key) or {
            "key": key,
            "feature": status["feature"],
            "dateIst": status["dateIst"],
            "used": 0,
            "coinQueries": 0,
        }
        if status["used"] < status["limit"]:
            doc["used"] = int(doc.get("used", 0)) + 1
            doc["updatedAt"] = time.time()
            quotas_repo.set(key, doc)
        elif paid_with_dpg_coins and status["dpgLinked"]:
            doc["coinQueries"] = int(doc.get("coinQueries", 0)) + 1
            doc["updatedAt"] = time.time()
            quotas_repo.set(key, doc)
        else:
            return {**status, "allowed": False}

        updated = cls.get_search_quota(uid=uid, guest_id=guest_id, feature=feature)
        updated["allowed"] = True
        return updated
