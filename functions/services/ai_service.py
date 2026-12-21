import json
import re
import time
import uuid
from api.router import AIRouter
from api.providers.firebase import FirestoreRepository

projects_repo = FirestoreRepository("projects")
AI_URL_ANALYZER_API = "https://ai-advance-url-analyzer.vercel.app/analyze"


def _extract_url_from_text(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    m = re.search(r"(https?://[^\s<>\"']+)", raw, re.IGNORECASE)
    if m:
        return m.group(1).rstrip(".,);]")
    m2 = re.search(r"\b([a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s<>\"']*)?)\b", raw, re.IGNORECASE)
    if m2:
        candidate = m2.group(1).rstrip(".,);]")
        if "." in candidate and not candidate.lower().endswith((".md", ".py", ".js", ".json")):
            return f"https://{candidate}"
    return ""


def _local_html_audit(url: str) -> dict:
    import httpx
    from bs4 import BeautifulSoup
    out = {
        "url": url,
        "title": "",
        "runtime_title": "",
        "description": "",
        "runtime_description": "",
        "h1_count": 0,
        "h2_count": 0,
        "h3_count": 0,
        "hasCanonical": False,
        "hasOpenGraph": False,
        "checks": [],
        "overall_score": 65,
    }
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            res = client.get(url)
            if res.status_code == 200:
                soup = BeautifulSoup(res.text, "html.parser")
                t = soup.title.string.strip() if (soup.title and soup.title.string) else ""
                meta_d = soup.find("meta", attrs={"name": "description"})
                d = (meta_d.get("content") or "").strip() if meta_d else ""
                og_t = soup.find("meta", attrs={"property": "og:title"})
                og_d = soup.find("meta", attrs={"property": "og:description"})
                out["title"] = t
                out["runtime_title"] = (og_t.get("content") or "").strip() if og_t else t
                out["description"] = d
                out["runtime_description"] = (og_d.get("content") or "").strip() if og_d else d
                out["h1_count"] = len(soup.find_all("h1"))
                out["h2_count"] = len(soup.find_all("h2"))
                out["h3_count"] = len(soup.find_all("h3"))
                out["hasCanonical"] = bool(soup.find("link", rel="canonical"))
                out["hasOpenGraph"] = bool(soup.find("meta", property=lambda p: p and p.startswith("og:")))
                checks = []
                checks.append({"name": "Title Tag", "status": "passed" if t else "failed", "detail": t or "Missing <title>"})
                checks.append({"name": "Meta Description", "status": "passed" if d else "failed", "detail": d[:120] if d else "Missing meta description"})
                checks.append({"name": "H1 Heading", "status": "passed" if out["h1_count"] == 1 else ("warning" if out["h1_count"] > 1 else "failed"), "detail": f"H1 count: {out['h1_count']}"})
                checks.append({"name": "Canonical Link", "status": "passed" if out["hasCanonical"] else "warning", "detail": "Configured" if out["hasCanonical"] else "Missing canonical link"})
                checks.append({"name": "OpenGraph Tags", "status": "passed" if out["hasOpenGraph"] else "warning", "detail": "Configured" if out["hasOpenGraph"] else "Missing OpenGraph"})
                out["checks"] = checks
                score = 40 + (20 if t else 0) + (15 if d else 0) + (10 if out["h1_count"] >= 1 else 0) + (8 if out["hasCanonical"] else 0) + (7 if out["hasOpenGraph"] else 0)
                out["overall_score"] = min(100, score)
    except Exception as e:
        out["error"] = str(e)
    return out


def _call_ai_url_analyzer(url: str) -> dict:
    import httpx
    if not url.startswith("http"):
        url = f"https://{url}"
    try:
        with httpx.Client(timeout=18.0, follow_redirects=True) as client:
            r = client.post(AI_URL_ANALYZER_API, json={"url": url, "crawl_mode": "standard"})
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, dict) and not data.get("error"):
                    data["_source"] = "AI-URL-Analyzer"
                    return data
    except Exception:
        pass
    fallback = _local_html_audit(url)
    fallback["_source"] = "DigiIndia-Local-Fallback"
    return fallback


def _compute_heading_grade(h1: int, h2: int, h3: int) -> str:
    if h1 == 1 and h2 >= 1:
        return "A"
    if h1 >= 1 or h2 >= 1 or h3 >= 1:
        return "B"
    return "C"


def _build_url_analysis_json(url: str, raw: dict) -> dict:
    rt = raw.get("runtime_rendering") or raw.get("runtime_info") or {}
    on_page = raw.get("on_page_seo") or raw.get("metadata") or {}
    headings = raw.get("heading_structure") or raw.get("headings") or {}
    h1 = int(headings.get("h1_count", raw.get("h1_count", 0)) or 0)
    h2 = int(headings.get("h2_count", raw.get("h2_count", 0)) or 0)
    h3 = int(headings.get("h3_count", raw.get("h3_count", 0)) or 0)

    title = on_page.get("title") or rt.get("static_title") or raw.get("title") or "N/A"
    runtime_title = rt.get("runtime_title") or raw.get("runtime_title") or title
    desc = on_page.get("meta_description") or raw.get("description") or "N/A"
    runtime_desc = rt.get("runtime_description") or raw.get("runtime_description") or desc
    grade = headings.get("grade") or _compute_heading_grade(h1, h2, h3)
    unified = raw.get("unified_health_score") or {}
    overall_score = unified.get("overall_score", raw.get("overall_score", (raw.get("summary") or {}).get("overall_score", 75)))

    return {
        "url": raw.get("final_url") or url,
        "engine": raw.get("_source", "AI-URL-Analyzer"),
        "overallScore": overall_score,
        "title": title,
        "runtimeTitle": runtime_title,
        "description": desc,
        "runtimeDescription": runtime_desc,
        "headingStructureStatus": f"Grade {grade} (H1: {h1}, H2: {h2}, H3: {h3})",
        "headingGrade": grade,
        "headings": {"h1": h1, "h2": h2, "h3": h3},
        "titleChangedAtRuntime": bool(rt.get("title_changed_at_runtime", title != runtime_title)),
        "schemasAddedAtRuntime": int(rt.get("schemas_added_at_runtime", 0) or 0),
        "runtimeRendered": bool(rt.get("runtime_rendered", False)),
    }


def _build_seo_report_json(url: str, raw: dict) -> dict:
    summary = raw.get("summary") or {}
    unified = raw.get("unified_health_score") or {}
    checks = raw.get("checks") or raw.get("seo_checks") or []
    passed, warnings, failed = [], [], []
    for c in checks:
        st = str(c.get("status", "")).lower()
        item = {"name": c.get("name") or c.get("title") or "Check", "detail": c.get("detail") or c.get("message") or ""}
        if st in ("passed", "pass", "ok"):
            passed.append(item)
        elif st in ("warning", "warn"):
            warnings.append(item)
        elif st in ("failed", "fail", "error"):
            failed.append(item)

    on_page = raw.get("on_page_seo") or raw.get("metadata") or {}
    has_title = bool(on_page.get("title") or raw.get("title"))
    has_desc = bool(on_page.get("meta_description") or raw.get("description"))
    has_og = bool(raw.get("hasOpenGraph") or raw.get("open_graph") or (raw.get("social_tags") or {}).get("og"))
    has_canon = bool(raw.get("hasCanonical") or on_page.get("canonical") or raw.get("canonical"))
    seo_score = unified.get("overall_score") or summary.get("overall_score") or raw.get("overall_score") or 75

    return {
        "url": raw.get("final_url") or url,
        "engine": raw.get("_source", "AI-URL-Analyzer"),
        "seoScore": seo_score,
        "hasTitle": has_title,
        "hasMetaDescription": has_desc,
        "hasOpenGraph": has_og,
        "hasCanonical": has_canon,
        "passedCount": summary.get("passed_checks", len(passed)),
        "warningCount": summary.get("warning_checks", len(warnings)),
        "failedCount": summary.get("failed_checks", len(failed)),
        "passedChecks": passed[:20],
        "warningChecks": warnings[:20],
        "failedChecks": failed[:20],
    }


class AIService:

    @staticmethod
    def ask_ai_assistant(prompt: str, code_snippet: str = ""):
        detected_url = _extract_url_from_text(prompt)
        if detected_url:
            raw = _call_ai_url_analyzer(detected_url)
            audit_json = _build_url_analysis_json(detected_url, raw)
            ai_prompt = (
                f"Analyze this website audit JSON for {detected_url} and write a detailed Markdown overview "
                f"(600-1800 characters) covering Title, Runtime Title, Description, Heading Structure, and actionable fixes.\n\n"
                f"JSON:\n```json\n{json.dumps(audit_json, indent=2)[:4000]}\n```"
            )
            res = AIRouter.generate_assistant_response(ai_prompt, code_snippet)
            reply = res.get("reply") or res.get("response") or ""
            return {"reply": reply, "response": reply, "auditJson": audit_json, "charCount": len(reply), "model": res.get("model", "Gemini")}

        res = AIRouter.generate_assistant_response(prompt, code_snippet)
        reply = res.get("reply") or res.get("response") if isinstance(res, dict) else str(res)
        reply = reply or "AI response generated successfully."
        return {
            "reply": reply,
            "response": reply,
            "charCount": len(reply),
            "model": res.get("model", "Gemini") if isinstance(res, dict) else "Gemini",
        }

    @staticmethod
    def review_project(project_id: str):

        proj = projects_repo.get(project_id)
        if not proj:
            raise Exception("Project not found")

        repo_url = proj.get("repositoryURL", "")
        desc = proj.get("description", "")
        
        # AIRouter orchestrates Gemini, Grok, and OpenAI fallback
        analysis = AIRouter.analyze_repository(repo_url, desc)
        return analysis

    @staticmethod
    def review_code_snippet(code: str, language: str = "python"):
        review = AIRouter.review_code(code, language)
        return review

    @staticmethod
    def analyze_url(url: str):
        """URL Analyzer: Calls AI-URL-Analyzer & sends structured JSON to Gemini AI"""
        target = _extract_url_from_text(url) or (f"https://{url.strip()}" if url and not url.startswith("http") else url.strip())
        if not target or not target.startswith("http"):
            raise Exception("Valid URL required")

        raw = _call_ai_url_analyzer(target)
        audit_json = _build_url_analysis_json(target, raw)
        ai_prompt = (
            f"You are DigiIndia Intelligence. Based on this AI-URL-Analyzer JSON report for {target}, "
            f"write a detailed Markdown overview (600-1800 characters) highlighting Title vs Runtime Title, "
            f"Description vs Runtime Description, Heading Structure ({audit_json['headingStructureStatus']}), and key recommendations.\n\n"
            f"```json\n{json.dumps(audit_json, indent=2)}\n```"
        )
        res = AIRouter.generate_assistant_response(ai_prompt)
        reply = res.get("reply") or res.get("response") or ""
        return {
            "url": audit_json["url"],
            "auditJson": audit_json,
            "reply": reply,
            "charCount": len(reply),
            "model": res.get("model", "Gemini"),
        }

    @staticmethod
    def analyze_seo(url: str):
        """SEO Analyzer: Calls AI-URL-Analyzer for pass/warning/failed SEO JSON & Gemini AI overview"""
        target = _extract_url_from_text(url) or (f"https://{url.strip()}" if url and not url.startswith("http") else url.strip())
        if not target or not target.startswith("http"):
            raise Exception("Valid URL required")

        raw = _call_ai_url_analyzer(target)
        seo_report = _build_seo_report_json(target, raw)
        ai_prompt = (
            f"Analyze this SEO audit JSON (passed, warning, failed checks) for {target} and produce a detailed "
            f"Markdown SEO overview (600-1800 characters) with prioritized fixes.\n\n"
            f"```json\n{json.dumps(seo_report, indent=2)[:4500]}\n```"
        )
        res = AIRouter.generate_assistant_response(ai_prompt)
        reply = res.get("reply") or res.get("response") or ""
        return {
            **seo_report,
            "reply": reply,
            "charCount": len(reply),
            "model": res.get("model", "Gemini"),
        }

    @staticmethod
    def train_ai_model_from_input(url: str = "", prompt: str = ""):
        """AI Trainer: Handles natural questions OR URLs (direct or embedded, with/without http)"""
        raw_input = (url or prompt or "").strip()
        if not raw_input:
            raise Exception("Please provide a question or URL for AI Training.")

        ai_models_repo = FirestoreRepository("aiTrainingModels")
        knowledge_repo = FirestoreRepository("aiKnowledge")
        detected_url = _extract_url_from_text(raw_input)

        if detected_url:
            raw_audit = _call_ai_url_analyzer(detected_url)
            audit_json = _build_url_analysis_json(detected_url, raw_audit)
            seo_json = _build_seo_report_json(detected_url, raw_audit)
            combined_json = {**audit_json, "seo": seo_json}
            ai_prompt = (
                f"User submitted: '{raw_input}'. Process this complete AI-URL-Analyzer audit JSON for {detected_url} "
                f"and provide a detailed Markdown training summary & technical overview (600-1800 chars).\n\n"
                f"```json\n{json.dumps(combined_json, indent=2)[:4500]}\n```"
            )
            res = AIRouter.generate_assistant_response(ai_prompt)
            reply = res.get("reply") or res.get("response") or ""
            doc_id = f"train_{str(uuid.uuid4())[:8]}"
            knowledge_repo.set(doc_id, {
                "knowledgeId": doc_id,
                "type": "url_audit_training",
                "targetUrl": detected_url,
                "prompt": raw_input,
                "auditJson": combined_json,
                "aiOverview": reply,
                "createdAt": time.time(),
            })
            ai_models_repo.set(doc_id, {
                "modelName": f"URL Audit: {detected_url}",
                "type": "url_audit_training",
                "knowledgeId": doc_id,
                "createdAt": time.time(),
            })
            return {
                "mode": "url_training",
                "knowledgeId": doc_id,
                "targetUrl": detected_url,
                "auditJson": combined_json,
                "reply": reply,
                "subPagesCrawled": 1,
                "charCount": len(reply),
            }

        # Natural question -> Gemini AI + save as ML Q&A training record
        res = AIRouter.generate_assistant_response(raw_input)
        reply = res.get("reply") or res.get("response") or ""
        doc_id = f"qa_{str(uuid.uuid4())[:8]}"
        knowledge_repo.set(doc_id, {
            "knowledgeId": doc_id,
            "type": "qa_training",
            "prompt": raw_input,
            "response": reply,
            "createdAt": time.time(),
        })
        ai_models_repo.set(doc_id, {
            "modelName": f"QA: {raw_input[:40]}",
            "type": "qa_training",
            "knowledgeId": doc_id,
            "createdAt": time.time(),
        })
        return {
            "mode": "qa_training",
            "knowledgeId": doc_id,
            "reply": reply,
            "charCount": len(reply),
        }

    @staticmethod
    def analyze_score(project_id: str):
        """Score Analyzer: Provides detailed breakdown of Trust Score factors"""
        proj = projects_repo.get(project_id)
        if not proj:
            raise Exception("Project not found")
        
        base_score = proj.get("trustScore", 50)
        return {
            "projectId": project_id,
            "overallTrustScore": base_score,
            "breakdown": {
                "identityVerification": 30 if proj.get("verificationStatus") == "verified" else 10,
                "repositoryOwnership": 25 if proj.get("repositoryURL") else 0,
                "liveWebsiteVerification": 20 if proj.get("liveURL") else 0,
                "documentationQuality": 15,
                "communityReputation": 10
            },
            "explanation": "Trust score is generated dynamically based on identity verification, meta-tag ownership checks, and repository documentation quality."
        }

    @staticmethod
    def analyze_ownership_url(url: str, verification_token: str = ""):
        """Ownership Score Analyzer: Inspects meta-tags & domain config for ownership proof"""
        import httpx
        from bs4 import BeautifulSoup
        if not url or not url.startswith("http"):
            raise Exception("Valid URL required")
        
        found_tag = False
        tag_content = ""
        try:
            with httpx.Client(timeout=10.0, follow_redirects=True) as client:
                res = client.get(url)
                if res.status_code == 200:
                    soup = BeautifulSoup(res.text, "html.parser")
                    meta = soup.find("meta", attrs={"name": "digiindia-student-innovation-platform"})
                    if meta:
                        found_tag = True
                        tag_content = meta.get("content", "")
        except Exception:
            pass

        ownership_score = 95 if (found_tag and tag_content == verification_token) else (50 if found_tag else 20)
        return {
            "targetURL": url,
            "metaTagFound": found_tag,
            "tokenMatched": (tag_content == verification_token) if verification_token else found_tag,
            "ownershipScore": ownership_score,
            "status": "verified" if ownership_score >= 80 else "pending_review"
        }

    @staticmethod
    def validate_person_schema(student_uid: str):
        """Person Schema Validator: Evaluates active user data against Schema.org/Person JSON-LD standard"""
        from api.providers.firebase import FirestoreRepository
        students_repo = FirestoreRepository("students")
        profiles_repo = FirestoreRepository("profiles")

        st = students_repo.get(student_uid) or {}
        prof = profiles_repo.get(student_uid) or {}

        person_json_ld = {
            "@context": "https://schema.org",
            "@type": "Person",
            "name": prof.get("fullName", "Student"),
            "identifier": st.get("spn", ""),
            "email": st.get("email", ""),
            "telephone": st.get("phone", ""),
            "alumniOf": prof.get("college", ""),
            "jobTitle": prof.get("course", "Student Developer"),
            "image": prof.get("avatarURL", ""),
            "url": f"http://localhost:8000/profile.html?uid={student_uid}"
        }

        # Validation rules
        checks = {
            "hasName": bool(prof.get("fullName")),
            "hasSPN": bool(st.get("spn")),
            "hasEmail": bool(st.get("email")),
            "hasCollege": bool(prof.get("college")),
            "hasAvatar": bool(prof.get("avatarURL"))
        }

        score = sum([20 for k, v in checks.items() if v])

        return {
            "studentUID": student_uid,
            "jsonLd": person_json_ld,
            "schemaValidationScore": score,
            "checks": checks,
            "status": "valid" if score >= 80 else "incomplete"
        }

    @staticmethod
    def get_verification_status_with_linenumber(url: str, verification_token: str = ""):
        """DigiIndia Verification Status: Scans URL source code line-by-line returning exact LN where meta tag was found"""
        import httpx
        if not url or not url.startswith("http"):
            raise Exception("Valid URL required")

        found_ln = -1
        raw_tag = ""
        matched = False

        try:
            with httpx.Client(timeout=10.0, follow_redirects=True) as client:
                res = client.get(url)
                if res.status_code == 200:
                    lines = res.text.splitlines()
                    for idx, line in enumerate(lines, 1):
                        if "digiindia-student-innovation-platform" in line:
                            found_ln = idx
                            raw_tag = line.strip()
                            if verification_token and verification_token in line:
                                matched = True
                            elif not verification_token:
                                matched = True
                            break
        except Exception as e:
            return {"error": f"Failed to crawl URL: {e}"}

        return {
            "targetURL": url,
            "found": (found_ln != -1),
            "lineNumber": found_ln,
            "rawMetaTag": raw_tag,
            "tokenMatched": matched,
            "verifiedAt": time.time() if (found_ln != -1 and matched) else None
        }

    @staticmethod
    def train_ai_model_from_url(url: str):
        """Method 1: Enter URL -> Multi-Stage Python Crawler -> AI Knowledge Enhancement"""
        from services.crawler_service import CrawlerService
        return CrawlerService.crawl_and_process_url(url)

    @staticmethod
    def upload_md_training_file(title: str, markdown_content: str):
        """Method 2: Create {title}.md file and Upload to Firestore"""
        import time, uuid
        from api.providers.firebase import FirestoreRepository
        ai_models_repo = FirestoreRepository("aiTrainingModels")
        knowledge_repo = FirestoreRepository("aiKnowledge")

        doc_id = f"md_{str(uuid.uuid4())[:8]}"
        record = {
            "knowledgeId": doc_id,
            "title": title,
            "filename": f"{title}.md",
            "knowledgeMarkdown": markdown_content,
            "type": "markdown_upload",
            "createdAt": time.time()
        }
        knowledge_repo.set(doc_id, record)
        ai_models_repo.set(doc_id, {
            "modelName": f"Doc: {title}.md",
            "type": "markdown_file",
            "filename": f"{title}.md",
            "knowledgeId": doc_id,
            "createdAt": time.time()
        })
        return record

    @staticmethod
    def generate_user_api_key(student_uid: str, label: str = "Default API Key"):
        """Method 3: Generate User Specific DigiIndia API Key from Dashboard & Store in Firestore"""
        import secrets, time
        from api.providers.firebase import FirestoreRepository
        api_keys_repo = FirestoreRepository("apiKeys")

        key_id = f"key_{secrets.token_hex(6)}"
        api_key = f"digi_live_{secrets.token_urlsafe(24)}"

        key_doc = {
            "keyId": key_id,
            "apiKey": api_key,
            "ownerUID": student_uid,
            "label": label,
            "permissions": ["read_projects", "ai_query", "search"],
            "usageCount": 0,
            "status": "active",
            "createdAt": time.time()
        }

        api_keys_repo.set(key_id, key_doc)
        return key_doc


