(function (window) {
  "use strict";

  const DPG_WEB_BASE = "https://dpgnotes.web.app";
  const DPG_API_BASE = "https://dpgnotes.onrender.com";
  const DPG_PROJECT_ID = "dpgnotes";
  const DPG_FIREBASE_WEB_KEY = "AIzaSyClhxuoGf7ELHD0srUBUPyQM6_CvYNafIE";

  const ANH_WEB_BASE = "https://anh-dashboard-881238.web.app";
  const ANH_PROJECT_ID = "anh-dashboard-881238";
  const ANH_FIREBASE_WEB_KEY = window.ANH_FIREBASE_WEB_KEY || "";

  const DPG_SESSION_KEY = "digi_dpg_sso_session_v1";
  const ANH_SESSION_KEY = "digi_anh_sso_session_v1";
  const GUEST_ID_KEY = "digiindia_guest_id_v1";
  const LONG_INTERVAL_MS = 7 * 24 * 60 * 60 * 1000; // 7 days

  function norm(val) {
    return String(val || "").trim().replace(/\s+/g, " ").toLowerCase();
  }

  // ---------------- Cookie Helpers for 2FA Long-Interval Tracking ----------------
  const Cookie2FA = {
    get(name) {
      const prefix = encodeURIComponent(name) + "=";
      const parts = (document.cookie || "").split(";");
      for (const raw of parts) {
        const part = raw.trim();
        if (part.startsWith(prefix)) {
          return decodeURIComponent(part.slice(prefix.length));
        }
      }
      return "";
    },
    set(name, value, days = 365) {
      const expires = new Date(Date.now() + days * 86400000).toUTCString();
      document.cookie = `${encodeURIComponent(name)}=${encodeURIComponent(String(value))}; expires=${expires}; path=/; SameSite=Lax`;
    },
    getConsent() {
      return this.get("digiindia_cookie_consent") !== "disabled";
    },
    setConsent(enabled) {
      this.set("digiindia_cookie_consent", enabled ? "enabled" : "disabled", 365);
    },
    recordLogout(uid) {
      if (!uid || !this.getConsent()) return;
      this.set(`digi_last_logout_${uid}`, String(Date.now()), 365);
    },
    recordVerified(uid) {
      if (!uid || !this.getConsent()) return;
      this.set(`digi_2fa_verified_${uid}`, String(Date.now()), 30);
    },
    needs2FA(uid, cookie2faEnabled = true) {
      if (!uid || !cookie2faEnabled || !this.getConsent()) return false;
      const lastLogout = Number(this.get(`digi_last_logout_${uid}`) || "0");
      const lastVerified = Number(this.get(`digi_2fa_verified_${uid}`) || "0");
      if (!lastLogout) return false;
      const now = Date.now();
      // Trigger 2FA if logged out for >= LONG_INTERVAL_MS OR if lastVerified is older than lastLogout
      if (now - lastLogout >= LONG_INTERVAL_MS) return true;
      if (lastVerified && lastLogout > lastVerified && now - lastVerified >= LONG_INTERVAL_MS) return true;
      return false;
    }
  };

  // ---------------- Firestore REST Helpers ----------------
  function encodeFirestoreValue(v) {
    if (v === null || v === undefined) return { nullValue: null };
    if (typeof v === "boolean") return { booleanValue: v };
    if (typeof v === "number") {
      return Number.isInteger(v) ? { integerValue: String(v) } : { doubleValue: v };
    }
    if (Array.isArray(v)) {
      return { arrayValue: { values: v.map(encodeFirestoreValue) } };
    }
    if (typeof v === "object") {
      const fields = {};
      for (const [k, val] of Object.entries(v)) {
        if (val !== undefined) fields[k] = encodeFirestoreValue(val);
      }
      return { mapValue: { fields } };
    }
    return { stringValue: String(v) };
  }

  function decodeFirestoreValue(val) {
    if (!val || typeof val !== "object") return val;
    if ("stringValue" in val) return val.stringValue;
    if ("integerValue" in val) return Number(val.integerValue);
    if ("doubleValue" in val) return Number(val.doubleValue);
    if ("booleanValue" in val) return Boolean(val.booleanValue);
    if ("timestampValue" in val) return val.timestampValue;
    if ("nullValue" in val) return null;
    if ("arrayValue" in val) return (val.arrayValue.values || []).map(decodeFirestoreValue);
    if ("mapValue" in val) {
      const out = {};
      const fields = val.mapValue.fields || {};
      for (const [k, v] of Object.entries(fields)) out[k] = decodeFirestoreValue(v);
      return out;
    }
    return val;
  }

  function decodeFirestoreDoc(doc) {
    if (!doc || !doc.fields) return null;
    const out = {};
    for (const [k, v] of Object.entries(doc.fields)) out[k] = decodeFirestoreValue(v);
    if (doc.name) out._id = doc.name.split("/").pop();
    return out;
  }

  async function refreshFirebaseToken(refreshToken, apiKey) {
    if (!refreshToken || !apiKey) return null;
    const res = await fetch(`https://securetoken.googleapis.com/v1/token?key=${encodeURIComponent(apiKey)}`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: `grant_type=refresh_token&refresh_token=${encodeURIComponent(refreshToken)}`
    });
    if (!res.ok) return null;
    const data = await res.json();
    return { idToken: data.id_token, refreshToken: data.refresh_token || refreshToken };
  }

  function getStoredSession(key) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  }

  function setStoredSession(key, data) {
    try {
      localStorage.setItem(key, JSON.stringify(data));
    } catch {}
  }

  async function getValidDpgToken() {
    const sess = getStoredSession(DPG_SESSION_KEY);
    if (!sess) return "";
    const ageMs = Date.now() - Number(sess.savedAt || 0);
    if (sess.idToken && ageMs < 50 * 60 * 1000) return sess.idToken;
    if (sess.refreshToken) {
      const refreshed = await refreshFirebaseToken(sess.refreshToken, DPG_FIREBASE_WEB_KEY).catch(() => null);
      if (refreshed?.idToken) {
        setStoredSession(DPG_SESSION_KEY, {
          ...sess,
          idToken: refreshed.idToken,
          refreshToken: refreshed.refreshToken,
          savedAt: Date.now()
        });
        return refreshed.idToken;
      }
    }
    return sess.idToken || "";
  }

  async function fsRequest(projectId, path, method = "GET", body = null, idToken = "") {
    const base = `https://firestore.googleapis.com/v1/projects/${projectId}/databases/(default)/documents`;
    const url = `${base}/${path.replace(/^\/+/, "")}`;
    const doFetch = (tok) => {
      const headers = { "Content-Type": "application/json" };
      if (tok) headers["Authorization"] = `Bearer ${tok}`;
      return fetch(url, { method, headers, body: body ? JSON.stringify(body) : undefined });
    };

    let res = await doFetch(idToken);
    if (res.status === 401 && idToken) {
      if (projectId === DPG_PROJECT_ID) {
        const sess = getStoredSession(DPG_SESSION_KEY);
        const refreshed = sess?.refreshToken
          ? await refreshFirebaseToken(sess.refreshToken, DPG_FIREBASE_WEB_KEY).catch(() => null)
          : null;
        if (refreshed?.idToken) {
          setStoredSession(DPG_SESSION_KEY, { ...sess, idToken: refreshed.idToken, refreshToken: refreshed.refreshToken, savedAt: Date.now() });
          res = await doFetch(refreshed.idToken);
        }
      }
      if (res.status === 401 && method === "GET") {
        res = await doFetch(""); // Fallback to public read if token expired/invalid
      }
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err?.error?.message || `Firestore ${method} failed (${res.status})`);
    }
    if (method === "DELETE") return { deleted: true };
    return res.json();
  }

  async function fsPatchFields(projectId, docPath, dataObj, idToken) {
    const keys = Object.keys(dataObj);
    const mask = keys.map(k => `updateMask.fieldPaths=${encodeURIComponent(k)}`).join("&");
    const fields = {};
    for (const k of keys) fields[k] = encodeFirestoreValue(dataObj[k]);
    return fsRequest(projectId, `${docPath}?${mask}`, "PATCH", { fields }, idToken);
  }

  async function fsCreateDoc(projectId, collectionPath, dataObj, idToken, docId = "") {
    const fields = {};
    for (const [k, v] of Object.entries(dataObj)) {
      if (v !== undefined) fields[k] = encodeFirestoreValue(v);
    }
    const qs = docId ? `?documentId=${encodeURIComponent(docId)}` : "";
    return fsRequest(projectId, `${collectionPath}${qs}`, "POST", { fields }, idToken);
  }

  async function fsRunQuery(projectId, structuredQuery, idToken = "") {
    const url = `https://firestore.googleapis.com/v1/projects/${projectId}/databases/(default)/documents:runQuery`;
    const doQuery = (tok) => {
      const headers = { "Content-Type": "application/json" };
      if (tok) headers["Authorization"] = `Bearer ${tok}`;
      return fetch(url, { method: "POST", headers, body: JSON.stringify({ structuredQuery }) });
    };
    let res = await doQuery(idToken);
    if (res.status === 401 && idToken) {
      res = await doQuery(""); // Public read fallback
    }
    if (!res.ok) return [];
    const rows = await res.json();
    return rows.filter(r => r.document).map(r => ({
      ...decodeFirestoreDoc(r.document),
      _path: r.document.name
    }));
  }

  // ---------------- SSO Popups ----------------
  function openSsoPopup(url, expectedType, allowedOrigins) {
    return new Promise((resolve, reject) => {
      const w = 520, h = 680;
      const left = Math.max(0, (window.screen.width - w) / 2);
      const top = Math.max(0, (window.screen.height - h) / 2);
      const popup = window.open(url, "digiindia_sso_popup", `width=${w},height=${h},left=${left},top=${top},resizable=yes,scrollbars=yes`);
      if (!popup) {
        reject(new Error("Popup blocked by browser. Please allow popups for SSO."));
        return;
      }
      let settled = false;
      const cleanup = () => {
        window.removeEventListener("message", onMsg);
        clearInterval(pollTimer);
      };
      const onMsg = (event) => {
        if (!allowedOrigins.includes(event.origin)) return;
        const data = event.data || {};
        if (data.type !== expectedType) return;
        settled = true;
        cleanup();
        try { popup.close(); } catch {}
        resolve(data);
      };
      window.addEventListener("message", onMsg);
      const pollTimer = setInterval(() => {
        if (popup.closed && !settled) {
          cleanup();
          reject(new Error("SSO window was closed before completing authentication."));
        }
      }, 500);
    });
  }

  async function openDpgNotesSso() {
    const url = `${DPG_WEB_BASE}/auth-layer.html?sso_app=digiindia&sso_origin=${encodeURIComponent(window.location.origin)}`;
    const payload = await openSsoPopup(url, "DPGNOTES_SSO_TOKEN", [
      "https://dpgnotes.web.app",
      "https://dpgnotes.firebaseapp.com",
      "http://localhost:5000",
      "http://127.0.0.1:5000"
    ]);
    setStoredSession(DPG_SESSION_KEY, {
      uid: payload.uid,
      email: payload.email,
      idToken: payload.idToken,
      refreshToken: payload.refreshToken,
      savedAt: Date.now()
    });
    return payload;
  }

  async function openAnhSso() {
    const url = `${ANH_WEB_BASE}/?sso_app=digiindia&sso_origin=${encodeURIComponent(window.location.origin)}`;
    const payload = await openSsoPopup(url, "ANH_SSO_TOKEN", [
      "https://anh-dashboard-881238.web.app",
      "https://anh-dashboard-881238.firebaseapp.com",
      "http://localhost:5000",
      "http://127.0.0.1:5000"
    ]);
    setStoredSession(ANH_SESSION_KEY, {
      uid: payload.uid,
      email: payload.email,
      idToken: payload.idToken,
      refreshToken: payload.refreshToken,
      savedAt: Date.now()
    });
    return payload;
  }

  // ---------------- Strict Validation & Bidirectional Linking ----------------
  async function linkDpgNotesFlow(digiData, dpgPayload) {
    if (norm(digiData.verificationStatus) !== "verified") {
      throw new Error("Your DigiIndia Student account must be Verified before linking DPGNotes.");
    }
    const dpgUid = dpgPayload.uid || dpgPayload.dpgUid;
    const dpgToken = dpgPayload.idToken || getStoredSession(DPG_SESSION_KEY)?.idToken || "";

    // Fetch authoritative DPGNotes user document
    let dpgUserDoc = {};
    try {
      const raw = await fsRequest(DPG_PROJECT_ID, `users/${dpgUid}`, "GET", null, dpgToken);
      dpgUserDoc = decodeFirestoreDoc(raw) || {};
    } catch {}

    const mergedDpg = { ...dpgPayload, ...dpgUserDoc, uid: dpgUid };
    const role = norm(mergedDpg.userType || mergedDpg.role || "student");
    const status = norm(mergedDpg.status || "active");
    if (role === "faculty" || role === "teacher" || role === "staff" || role === "professor" || (role && role !== "student")) {
      throw new Error("Only DPGNotes Student Contributor accounts can link with DigiIndia. Faculty accounts are not allowed.");
    }
    if (status === "suspended" || status === "blocked" || status === "disabled") {
      throw new Error("This DPGNotes account is currently suspended or disabled.");
    }
    if (norm(mergedDpg.email) !== norm(digiData.email)) {
      throw new Error(`Email mismatch: DPGNotes (${mergedDpg.email}) does not match DigiIndia (${digiData.email}).`);
    }
    if (mergedDpg.linkedDigiIndiaUid && mergedDpg.linkedDigiIndiaUid !== digiData.uid) {
      throw new Error("This DPGNotes account is already linked to another DigiIndia account.");
    }

    // Match Name & Email; check College/Course/Graduation Year only when both sides have values
    const digiProfile = digiData.profile || {};
    if (norm(digiProfile.fullName) && norm(mergedDpg.name) && norm(digiProfile.fullName) !== norm(mergedDpg.name)) {
      throw new Error(`Full Name mismatch: DigiIndia ('${digiProfile.fullName || ""}') vs DPGNotes ('${mergedDpg.name || ""}').`);
    }
    const dpgCollege = mergedDpg.collegeName || mergedDpg.universityName || "";
    if (norm(digiProfile.college) && norm(dpgCollege) && norm(digiProfile.college) !== norm(dpgCollege)) {
      throw new Error(`College/University mismatch: DigiIndia ('${digiProfile.college || ""}') vs DPGNotes ('${dpgCollege}').`);
    }
    if (norm(digiProfile.course) && norm(mergedDpg.course) && norm(digiProfile.course) !== norm(mergedDpg.course)) {
      throw new Error(`Course mismatch: DigiIndia ('${digiProfile.course || ""}') vs DPGNotes ('${mergedDpg.course || ""}').`);
    }
    if (digiProfile.graduationYear && mergedDpg.graduationYear && norm(digiProfile.graduationYear) !== norm(mergedDpg.graduationYear)) {
      throw new Error(`Graduation Year mismatch: DigiIndia ('${digiProfile.graduationYear}') vs DPGNotes ('${mergedDpg.graduationYear}').`);
    }

    // 1. Update DigiIndia Firestore via backend
    const res = await API.request("/students/ecosystem-links/dpgnotes", {
      method: "POST",
      body: JSON.stringify({
        dpgUid,
        email: mergedDpg.email,
        name: mergedDpg.name,
        userType: "Student",
        isContributor: true,
        isVerified: true,
        collegeName: dpgCollege,
        course: mergedDpg.course || "",
        graduationYear: mergedDpg.graduationYear || "",
        studentId: mergedDpg.studentId || "",
        profilePic: mergedDpg.profilePic || "",
        dpgCoins: Number(mergedDpg.dpgCoins || 0)
      })
    });

    // 2. Update DPGNotes Firestore (users/{dpgUid} + digiindia_links/{dpgUid})
    if (dpgToken) {
      await fsPatchFields(DPG_PROJECT_ID, `users/${dpgUid}`, {
        linkedDigiIndiaUid: digiData.uid,
        linkedDigiIndiaSpn: digiData.spn || "",
        linkedDigiIndiaEmail: digiData.email,
        digiIndiaLinkedAt: new Date().toISOString()
      }, dpgToken);

      await fsPatchFields(DPG_PROJECT_ID, `digiindia_links/${dpgUid}`, {
        dpgUid,
        digiIndiaUid: digiData.uid,
        digiIndiaSpn: digiData.spn || "",
        email: digiData.email,
        linkedAt: new Date().toISOString()
      }, dpgToken).catch(() => {});
    }

    return res;
  }

  async function linkAnhFlow(digiData, anhPayload) {
    if (norm(digiData.verificationStatus) !== "verified") {
      throw new Error("Your DigiIndia Student account must be Verified before linking ANH Dashboard.");
    }
    const anhUid = anhPayload.uid || anhPayload.anhUid;
    const anhToken = anhPayload.idToken || getStoredSession(ANH_SESSION_KEY)?.idToken || "";

    let anhUserDoc = {};
    if (anhToken) {
      try {
        const raw = await fsRequest(ANH_PROJECT_ID, `users/${anhUid}`, "GET", null, anhToken);
        anhUserDoc = decodeFirestoreDoc(raw) || {};
      } catch {}
    }

    const mergedAnh = { ...anhPayload, ...anhUserDoc, uid: anhUid };
    if (norm(mergedAnh.email) !== norm(digiData.email)) {
      throw new Error(`Email mismatch: ANH Dashboard (${mergedAnh.email}) does not match DigiIndia (${digiData.email}).`);
    }
    const existingDigi = mergedAnh.linked_accounts?.digiindia;
    if (existingDigi?.linked && existingDigi.digi_uid && existingDigi.digi_uid !== digiData.uid) {
      throw new Error("This ANH Dashboard account is already linked to another DigiIndia account.");
    }

    // Check if ANH itself is linked to DPGNotes -> prepare auto-connect payload
    const anhDpg = mergedAnh.linked_accounts?.dpgnotes;
    let dpgAutoPayload = null;
    if (anhDpg && anhDpg.linked && anhDpg.dpg_uid) {
      try {
        const rawDpg = await fsRequest(DPG_PROJECT_ID, `users/${anhDpg.dpg_uid}`, "GET", null, "");
        const dpgDoc = decodeFirestoreDoc(rawDpg);
        if (dpgDoc) {
          dpgAutoPayload = { ...dpgDoc, uid: anhDpg.dpg_uid, dpgUid: anhDpg.dpg_uid };
        }
      } catch {}
    }

    // 1. Save ANH link (and auto-validate DPGNotes inside backend scope)
    const res = await API.request("/students/ecosystem-links/anh", {
      method: "POST",
      body: JSON.stringify({
        anhUid,
        user_id: mergedAnh.user_id || "",
        email: mergedAnh.email,
        full_name: mergedAnh.full_name || "",
        dpgPayload: dpgAutoPayload
      })
    });

    // 2. Update ANH Dashboard Firestore (users/{anhUid})
    if (anhToken) {
      const nextLinked = {
        ...(mergedAnh.linked_accounts || {}),
        digiindia: {
          linked: true,
          digi_uid: digiData.uid,
          spn: digiData.spn || "",
          email: digiData.email,
          full_name: digiData.profile?.fullName || "",
          linked_at: new Date().toISOString()
        }
      };
      const providers = Array.isArray(mergedAnh.auth_providers) ? [...mergedAnh.auth_providers] : [];
      if (!providers.includes("digiindia")) providers.push("digiindia");
      await fsPatchFields(ANH_PROJECT_ID, `users/${anhUid}`, {
        linked_accounts: nextLinked,
        auth_providers: providers,
        updated_at: new Date().toISOString()
      }, anhToken);
    }

    // 3. If backend auto-linked DPGNotes, also mirror link to DPGNotes Firestore if DPG token exists
    if (res.dpgAutoLink?.linked && dpgAutoPayload) {
      const dpgToken = getStoredSession(DPG_SESSION_KEY)?.idToken || "";
      if (dpgToken) {
        await fsPatchFields(DPG_PROJECT_ID, `users/${dpgAutoPayload.uid}`, {
          linkedDigiIndiaUid: digiData.uid,
          linkedDigiIndiaSpn: digiData.spn || "",
          linkedDigiIndiaEmail: digiData.email,
          digiIndiaLinkedAt: new Date().toISOString()
        }, dpgToken).catch(() => {});
      }
    }

    return res;
  }

  // ---------------- DPGNotes Search & DPGCoins ----------------
  const DpgSearchBridge = {
    async searchAll(queryText) {
      const q = norm(queryText);
      if (!q) return [];
      const results = [];

      const [pdfs, quizzes, assignments, practicals] = await Promise.all([
        fsRunQuery(DPG_PROJECT_ID, { from: [{ collectionId: "documents" }], limit: 60 }).catch(() => []),
        fsRunQuery(DPG_PROJECT_ID, { from: [{ collectionId: "quizDirectory" }], limit: 60 }).catch(() => []),
        fsRunQuery(DPG_PROJECT_ID, { from: [{ collectionId: "solutions", allDescendants: true }], limit: 80 }).catch(() => []),
        Promise.resolve([])
      ]);

      const matchQuery = (fields) => fields.some(f => norm(f).includes(q));
      const isPublicDpgResource = (item, isPdf = false) => {
        if (!item) return false;
        const vis = norm(item.visibility);
        const st = norm(item.status);
        const mode = norm(item.accessMode || item.shareMode);
        if (vis && vis !== "public") return false; // excludes private, protected, unlisted
        if (mode && mode !== "public") return false;
        if (item.isPublic === false) return false;
        if (item.isPasswordProtected === true || item.isEncrypted === true) return false;
        if (item.passwordHash || item.accessKey || item.secretKey || item.shareToken || item.passkey) return false;
        if (st && ["archived", "private", "draft", "rejected", "pending", "suspended"].includes(st)) return false;
        if (isPdf && st && st !== "approved" && item.isApproved !== true) return false;
        return true;
      };

      for (const doc of pdfs) {
        if (!isPublicDpgResource(doc, true)) continue;
        const docAuthorName = doc.userName || doc.authorName || doc.ownerName || doc.contributorName || "";
        if (!matchQuery([doc.title, doc.description, doc.discipline, (doc.tags || []).join(" "), docAuthorName])) continue;
        results.push({
          type: "PDF Resource",
          badgeColor: "primary",
          title: doc.title || "Untitled PDF",
          description: doc.description || doc.discipline || "DPGNotes PDF Resource",
          url: `${DPG_WEB_BASE}/dpgnotes-pdf-viewer.html?resourceID=${encodeURIComponent(doc._id || doc.documentId)}&title=${encodeURIComponent(doc.title || "")}`,
          authorUid: doc.userId || doc.uploaderId || doc.uploaderUid || doc.uid || "",
          authorName: docAuthorName || "DPGNotes Contributor",
          authorPhoto: doc.userPhoto || doc.profilePic || ""
        });
      }

      for (const qz of quizzes) {
        if (!isPublicDpgResource(qz, false)) continue;
        const qzAuthorName = qz.ownerName || qz.contributorName || qz.authorName || qz.userName || qz.creatorName || qz.createdByName || "";
        if (!matchQuery([qz.title, qz.subjectName, qz.subject, qz.subjectCode, (qz.tags || []).join(" "), qzAuthorName])) continue;
        const pathParts = (qz._path || "").split("/");
        const contribIdx = pathParts.indexOf("contributors");
        const pathUid = (contribIdx >= 0 && pathParts[contribIdx + 1]) ? pathParts[contribIdx + 1] : "";
        results.push({
          type: "Quiz",
          badgeColor: "success",
          title: qz.title || qz.subjectName || "Online Quiz",
          description: `${qz.subjectName || qz.subject || ""} ${qz.totalQuestions ? `(${qz.totalQuestions} Questions)` : ""}`.trim() || "Public DPGNotes Quiz",
          url: `${DPG_WEB_BASE}/Quizes/index.html?quizId=${encodeURIComponent(qz._id || qz.quizId)}`,
          authorUid: qz.contributorUid || qz.authorUid || qz.userId || qz.uid || qz.createdBy || qz.ownerUid || pathUid || "",
          authorName: qzAuthorName || "DPGNotes Contributor",
          authorPhoto: qz.contributorPhoto || qz.authorPhoto || qz.userPhoto || qz.photoURL || ""
        });
      }

      for (const sol of assignments) {
        if (!isPublicDpgResource(sol, false)) continue;
        const solAuthorName = sol.studentName || sol.contributorName || sol.authorName || sol.userName || sol.creatorName || "";
        if (!matchQuery([sol.subjectName, sol.title, sol.subject, sol.subjectCode, sol.question, solAuthorName])) continue;
        const isPractical = (sol._path || "").includes("practical_solutions");
        const id = sol._id || sol.solutionId || "";
        const basePath = isPractical ? "PracticalSolution" : "AssignmentSolution";
        const pathParts = (sol._path || "").split("/");
        const colIdx = pathParts.indexOf(isPractical ? "practical_solutions" : "assignment_solutions");
        const pathUid = (colIdx >= 0 && pathParts[colIdx + 1]) ? pathParts[colIdx + 1] : "";
        const contribUid = sol.contributorUid || sol.authorUid || sol.uid || sol.userId || sol.createdBy || pathUid || "";
        results.push({
          type: isPractical ? "Practical Solution" : "Assignment Solution",
          badgeColor: isPractical ? "info" : "warning",
          title: sol.subjectName || sol.title || sol.subject || sol.subjectCode || (isPractical ? "Practical Lab Solution" : "Assignment Solution"),
          description: sol.subjectCode ? `Subject Code: ${sol.subjectCode}` : (sol.description || "Verified Solution"),
          url: `${DPG_WEB_BASE}/${basePath}/index.html?id=${encodeURIComponent(id)}${contribUid ? `&contributor=${encodeURIComponent(contribUid)}` : ""}`,
          authorUid: contribUid,
          authorName: solAuthorName || "DPGNotes Contributor",
          authorPhoto: sol.photoURL || sol.profilePic || sol.contributorPhoto || sol.authorPhoto || sol.userPhoto || ""
        });
      }

      void practicals;
      const topResults = results.slice(0, 30);

      // Enrich missing contributor names/photos from DPGNotes users/{uid} so hover card & name always work
      const uidsToFetch = Array.from(new Set(
        topResults.map(r => r.authorUid).filter(Boolean)
      )).slice(0, 20);
      if (uidsToFetch.length) {
        const userMap = {};
        await Promise.all(uidsToFetch.map(async (u) => {
          try {
            const raw = await fsRequest(DPG_PROJECT_ID, `users/${encodeURIComponent(u)}`, "GET", null, "");
            const d = decodeFirestoreDoc(raw);
            if (d) userMap[u] = d;
          } catch {}
        }));
        for (const r of topResults) {
          const uDoc = userMap[r.authorUid];
          if (uDoc) {
            if (!r.authorName || r.authorName === "DPGNotes Contributor") {
              r.authorName = uDoc.name || uDoc.fullName || r.authorName;
            }
            if (!r.authorPhoto && uDoc.profilePic) {
              r.authorPhoto = uDoc.profilePic;
            }
          }
        }
      }

      return topResults;
    },

    async deductCoinsForSearch(dpgUid, queryText, coinCost = 800, sourceLabel = "DigiIndia Search Engine") {
      const token = await getValidDpgToken();
      if (!token) throw new Error("DPGNotes session expired. Please re-link or sign in to DPGNotes in Dashboard Settings.");
      const rawUser = await fsRequest(DPG_PROJECT_ID, `users/${dpgUid}`, "GET", null, token);
      const userDoc = decodeFirestoreDoc(rawUser) || {};
      const currentBalance = Number(userDoc.dpgCoins || 0);
      if (currentBalance < coinCost) {
        throw new Error(`Insufficient DPGCoins (${currentBalance}). ${coinCost} DPGCoins required per over-quota request.`);
      }
      const newBalance = currentBalance - coinCost;
      await fsPatchFields(DPG_PROJECT_ID, `users/${dpgUid}`, { dpgCoins: newBalance }, token);
      await fsCreateDoc(DPG_PROJECT_ID, `users/${dpgUid}/coins_transactions`, {
        particulars: `${sourceLabel} Over-Quota: "${String(queryText || "").slice(0, 50)}"`,
        type: "Debit",
        amount: coinCost,
        previousBalance: currentBalance,
        currentBalance: newBalance,
        source: sourceLabel,
        timestamp: new Date().toISOString()
      }, token);
      return newBalance;
    }
  };

  // ---------------- DPGNotes Resource CRUD ----------------
  const DpgResourceManager = {
    getToken() {
      return getStoredSession(DPG_SESSION_KEY)?.idToken || "";
    },
    async listAll(dpgUid) {
      // All 4 resource collections are public-read in DPGNotes firestore.rules; omit stale Bearer tokens to prevent 401 console errors
      const [pdfs, assignments, practicals, quizzes] = await Promise.all([
        fsRunQuery(DPG_PROJECT_ID, {
          from: [{ collectionId: "documents" }],
          where: { fieldFilter: { field: { fieldPath: "userId" }, op: "EQUAL", value: { stringValue: dpgUid } } },
          limit: 50
        }, "").catch(() => []),
        fsRequest(DPG_PROJECT_ID, `assignment_solutions/${dpgUid}/solutions`, "GET", null, "")
          .then(r => (r.documents || []).map(decodeFirestoreDoc)).catch(() => []),
        fsRequest(DPG_PROJECT_ID, `practical_solutions/${dpgUid}/solutions`, "GET", null, "")
          .then(r => (r.documents || []).map(decodeFirestoreDoc)).catch(() => []),
        fsRequest(DPG_PROJECT_ID, `contributors/${dpgUid}/quizzes`, "GET", null, "")
          .then(r => (r.documents || []).map(decodeFirestoreDoc)).catch(() => [])
      ]);
      return { pdfs, assignments, practicals, quizzes };
    },
    async createResource(kind, dpgUid, userName, payload) {
      const token = this.getToken();
      if (!token) throw new Error("DPGNotes SSO token missing. Re-authenticate DPGNotes in Settings.");
      const now = new Date().toISOString();
      if (kind === "pdf") {
        const docId = `doc_${Date.now()}`;
        return fsCreateDoc(DPG_PROJECT_ID, "documents", {
          documentId: docId,
          title: payload.title,
          description: payload.description || "",
          category: payload.category || "T&N",
          discipline: payload.discipline || "Computer Science",
          tags: payload.tags || [],
          pdfUrl: payload.url,
          userId: dpgUid,
          userName,
          visibility: payload.visibility || "public",
          createdAt: now
        }, token, docId);
      }
      if (kind === "assignment" || kind === "practical") {
        const col = kind === "assignment" ? "assignment_solutions" : "practical_solutions";
        const solId = `sol_${Date.now()}`;
        return fsCreateDoc(DPG_PROJECT_ID, `${col}/${dpgUid}/solutions`, {
          solutionId: solId,
          title: payload.title,
          subject: payload.discipline || "",
          description: payload.description || "",
          content: payload.content || payload.description || "",
          contributorUid: dpgUid,
          contributorName: userName,
          visibility: payload.visibility || "public",
          createdAt: now
        }, token, solId);
      }
      if (kind === "quiz") {
        const quizId = `quiz_${Date.now()}`;
        await fsCreateDoc(DPG_PROJECT_ID, `contributors/${dpgUid}/quizzes`, {
          quizId,
          title: payload.title,
          subject: payload.discipline || "",
          description: payload.description || "",
          contributorUid: dpgUid,
          contributorName: userName,
          visibility: payload.visibility || "public",
          createdAt: now
        }, token, quizId);
        return fsCreateDoc(DPG_PROJECT_ID, "quizDirectory", {
          quizId,
          title: payload.title,
          subject: payload.discipline || "",
          contributorUid: dpgUid,
          contributorName: userName,
          visibility: payload.visibility || "public",
          createdAt: now
        }, token, quizId);
      }
    },
    async updateResource(kind, dpgUid, id, updates) {
      const token = this.getToken();
      if (!token) throw new Error("DPGNotes SSO token missing.");
      if (kind === "pdf") return fsPatchFields(DPG_PROJECT_ID, `documents/${id}`, updates, token);
      if (kind === "assignment") return fsPatchFields(DPG_PROJECT_ID, `assignment_solutions/${dpgUid}/solutions/${id}`, updates, token);
      if (kind === "practical") return fsPatchFields(DPG_PROJECT_ID, `practical_solutions/${dpgUid}/solutions/${id}`, updates, token);
      if (kind === "quiz") {
        await fsPatchFields(DPG_PROJECT_ID, `contributors/${dpgUid}/quizzes/${id}`, updates, token);
        return fsPatchFields(DPG_PROJECT_ID, `quizDirectory/${id}`, updates, token).catch(() => {});
      }
    },
    async deleteResource(kind, dpgUid, id) {
      const token = this.getToken();
      if (!token) throw new Error("DPGNotes SSO token missing.");
      if (kind === "pdf") return fsRequest(DPG_PROJECT_ID, `documents/${id}`, "DELETE", null, token);
      if (kind === "assignment") return fsRequest(DPG_PROJECT_ID, `assignment_solutions/${dpgUid}/solutions/${id}`, "DELETE", null, token);
      if (kind === "practical") return fsRequest(DPG_PROJECT_ID, `practical_solutions/${dpgUid}/solutions/${id}`, "DELETE", null, token);
      if (kind === "quiz") {
        await fsRequest(DPG_PROJECT_ID, `contributors/${dpgUid}/quizzes/${id}`, "DELETE", null, token);
        return fsRequest(DPG_PROJECT_ID, `quizDirectory/${id}`, "DELETE", null, token).catch(() => {});
      }
    }
  };

  function getGuestId() {
    let gid = localStorage.getItem(GUEST_ID_KEY);
    if (!gid) {
      gid = "g_" + Math.random().toString(36).slice(2, 12);
      localStorage.setItem(GUEST_ID_KEY, gid);
    }
    return gid;
  }

  window.EcosystemSync = {
    DPG_WEB_BASE,
    DPG_API_BASE,
    ANH_WEB_BASE,
    DPG_SESSION_KEY,
    ANH_SESSION_KEY,
    Cookie2FA,
    openDpgNotesSso,
    openAnhSso,
    linkDpgNotesFlow,
    linkAnhFlow,
    DpgSearchBridge,
    DpgResourceManager,
    getGuestId,
    getStoredSession,
    fsRequest,
    fsPatchFields
  };
})(window);
