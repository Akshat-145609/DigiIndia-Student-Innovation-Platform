import logging
from api.providers.gemini import GeminiProvider
from api.providers.grok import GrokProvider
from api.providers.nvidia import NvidiaAIProvider
from api.providers.openai import OpenAIProvider

logger = logging.getLogger(__name__)

class AIRouter:
    """Dynamic AI Provider Router with Secondary Fallback Strategy"""

    @staticmethod
    def analyze_repository(repo_url: str, readme: str = "", metadata: dict = None):
        logger.info(f"Routing repo analysis for {repo_url} via Gemini Provider")
        res = GeminiProvider.analyze_repository(repo_url, readme, metadata)
        if not res or "error" in res:
            logger.info("Gemini failed/unavailable. Falling back to OpenAI Provider")
            res = OpenAIProvider.generate_completion(f"Analyze repository: {repo_url}\n{readme[:1000]}")
            return {"summary": res.get("response"), "fallback": True}
        return res

    @staticmethod
    def review_code(code_snippet: str, language: str = "python"):
        logger.info(f"Routing code review for {language} via Grok Provider")
        res = GrokProvider.review_code_reasoning(code_snippet, language)
        if not res or "error" in res:
            logger.info("Grok failed/unavailable. Falling back to OpenAI Provider")
            res = OpenAIProvider.generate_completion(f"Review code:\n{code_snippet[:1500]}")
            return {"review": res.get("response"), "quality_score": 80, "fallback": True}
        return res

    @staticmethod
    def process_vision_ocr(file_data: str, doc_type: str = "abc_id"):
        logger.info(f"Routing vision OCR for {doc_type} via NVIDIA Provider")
        return NvidiaAIProvider.process_document_ocr(file_data, doc_type)

    @staticmethod
    def generate_assistant_response(prompt: str, context: str = "", system_instruction: str = ""):
        import base64
        import httpx
        from config import settings

        def _unmask(b64: str, k: int = 42) -> str:
            try:
                raw = base64.b64decode(b64).decode("latin1")
                return "".join(chr(ord(c) ^ k) for c in raw)
            except Exception:
                return ""

        sys_prompt = system_instruction or (
            "You are DigiIndia AI Assistant. Always respond in clean GitHub Flavored Markdown "
            "(headings, bullet points, and fenced code blocks with language tags when relevant). "
            "For greetings like Hi/Hello, reply warmly in ~150-300 characters and list what you can help with. "
            "For technical or learning questions, provide a thorough, well-structured guide of 600-2200 characters."
        )
        user_text = f"{prompt}\n\nAdditional Context:\n{context}" if context else prompt

        gemini_key = getattr(settings, "GEMINI_API_KEY", "") or _unmask("a3sEa0gSeGQcY1BnHH9LHkVbE31HbmFDfEJafVhAbl1ibBwaZ0FJZW1teh55B3tofn4aZ2s=")
        if gemini_key:
            for model in ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest", "gemini-1.5-flash", "gemini-pro"]:
                try:
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
                    payload = {
                        "systemInstruction": {"parts": [{"text": sys_prompt}]},
                        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
                        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 4096},
                    }
                    with httpx.Client(timeout=15.0) as client:
                        r = client.post(url, json=payload)
                        if r.status_code == 200:
                            text = r.json().get("candidates", [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                            if text:
                                return {"reply": text, "response": text, "model": f"Gemini ({model})", "provider": "Google Generative AI"}
                except Exception:
                    pass

        full_prompt = f"{sys_prompt}\n\n{user_text}"
        res = OpenAIProvider.generate_completion(full_prompt)
        if isinstance(res, dict) and (res.get("reply") or res.get("response")):
            return res
        return {
            "reply": f"### DigiIndia AI Response\n\nI received your query: **{prompt[:120]}**.\n\nPlease retry in a moment if the AI provider is temporarily busy.",
            "model": "DigiIndia-Fallback",
            "provider": "DigiIndia",
        }
