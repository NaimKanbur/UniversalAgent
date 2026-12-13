# UniversalAgent Kernel Router
# Gemini Öncelikli Akıllı Merdiven (ComplexityRouter), Token Kota Takibi (QuotaTracker) ve Gerçek REST API Yönlendirici

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional


def load_env(env_path: Optional[Path] = None) -> None:
    """Proje kök dizinindeki .env dosyasını harici paket kullanmadan okuyup os.environ içine yükler."""
    if env_path is None:
        current = Path(__file__).resolve().parent
        for parent in [current, current.parent]:
            candidate = parent / ".env"
            if candidate.exists():
                env_path = candidate
                break
        if env_path is None:
            env_path = Path(".env")

    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    if key and key not in os.environ:
                        os.environ[key] = val
        except Exception:
            pass


# Modül yüklendiğinde .env dosyasını otomatik yükle
load_env()


class QuotaTracker:
    """Sağlayıcı ve model bazlı token ile istek kotasını takip eder, limit aşımını önler."""

    def __init__(self, max_context_tokens: int = 3500, daily_token_limit: int = 1_000_000):
        self.max_context_tokens = max_context_tokens
        self.daily_token_limit = daily_token_limit
        self.usage: Dict[str, Dict[str, int]] = {}
        self.exhausted_models: set = set()

    def estimate_tokens(self, text: str) -> int:
        if not text:
            return 0
        return max(1, len(text) // 4)

    def record_usage(self, provider: str, model_id: str, input_tokens: int, output_tokens: int) -> None:
        key = f"{provider}:{model_id}"
        if key not in self.usage:
            self.usage[key] = {"requests": 0, "input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        self.usage[key]["requests"] += 1
        self.usage[key]["input_tokens"] += input_tokens
        self.usage[key]["output_tokens"] += output_tokens
        self.usage[key]["total_tokens"] += input_tokens + output_tokens

    def mark_exhausted(self, provider: str, model_id: str) -> None:
        self.exhausted_models.add(f"{provider}:{model_id}")

    def is_available(self, provider: str, model_id: str) -> bool:
        return f"{provider}:{model_id}" not in self.exhausted_models

    def check_quota(self, estimated_tokens: int = 0) -> bool:
        """Günlük token kotasının aşılıp aşılmadığını denetler."""
        return (self.total_tokens_used + estimated_tokens) < self.daily_token_limit

    def reset(self) -> None:
        self.usage.clear()
        self.exhausted_models.clear()

    @property
    def total_tokens_used(self) -> int:
        return sum(v["total_tokens"] for v in self.usage.values())

    def get_summary(self) -> Dict[str, Any]:
        total_tokens = self.total_tokens_used
        total_requests = sum(v["requests"] for v in self.usage.values())
        return {
            "total_tokens": total_tokens,
            "total_requests": total_requests,
            "by_model": self.usage,
            "exhausted": sorted(list(self.exhausted_models)),
        }


# Global kota takipçisi
quota_tracker = QuotaTracker()


class ComplexityRouter:
    """Görev zorluğunu algılayıp Gemini Pro -> Gemini Flash/Lite -> Groq -> Ollama merdivenini kurar."""

    HARD_KEYWORDS = (
        "plan", "mimari", "architect", "debug", "hata", "refactor",
        "android", "gradle", "kotlin", "contract", "sözleşme", "tasarla"
    )

    def detect_tier(self, capability: str, prompt: str) -> str:
        text = f"{capability} {prompt}".lower()
        if any(k in capability.lower() for k in ("reasoning", "manager", "complex", "plan")):
            return "high"
        if len(prompt) > 450 or any(kw in text for kw in self.HARD_KEYWORDS):
            return "high"
        if any(k in capability.lower() for k in ("cheap", "fast", "lite")):
            return "lite"
        return "standard"

    def build_ladder(self, tier: str) -> List[Dict[str, str]]:
        if tier == "high":
            return [
                {"provider": "gemini", "model_id": "gemini-2.5-pro", "tier_label": "Yönetici Gemini Pro"},
                {"provider": "gemini", "model_id": "gemini-2.5-flash", "tier_label": "Hızlı Gemini Flash"},
                {"provider": "gemini", "model_id": "gemini-3.5-flash-lite", "tier_label": "Ekonomik Gemini Lite"},
                {"provider": "groq", "model_id": "llama-3.3-70b-versatile", "tier_label": "Groq İşçi 70B"},
                {"provider": "ollama", "model_id": "qwen2.5-coder:7b", "tier_label": "Yerel Ollama"},
            ]
        if tier == "standard":
            return [
                {"provider": "gemini", "model_id": "gemini-2.5-flash", "tier_label": "Hızlı Gemini Flash"},
                {"provider": "gemini", "model_id": "gemini-3.5-flash-lite", "tier_label": "Ekonomik Gemini Lite"},
                {"provider": "groq", "model_id": "llama-3.3-70b-versatile", "tier_label": "Groq İşçi 70B"},
                {"provider": "ollama", "model_id": "qwen2.5-coder:7b", "tier_label": "Yerel Ollama"},
            ]
        return [
            {"provider": "gemini", "model_id": "gemini-3.5-flash-lite", "tier_label": "Ekonomik Gemini Lite"},
            {"provider": "groq", "model_id": "llama-3.1-8b-instant", "tier_label": "Groq Hızlı 8B"},
            {"provider": "ollama", "model_id": "qwen2.5-coder:7b", "tier_label": "Yerel Ollama"},
        ]


class ModelRouter:
    def __init__(self, config_path: Optional[Path] = None):
        if config_path is None:
            current = Path(__file__).resolve().parent
            for parent in [current, current.parent]:
                candidate = parent / "providers.yaml"
                if candidate.exists():
                    config_path = candidate
                    break
            if config_path is None:
                config_path = Path("providers.yaml")

        self.config_path = config_path
        self.config = self._load_config()
        self.complexity = ComplexityRouter()
        self.quota = quota_tracker
        self.active_tier_label = "Hazır (Gemini Öncelikli)"

    def _load_config(self) -> Dict[str, Any]:
        providers = [
            {"name": "gemini-manager", "capabilities": ["reasoning", "complex", "manager"], "provider": "gemini", "model_id": "gemini-2.5-pro"},
            {"name": "gemini-worker", "capabilities": ["code", "fast"], "provider": "gemini", "model_id": "gemini-2.5-flash"},
            {"name": "gemini-lite", "capabilities": ["cheap", "lite"], "provider": "gemini", "model_id": "gemini-3.5-flash-lite"},
            {"name": "groq-fallback", "capabilities": ["code", "fast", "fallback"], "provider": "groq", "model_id": "llama-3.3-70b-versatile"},
        ]
        if self.config_path.exists():
            try:
                text = self.config_path.read_text(encoding="utf-8", errors="ignore")
                try:
                    import yaml
                    data = yaml.safe_load(text)
                    if data and "providers" in data:
                        return data
                except ImportError:
                    pass
            except Exception:
                pass
        return {"providers": providers, "routing_rules": {"default_capability": "code"}}

    def get_provider_statuses(self) -> Dict[str, Dict[str, Any]]:
        """Gemini, Groq ve Ollama sağlayıcılarının durumunu anahtarları sızdırmadan döndürür."""
        groq_key = os.environ.get("GROQ_API_KEY", "")
        gemini_key = os.environ.get("GEMINI_API_KEY", "")
        ollama_host = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

        groq_configured = bool(groq_key and not groq_key.startswith("gsk_your"))
        gemini_configured = bool(gemini_key and not gemini_key.startswith("AIzaSy_your"))
        ollama_configured = bool(ollama_host)

        return {
            "Gemini": {
                "name": "Google Gemini (Yönetici & Merdiven)",
                "configured": gemini_configured,
                "mode": "active" if gemini_configured else "mock",
            },
            "Groq": {
                "name": "Groq (Llama 3.3 Yedek İşçi)",
                "configured": groq_configured,
                "mode": "active" if groq_configured else "mock",
            },
            "Ollama": {
                "name": "Ollama (Yerel LLM)",
                "configured": ollama_configured,
                "mode": "local" if ollama_configured else "mock",
            },
        }

    def get_model_for_capability(self, capability: str) -> Dict[str, Any]:
        tier = self.complexity.detect_tier(capability, "")
        ladder = self.complexity.build_ladder(tier)
        statuses = self.get_provider_statuses()
        for step in ladder:
            prov = step["provider"]
            mid = step["model_id"]
            if not self.quota.is_available(prov, mid):
                continue
            if prov == "gemini" and statuses["Gemini"]["configured"]:
                return {**step, "name": mid, "capabilities": [capability, "reasoning", "complex", "code", "fast", "cheap"]}
            if prov == "groq" and statuses["Groq"]["configured"]:
                return {**step, "name": mid, "capabilities": [capability, "reasoning", "complex", "code", "fast", "cheap"]}
        caps = [capability, "reasoning", "complex", "code", "fast", "cheap"]
        return {"name": "mock-claude-3-5-sonnet", "provider": "mock", "model_id": "mock-claude-3-5-sonnet", "capabilities": caps}

    def _call_gemini_api(self, model_id: str, prompt: str, system_prompt: str = "") -> str:
        api_key = os.environ.get("GEMINI_API_KEY", "")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={api_key}"
        full_prompt = f"{system_prompt}\n\n{prompt}".strip() if system_prompt else prompt
        payload = {
            "contents": [{"parts": [{"text": full_prompt}]}],
            "generationConfig": {"temperature": 0.2},
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    return parts[0].get("text", "")
        raise RuntimeError("Gemini boş yanıt döndürdü.")

    def _call_groq_api(self, model_id: str, prompt: str, system_prompt: str = "") -> str:
        api_key = os.environ.get("GROQ_API_KEY", "")
        url = "https://api.groq.com/openai/v1/chat/completions"
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})
        payload = {"model": model_id, "messages": messages, "temperature": 0.2}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "UniversalAgent/3.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices", [])
            if choices:
                return choices[0].get("message", {}).get("content", "")
        raise RuntimeError("Groq boş yanıt döndürdü.")

    def call_model(self, capability: str, prompt: str, system_prompt: str = "") -> str:
        tier = self.complexity.detect_tier(capability, prompt)
        ladder = self.complexity.build_ladder(tier)
        statuses = self.get_provider_statuses()
        in_tokens = self.quota.estimate_tokens(f"{system_prompt}\n{prompt}")

        for step in ladder:
            prov = step["provider"]
            mid = step["model_id"]
            label = step["tier_label"]

            if not self.quota.is_available(prov, mid):
                continue

            try:
                if prov == "gemini" and statuses["Gemini"]["configured"]:
                    result = self._call_gemini_api(mid, prompt, system_prompt)
                    self.active_tier_label = label
                    self.quota.record_usage(prov, mid, in_tokens, self.quota.estimate_tokens(result))
                    return result

                if prov == "groq" and statuses["Groq"]["configured"]:
                    result = self._call_groq_api(mid, prompt, system_prompt)
                    self.active_tier_label = label
                    self.quota.record_usage(prov, mid, in_tokens, self.quota.estimate_tokens(result))
                    return result

            except urllib.error.HTTPError as e:
                if e.code in (400, 404, 429, 503):
                    self.quota.mark_exhausted(prov, mid)
                    continue
            except Exception:
                continue

        # Tüm gerçek sağlayıcılar anahtarsız veya kotası doluysa güvenli simülasyon
        self.active_tier_label = "Simülasyon / Fallback"
        mock_out = "[Simulated Code/Fast (mock-claude-3-5-sonnet)]: Executed."
        self.quota.record_usage("mock", "mock-claude-3-5-sonnet", in_tokens, self.quota.estimate_tokens(mock_out))
        return mock_out