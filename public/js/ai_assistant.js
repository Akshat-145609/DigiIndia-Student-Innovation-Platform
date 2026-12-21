const DigiIndiaAI = {
    escapeHtml(str) {
        return String(str ?? "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    },

    renderMarkdown(mdText, modelName = "Gemini AI", charCount = 0) {
        const raw = String(mdText || "");
        const count = charCount || raw.length;
        let html = "";
        if (typeof marked !== "undefined" && typeof marked.parse === "function") {
            html = marked.parse(raw, { breaks: true, gfm: true });
        } else {
            html = `<div style="white-space: pre-wrap;">${this.escapeHtml(raw)}</div>`;
        }
        return `
            <div class="bg-white rounded-3 p-3 shadow-sm border mt-2">
                <div class="d-flex justify-content-between align-items-center mb-2 pb-1 border-bottom">
                    <span class="badge bg-primary-subtle text-primary">${this.escapeHtml(modelName)}</span>
                    <span class="badge bg-light text-secondary border">${count} chars</span>
                </div>
                <div class="ai-md-body small text-dark" style="line-height: 1.6;">${html}</div>
            </div>
        `;
    },

    highlightCode(container) {
        if (!container || typeof Prism === "undefined") return;
        try {
            Prism.highlightAllUnder(container);
        } catch {}
    },

    renderAuditSnippet(audit) {
        if (!audit) return "";
        const grade = String(audit.headingGrade || "B").toUpperCase();
        const gradeClass = grade === "A" ? "bg-success-subtle text-success" : (grade === "B" ? "bg-warning-subtle text-warning" : "bg-danger-subtle text-danger");
        return `
            <div class="ai-url-audit-card mb-2">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <span class="fw-bold text-primary small"><i class="bi bi-globe2 me-1"></i>AI URL Analyzer Snapshot</span>
                    <span class="ai-grade-pill ${gradeClass}">Heading Grade: ${this.escapeHtml(grade)}</span>
                </div>
                <div class="small mb-1"><strong>URL:</strong> <code>${this.escapeHtml(audit.url || "")}</code></div>
                <div class="small mb-1"><strong>Title:</strong> ${this.escapeHtml(audit.title || "N/A")}</div>
                <div class="small mb-1"><strong>Runtime Title:</strong> ${this.escapeHtml(audit.runtimeTitle || "N/A")}</div>
                <div class="small mb-1"><strong>Description:</strong> ${this.escapeHtml(audit.description || "N/A")}</div>
                <div class="small mb-1"><strong>Runtime Description:</strong> ${this.escapeHtml(audit.runtimeDescription || "N/A")}</div>
                <div class="small"><strong>Heading Structure:</strong> ${this.escapeHtml(audit.headingStructureStatus || "-")} | <strong>Score:</strong> <span class="badge bg-primary">${audit.overallScore ?? 75}/100</span></div>
            </div>
        `;
    },

    async analyzeUrl(url) {
        if (!url) return "<div class='alert alert-warning small'>Please enter a valid target URL.</div>";
        try {
            const res = await API.request(`/ai/analyze-url?url=${encodeURIComponent(url)}`, { method: "POST" });
            const snippet = this.renderAuditSnippet(res.auditJson);
            const overview = this.renderMarkdown(res.reply || res.analysis || "", res.model || "Gemini + AI-URL-Analyzer", res.charCount || 0);
            return `${snippet}${overview}`;
        } catch (err) {
            return `<div class="alert alert-danger small">Error analyzing URL: ${this.escapeHtml(err.message)}</div>`;
        }
    },

    async analyzeSEO(url) {
        if (!url) return "<div class='alert alert-warning small'>Please enter a valid target URL.</div>";
        try {
            const res = await API.request(`/ai/analyze-seo?url=${encodeURIComponent(url)}`, { method: "POST" });
            const renderList = (items, cls, label) => {
                if (!items || !items.length) return "";
                return `
                    <div class="mt-2">
                        <div class="fw-semibold small text-${cls} mb-1">${label} (${items.length})</div>
                        ${items.slice(0, 6).map(i => `<div class="small text-muted">• <strong>${this.escapeHtml(i.name)}:</strong> ${this.escapeHtml(i.detail || "")}</div>`).join("")}
                    </div>
                `;
            };
            const headerCard = `
                <div class="ai-url-audit-card mb-2">
                    <div class="d-flex justify-content-between align-items-center mb-2">
                        <h6 class="fw-bold text-success mb-0 small"><i class="bi bi-search me-1"></i>AI URL Analyzer SEO Report</h6>
                        <span class="badge bg-success">${res.seoScore ?? 75} / 100</span>
                    </div>
                    <p class="small text-muted mb-2">URL: <code>${this.escapeHtml(res.url || url)}</code></p>
                    <div class="d-flex gap-2 flex-wrap small mb-2">
                        <span class="badge bg-success-subtle text-success">Passed: ${res.passedCount ?? 0}</span>
                        <span class="badge bg-warning-subtle text-warning">Warning: ${res.warningCount ?? 0}</span>
                        <span class="badge bg-danger-subtle text-danger">Failed: ${res.failedCount ?? 0}</span>
                    </div>
                    ${renderList(res.passedChecks, "success", "Passed")}
                    ${renderList(res.warningChecks, "warning", "Warnings")}
                    ${renderList(res.failedChecks, "danger", "Failed")}
                </div>
            `;
            const overview = res.reply ? this.renderMarkdown(res.reply, res.model || "Gemini SEO", res.charCount || 0) : "";
            return `${headerCard}${overview}`;
        } catch (err) {
            return `<div class="alert alert-danger small">Error analyzing SEO: ${this.escapeHtml(err.message)}</div>`;
        }
    },

    async analyzeOwnershipUrl(url, verificationToken = "") {
        if (!url) return "<div class='alert alert-warning small'>Please enter a valid target URL.</div>";
        try {
            const res = await API.request(`/ai/analyze-ownership-url?url=${encodeURIComponent(url)}&verification_token=${encodeURIComponent(verificationToken)}`, { method: "POST" });
            return `
            <div class="ai-url-audit-card">
                <h6 class="fw-bold text-primary mb-2 small"><i class="bi bi-shield-check me-1"></i>Ownership Meta Tag Audit</h6>
                <p class="small text-muted mb-2">Target URL: <code>${this.escapeHtml(res.targetURL)}</code></p>
                <p class="small mb-1">Meta Tag Found: <strong>${res.metaTagFound ? "YES" : "NO"}</strong></p>
                <p class="small mb-0">Ownership Score: <span class="badge bg-${res.ownershipScore >= 80 ? "success" : "warning"}">${res.ownershipScore} / 100</span></p>
            </div>
            `;
        } catch (err) {
            return `<div class="alert alert-danger small">Error analyzing ownership: ${this.escapeHtml(err.message)}</div>`;
        }
    },

    async trainFromRepo(inputText) {
        if (!inputText) return "<div class='alert alert-warning small'>Please enter a question or URL for AI Training.</div>";
        try {
            const res = await API.request(`/ai/train-url`, {
                method: "POST",
                body: JSON.stringify({ prompt: inputText, url: inputText })
            });
            const auditCard = res.auditJson ? this.renderAuditSnippet(res.auditJson) : "";
            const metaBanner = `
                <div class="alert alert-success border-0 shadow-sm p-2 rounded-3 mb-2 small">
                    <strong><i class="bi bi-cpu me-1"></i>ML Training Record Saved</strong> (${this.escapeHtml(res.mode || "training")})
                    | ID: <code>${this.escapeHtml(res.knowledgeId || "")}</code>
                </div>
            `;
            const md = this.renderMarkdown(res.reply || "Training completed.", "Gemini AI Trainer", res.charCount || 0);
            return `${metaBanner}${auditCard}${md}`;
        } catch (err) {
            return `<div class="alert alert-danger small">Error training AI model: ${this.escapeHtml(err.message)}</div>`;
        }
    }
};
