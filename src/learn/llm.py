"""Streaming chat backends: local Ollama or the Google Gemini API."""

from __future__ import annotations

import os
from collections.abc import Iterator

from . import prompts

DEFAULT_MODELS = {
    "ollama": "gemma4:latest",
    "gemini": "gemini-2.5-flash",
}


class LLMError(RuntimeError):
    pass


class OllamaBackend:
    name = "ollama"

    def __init__(self) -> None:
        import ollama

        self._ollama = ollama

    def check(self, model: str) -> None:
        try:
            available = [m.model for m in self._ollama.list().models]
        except Exception as exc:
            raise LLMError(
                f"Cannot reach the Ollama server ({exc}). Is `ollama serve` running?"
            ) from exc
        if not any(name == model or name.split(":")[0] == model for name in available):
            raise LLMError(
                f"Model '{model}' not found. Available: {', '.join(available) or 'none'}. "
                f"Pull it with:  ollama pull {model}"
            )

    def stream(self, model: str, messages: list[dict[str, str]]) -> Iterator[str]:
        try:
            for chunk in self._ollama.chat(model, messages=messages, stream=True):
                yield chunk.message.content or ""
        except Exception as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc


class GeminiBackend:
    name = "gemini"

    def __init__(self) -> None:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise LLMError(
                "The google-genai package is not installed. Install it with:\n"
                '  pip install -e ".[gemini]"   (or: pip install google-genai)'
            ) from exc
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if not api_key:
            raise LLMError(
                "No API key found. Get one at https://aistudio.google.com/apikey "
                "and export it:  export GEMINI_API_KEY=..."
            )
        self._types = types
        self.client = genai.Client(api_key=api_key)

    def check(self, model: str) -> None:
        try:
            self.client.models.get(model=model)
        except Exception as exc:
            raise LLMError(
                f"Cannot use Gemini model '{model}': {exc}"
            ) from exc

    def stream(self, model: str, messages: list[dict[str, str]]) -> Iterator[str]:
        types = self._types
        system = next(
            (m["content"] for m in messages if m["role"] == "system"), None
        )
        contents = [
            types.Content(
                role="user" if m["role"] == "user" else "model",
                parts=[types.Part(text=m["content"])],
            )
            for m in messages
            if m["role"] != "system"
        ]
        try:
            stream = self.client.models.generate_content_stream(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(system_instruction=system),
            )
            for chunk in stream:
                if chunk.text:
                    yield chunk.text
        except Exception as exc:
            raise LLMError(f"Gemini request failed: {exc}") from exc


def make_backend(provider: str):
    if provider == "ollama":
        return OllamaBackend()
    if provider == "gemini":
        return GeminiBackend()
    raise LLMError(f"Unknown provider '{provider}'")


class Conversation:
    """One passage and its follow-up questions, sharing model context."""

    def __init__(self, backend, model: str, mode: str, topic: str | None) -> None:
        self.backend = backend
        self.model = model
        self.messages: list[dict[str, str]] = [
            {"role": "system", "content": prompts.system_prompt(mode, topic)}
        ]

    def ask(self, content: str) -> Iterator[str]:
        """Send a user message and yield response chunks as they stream in."""
        self.messages.append({"role": "user", "content": content})
        reply = ""
        try:
            for piece in self.backend.stream(self.model, self.messages):
                reply += piece
                yield piece
        finally:
            if reply:
                self.messages.append({"role": "assistant", "content": reply})

    def explain(self, passage: str) -> Iterator[str]:
        return self.ask(prompts.passage_message(passage))
