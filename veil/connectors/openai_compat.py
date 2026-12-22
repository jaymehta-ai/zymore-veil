"""Unified multimodal vision connectors for Gemini, OpenAI, OpenRouter, and Ollama."""

from __future__ import annotations

from typing import Any

import httpx

from ..win32.screen import ScreenShot
from .base import SYSTEM_PROMPT, AgentTurn, ProviderStatus, build_meet_prompt, build_system_prompt, parse_agent_turn


class OpenAICompatConnector:
    """Supports Gemini REST, OpenAI Chat Completions, OpenRouter, and local Ollama vision models."""

    def __init__(
        self,
        provider: str,
        api_key: str = "",
        model: str = "",
        ollama_url: str = "http://127.0.0.1:11434",
        low_token: bool = True,
        agent_name: str = "Veil",
        effort: str = "medium",
        speech_mode: str = "all",
    ) -> None:
        self.id = provider
        self.api_key = api_key
        self.model = model
        self.ollama_url = ollama_url.rstrip("/")
        self.low_token = low_token
        self.agent_name = agent_name
        self.effort = (effort or "medium").lower().strip()
        self.speech_mode = (speech_mode or "all").lower().strip()
        self._http: httpx.Client | None = None

    def _client(self, timeout: float = 45.0) -> httpx.Client:
        if self._http is None or self._http.is_closed:
            # Local Ollama bypasses system proxies; cloud endpoints respect normal env.
            self._http = httpx.Client(timeout=timeout, trust_env=(self.id != "ollama"))
        return self._http

    def close(self) -> None:
        if self._http is not None and not self._http.is_closed:
            try:
                self._http.close()
            except Exception:
                pass
        self._http = None

    @property
    def name(self) -> str:
        return {
            "gemini": "Google Gemini API",
            "openai": "OpenAI API",
            "openrouter": "OpenRouter",
            "ollama": "Ollama (Local Vision)",
        }.get(self.id, self.id.title())

    def status(self) -> ProviderStatus:
        if self.id == "ollama":
            try:
                with httpx.Client(timeout=1.5) as client:
                    res = client.get(f"{self.ollama_url}/api/tags")
                if res.status_code == 200:
                    models = [m.get("name", "") for m in (res.json().get("models") or [])]
                    return ProviderStatus(
                        id=self.id,
                        name=self.name,
                        available=True,
                        detail=f"Running ({len(models)} local models)",
                    )
            except Exception:
                pass
            return ProviderStatus(
                id=self.id,
                name=self.name,
                available=False,
                detail=f"Ollama not reachable at {self.ollama_url}",
            )

        if self.api_key.strip():
            return ProviderStatus(id=self.id, name=self.name, available=True, detail="API key configured")
        return ProviderStatus(id=self.id, name=self.name, available=False, detail="API key not set")

    def answer_meet(self, transcript: str, recent_notes: list[str] | None = None) -> str:
        """Fast text-only Meet / Mock Interview answer using MEET_AGENT.md (no image overhead)."""
        sys_prompt = build_meet_prompt(self.agent_name)
        notes_ctx = "\n".join(f"- {n}" for n in (recent_notes or [])[-5:])
        user_text = (
            (f"Recent meeting audio:\n{notes_ctx}\n\n" if notes_ctx else "")
            + f"Latest speaker prompt:\n{transcript}\n\nRespond quickly using **Answer:**, **Explanation:**, and **Key Tip:**."
        )
        if self.id == "gemini":
            if not self.api_key:
                raise RuntimeError("GEMINI_API_KEY is not configured.")
            model = self.model or "gemini-2.5-flash"
            payload = {
                "system_instruction": {"parts": [{"text": sys_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_text}]}],
                "generationConfig": {"thinkingConfig": {"thinkingBudget": 0}},
            }
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            resp = self._client(25.0).post(url, headers={"x-goog-api-key": self.api_key}, json=payload)
            resp.raise_for_status()
            cands = resp.json().get("candidates") or []
            parts = cands[0].get("content", {}).get("parts", []) if cands else []
            return "".join(p.get("text", "") for p in parts).strip()

        if self.id == "ollama":
            model = self.model or "qwen2.5vl:7b"
            payload = {
                "model": model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_text},
                ],
            }
            resp = self._client(45.0).post(f"{self.ollama_url}/api/chat", json=payload)
            resp.raise_for_status()
            return str((resp.json().get("message") or {}).get("content") or "").strip()

        if not self.api_key:
            raise RuntimeError(f"API key for {self.name} is not configured.")
        url = (
            "https://openrouter.ai/api/v1/chat/completions"
            if self.id == "openrouter"
            else "https://api.openai.com/v1/chat/completions"
        )
        model = self.model or ("openai/gpt-4.1-mini" if self.id == "openrouter" else "gpt-4.1-mini")
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_text},
            ],
        }
        resp = self._client(25.0).post(url, headers={"Authorization": f"Bearer {self.api_key}"}, json=payload)
        resp.raise_for_status()
        return str(((resp.json().get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()

    def plan_step(
        self,
        prompt: str,
        screenshot: ScreenShot,
        controls_text: str,
        history: list[dict[str, str]],
    ) -> AgentTurn:
        if self.id == "gemini":
            return self._call_gemini(prompt, screenshot, controls_text, history)
        if self.id == "ollama":
            return self._call_ollama(prompt, screenshot, controls_text, history)
        return self._call_openai_style(prompt, screenshot, controls_text, history)

    def _build_user_text(self, prompt: str, controls_text: str, history: list[dict[str, str]]) -> str:
        parts = []
        if history:
            hist_slice = history[-6:] if self.low_token else history[-20:]
            recent = "\n".join(f"{m['role']}: {m['content']}" for m in hist_slice)
            parts.append(f"Recent history:\n{recent}")
        parts.append(controls_text)
        parts.append(f"User request: {prompt}")
        return "\n\n".join(parts)

    def _call_gemini(
        self,
        prompt: str,
        screenshot: ScreenShot,
        controls_text: str,
        history: list[dict[str, str]],
    ) -> AgentTurn:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        model = self.model or "gemini-2.5-flash"
        user_text = self._build_user_text(prompt, controls_text, history)
        sys_prompt = build_system_prompt(compact=self.low_token, agent_name=self.agent_name, speech_mode=self.speech_mode)
        budget_map = {"low": 0, "medium": 1024, "high": 4096, "extra_high": 8192, "xhigh": 8192}
        gen_cfg: dict[str, Any] = {"responseMimeType": "application/json"}
        if "2.5" in model:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": budget_map.get(self.effort, 1024)}
        user_parts: list[dict[str, Any]] = [{"text": user_text}]
        # Only attach image bytes when a real screenshot was captured (never send empty base64).
        if screenshot is not None and screenshot.jpeg_base64:
            user_parts.append({"inline_data": {"mime_type": "image/jpeg", "data": screenshot.jpeg_base64}})
        payload = {
            "system_instruction": {"parts": [{"text": sys_prompt}]},
            "contents": [{"role": "user", "parts": user_parts}],
            "generationConfig": gen_cfg,
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        resp = self._client(45.0).post(url, headers={"x-goog-api-key": self.api_key}, json=payload)
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return AgentTurn(reply="No response returned from Gemini.", done=True)
        parts = candidates[0].get("content", {}).get("parts", [])
        raw = "".join(p.get("text", "") for p in parts)
        return parse_agent_turn(raw)

    def _call_openai_style(
        self,
        prompt: str,
        screenshot: ScreenShot,
        controls_text: str,
        history: list[dict[str, str]],
    ) -> AgentTurn:
        if not self.api_key:
            raise RuntimeError(f"API key for {self.name} is not configured.")
        if self.id == "openrouter":
            url = "https://openrouter.ai/api/v1/chat/completions"
            model = self.model or "openai/gpt-4.1-mini"
        else:
            url = "https://api.openai.com/v1/chat/completions"
            model = self.model or "gpt-4.1-mini"

        user_text = self._build_user_text(prompt, controls_text, history)
        sys_prompt = build_system_prompt(compact=self.low_token, agent_name=self.agent_name, speech_mode=self.speech_mode)
        user_content: Any = user_text
        if screenshot is not None and screenshot.jpeg_base64:
            user_content = [
                {"type": "text", "text": user_text},
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{screenshot.jpeg_base64}"},
                },
            ]
        payload: dict[str, Any] = {
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        resp = self._client(45.0).post(
            url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        msg = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        return parse_agent_turn(str(msg))

    def _call_ollama(
        self,
        prompt: str,
        screenshot: ScreenShot,
        controls_text: str,
        history: list[dict[str, str]],
    ) -> AgentTurn:
        model = self.model or "qwen2.5vl:7b"
        user_text = self._build_user_text(prompt, controls_text, history)
        sys_prompt = build_system_prompt(compact=self.low_token, agent_name=self.agent_name, speech_mode=self.speech_mode)
        user_msg: dict[str, Any] = {"role": "user", "content": user_text}
        if screenshot is not None and screenshot.jpeg_base64:
            user_msg["images"] = [screenshot.jpeg_base64]
        payload = {
            "model": model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": sys_prompt},
                user_msg,
            ],
        }
        resp = self._client(90.0).post(f"{self.ollama_url}/api/chat", json=payload)
        resp.raise_for_status()
        data = resp.json()
        raw = (data.get("message") or {}).get("content") or ""
        return parse_agent_turn(str(raw))
