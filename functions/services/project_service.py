import time
import uuid
import secrets
import httpx
from bs4 import BeautifulSoup
from api.providers.firebase import FirestoreRepository
from api.router import AIRouter
from models.schemas import ProjectCreateSchema

projects_repo = FirestoreRepository("projects")
metadata_repo = FirestoreRepository("projectMetadata")
verifications_repo = FirestoreRepository("projectVerification")

class ProjectService:

    @classmethod
    def create_project(cls, owner_uid: str, schema: ProjectCreateSchema):
        # 1. Duplicate Project Check & Graceful Upsert
        existing_user_projects = cls.list_user_projects(owner_uid)
        for ep in existing_user_projects:
            is_same_repo = schema.repositoryURL and ep.get("repositoryURL", "").strip().lower() == schema.repositoryURL.strip().lower()
            is_same_live = schema.liveURL and ep.get("liveURL", "").strip().lower() == schema.liveURL.strip().lower()
            is_same_title = ep.get("title", "").strip().lower() == schema.title.strip().lower()
            if is_same_repo or is_same_live or is_same_title:
                # Gracefully update existing project rather than erroring out
                project_id = ep["projectId"]
                update_fields = {
                    "title": schema.title,
                    "description": schema.description,
                    "repositoryURL": schema.repositoryURL,
                    "liveURL": schema.liveURL or ep.get("liveURL", ""),
                    "visibility": schema.visibility or ep.get("visibility", "public"),
                    "technologyStack": schema.technologyStack or ep.get("technologyStack", []),
                    "license": schema.license or ep.get("license", "MIT"),
                    "updatedAt": time.time()
                }
                cls.update_project(owner_uid, project_id, update_fields)
                existing_verif = verifications_repo.get(project_id) or {}
                verif_token = existing_verif.get("verificationToken", secrets.token_urlsafe(16))
                if not existing_verif:
                    verifications_repo.set(project_id, {
                        "projectId": project_id,
                        "verificationToken": verif_token,
                        "verificationMethod": "meta_tag",
                        "verificationStatus": "pending",
                        "metaTag": f'<meta name="digiindia-student-innovation-platform" content="{verif_token}">',
                        "attemptCount": 0,
                        "createdAt": time.time()
                    })
                return {
                    "project": {**ep, **update_fields},
                    "verification": {
                        "verificationToken": verif_token,
                        "metaTagHtml": f'<meta name="digiindia-student-innovation-platform" content="{verif_token}">'
                    },
                    "updated": True
                }

        project_id = str(uuid.uuid4())
        verification_token = secrets.token_urlsafe(16)

        # Basic HTTP metadata extraction
        extracted_meta = cls._extract_metadata(schema.liveURL or schema.repositoryURL)

        # AI Repository Analysis via AIRouter (Gemini/Grok/OpenAI)
        ai_analysis = AIRouter.analyze_repository(schema.repositoryURL, extracted_meta.get("description", ""))


        project_doc = {
            "projectId": project_id,
            "ownerUID": owner_uid,
            "title": schema.title,
            "description": schema.description,
            "repositoryURL": schema.repositoryURL,
            "liveURL": schema.liveURL or "",
            "visibility": schema.visibility or "public",
            "technologyStack": schema.technologyStack or [],
            "category": schema.category or "Software",
            "license": schema.license or "MIT",
            "tags": schema.tags or [],
            "verificationStatus": "pending",
            "status": "active",
            "trustScore": 40 + ai_analysis.get("trustScoreBonus", 10),
            "createdAt": time.time(),
            "updatedAt": time.time(),
            "lastScan": time.time()
        }
        projects_repo.set(project_id, project_doc)

        metadata_repo.set(project_id, {
            "projectId": project_id,
            "canonical": extracted_meta.get("canonical", schema.liveURL),
            "openGraph": extracted_meta.get("openGraph", {}),
            "aiSummary": ai_analysis.get("summary", ""),
            "lastCrawled": time.time()
        })

        verifications_repo.set(project_id, {
            "projectId": project_id,
            "verificationToken": verification_token,
            "verificationMethod": "meta_tag",
            "verificationStatus": "pending",
            "metaTag": f'<meta name="digiindia-student-innovation-platform" content="{verification_token}">',
            "attemptCount": 0,
            "createdAt": time.time()
        })

        # Send automated project upload confirmation email via Brevo
        try:
            from api.providers.brevo import BrevoEmailProvider
            from api.providers.firebase import FirestoreRepository
            students_repo = FirestoreRepository("students")
            profiles_repo = FirestoreRepository("profiles")
            st = students_repo.get(owner_uid) or {}
            prof = profiles_repo.get(owner_uid) or {}
            if st.get("email"):
                BrevoEmailProvider.send_project_upload_email(
                    recipient_email=st.get("email"),
                    recipient_name=prof.get("fullName", "Student Developer"),
                    project_title=schema.title,
                    project_id=project_id,
                    verification_token=verification_token
                )
        except Exception:
            pass

        return {
            "project": project_doc,
            "verification": {
                "verificationToken": verification_token,
                "metaTagHtml": f'<meta name="digiindia-student-innovation-platform" content="{verification_token}">'
            }
        }


    @staticmethod
    def get_project(project_id: str):
        if not project_id:
            return None

        # 1. Primary lookup via FirestoreRepository (checks disk, Admin SDK, direct REST doc, and collection scan)
        proj = projects_repo.get(project_id)

        # 2. Secondary fallback across all loaded projects
        if not proj:
            try:
                all_projs = projects_repo.query(limit=500)
                for p in all_projs:
                    if p.get("projectId") == project_id or p.get("id") == project_id:
                        proj = p
                        break
            except Exception:
                pass

        # 3. Tertiary failover: Query Node.js Render Gateway
        if not proj:
            try:
                import httpx
                node_url = f"https://digiindia-student-innovation-platform-2.onrender.com/api/v1/projects/{project_id}"
                with httpx.Client(timeout=4.0) as client:
                    r = client.get(node_url)
                    if r.status_code == 200:
                        data = r.json()
                        peer_p = data.get("project") or data
                        if peer_p and isinstance(peer_p, dict) and (peer_p.get("projectId") or peer_p.get("title")):
                            proj = peer_p
                            # Synchronize to local disk and cloud Firestore for future zero-latency access
                            projects_repo.set(project_id, proj)
                            if data.get("metadata"):
                                metadata_repo.set(project_id, data.get("metadata"))
                            if data.get("verification"):
                                verifications_repo.set(project_id, data.get("verification"))
            except Exception:
                pass

        if not proj:
            return None

        # Normalize project object
        if not proj.get("projectId"):
            proj["projectId"] = project_id
        if not proj.get("verificationStatus"):
            proj["verificationStatus"] = "pending"

        meta = metadata_repo.get(project_id) or {}
        verif = verifications_repo.get(project_id) or {}

        # Auto-create verification record if missing so audit checks never fail
        if not verif or not verif.get("verificationToken"):
            import secrets
            token = (verif or {}).get("verificationToken") or proj.get("verificationToken") or secrets.token_hex(12)
            verif = {
                **(verif or {}),
                "projectId": project_id,
                "verificationStatus": proj.get("verificationStatus", "pending"),
                "verificationMethod": "meta_tag",
                "verificationToken": token,
                "metaTag": f'<meta name="digiindia-student-innovation-platform" content="{token}">',
                "metaTagHtml": f'<meta name="digiindia-student-innovation-platform" content="{token}">',
                "updatedAt": time.time()
            }
            verifications_repo.set(project_id, verif)
        elif not verif.get("metaTagHtml"):
            verif["metaTagHtml"] = f'<meta name="digiindia-student-innovation-platform" content="{verif["verificationToken"]}">'

        return {"project": proj, "metadata": meta, "verification": verif}

    @staticmethod
    def list_user_projects(owner_uid: str):
        projs = projects_repo.query(filters=[("ownerUID", "==", owner_uid)])
        verifs = {str(v.get("projectId") or v.get("id")): v for v in verifications_repo.query(limit=500)}
        enriched = []
        for p in projs:
            pid = str(p.get("projectId") or p.get("id") or "")
            v = verifs.get(pid) or {}
            token = v.get("verificationToken") or p.get("verificationToken") or ""
            p_copy = dict(p)
            p_copy["verificationToken"] = token
            p_copy["metaTagHtml"] = f'<meta name="digiindia-student-innovation-platform" content="{token}">' if token else ""
            enriched.append(p_copy)
        return enriched

    @staticmethod
    def list_public_projects(limit: int = 50):
        return projects_repo.query(filters=[("visibility", "==", "public")], limit=limit)

    @staticmethod
    def update_project(owner_uid: str, project_id: str, update_data: dict):
        proj = projects_repo.get(project_id)
        if not proj or proj.get("ownerUID") != owner_uid:
            raise Exception("Project not found or unauthorized")
        for key, val in update_data.items():
            if val is not None:
                proj[key] = val
        proj["updatedAt"] = time.time()
        projects_repo.set(project_id, proj)
        return proj

    @staticmethod
    def delete_project(owner_uid: str, project_id: str, role: str = "student"):
        proj = projects_repo.get(project_id)
        doc_id = project_id
        if not proj:
            matches = projects_repo.query(filters=[("projectId", "==", project_id)], limit=5)
            if matches:
                proj = matches[0]
                doc_id = proj.get("id") or proj.get("projectId") or project_id
            else:
                all_p = projects_repo.query(limit=500)
                for p in all_p:
                    if p.get("projectId") == project_id or p.get("id") == project_id:
                        proj = p
                        doc_id = p.get("id") or project_id
                        break

        if proj:
            if proj.get("ownerUID") != owner_uid and role != "admin":
                raise Exception("Unauthorized to delete this project")
            for target_id in {project_id, doc_id, proj.get("projectId"), proj.get("id")}:
                if target_id:
                    projects_repo.delete(target_id)
                    metadata_repo.delete(target_id)
                    verifications_repo.delete(target_id)
        else:
            # Clean up Firestore REST / local cache idempotently even if only present on one store
            projects_repo.delete(project_id)
            metadata_repo.delete(project_id)
            verifications_repo.delete(project_id)
        return {"message": "Project deleted successfully", "projectId": project_id}

    @staticmethod
    def list_all_project_urls():
        projects = projects_repo.query(limit=500)
        urls = []
        for p in projects:
            if p.get("liveURL"):
                urls.append({"projectId": p.get("projectId"), "title": p.get("title"), "url": p.get("liveURL"), "type": "live"})
            if p.get("repositoryURL"):
                urls.append({"projectId": p.get("projectId"), "title": p.get("title"), "url": p.get("repositoryURL"), "type": "repository"})
        return urls

    @staticmethod
    def _extract_metadata(url: str) -> dict:
        if not url or not url.startswith("http"):
            return {}
        try:
            with httpx.Client(timeout=10.0, follow_redirects=True) as client:
                res = client.get(url)
                if res.status_code == 200:
                    soup = BeautifulSoup(res.text, "html.parser")
                    title = soup.title.string if soup.title else ""
                    desc = ""
                    meta_desc = soup.find("meta", attrs={"name": "description"})
                    if meta_desc:
                        desc = meta_desc.get("content", "")
                    return {"title": title, "description": desc, "canonical": url}
        except Exception:
            pass
        return {"title": "", "description": "", "canonical": url}

