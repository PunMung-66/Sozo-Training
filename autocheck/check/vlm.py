"""Ask a vision-language model (Qwen2.5-VL) one yes/no question about one image.

Backends:
    ollama  Qwen running in a local Ollama server (`ollama serve`, `ollama pull qwen2.5vl:7b`)
    fake    rule-based answers for unit tests (no model, no GPU)
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Callable

PROMPT = (
    "Look at the furniture in this picture and answer the question "
    "with only one word: yes or no.\nQuestion: {question}"
)


@dataclass
class Answer:
    value: bool | None      # True = yes, False = no, None = the model said something else
    raw: str                # the model's exact reply, kept for checking


def parse_answer(raw: str) -> bool | None:
    text = raw.strip().lower().lstrip("*\"' ").rstrip(".!")
    if text.startswith("yes"):
        return True
    if text.startswith("no"):
        return False
    return None


class VLM:
    name = "base"

    def ask(self, image, question: str) -> Answer:  # image: PIL.Image
        raise NotImplementedError


class OllamaVLM(VLM):
    name = "ollama"

    def __init__(self, model: str, host: str = "http://localhost:11434", temperature: float = 0):
        try:
            import ollama
        except ImportError as exc:
            raise SystemExit("The 'ollama' package is missing: pip install -r autocheck/requirements.txt") from exc
        self.model = model
        self.temperature = temperature
        self.client = ollama.Client(host=host)
        self._check_model(host)

    def _check_model(self, host: str) -> None:
        try:
            listed = self.client.list()
        except Exception as exc:  # connection refused, timeout, ...
            raise SystemExit(f"Cannot reach Ollama at {host}. Is it running? Start it with: ollama serve\n({exc})")
        models = listed.get("models", []) if isinstance(listed, dict) else getattr(listed, "models", [])
        names = set()
        for m in models:
            for key in ("model", "name"):
                value = m.get(key) if isinstance(m, dict) else getattr(m, key, None)
                if value:
                    names.add(value)
        if names and self.model not in names and f"{self.model}:latest" not in names:
            raise SystemExit(
                f"Model '{self.model}' is not in Ollama. Installed: {', '.join(sorted(names))}\n"
                f"Pull it with: ollama pull {self.model}  (or set dsg.model in autocheck/configs/base.yaml)"
            )

    def ask(self, image, question: str) -> Answer:
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        resp = self.client.chat(
            model=self.model,
            messages=[{"role": "user", "content": PROMPT.format(question=question), "images": [buf.getvalue()]}],
            options={"temperature": self.temperature},
        )
        raw = resp["message"]["content"]
        return Answer(parse_answer(raw), raw)


class FakeVLM(VLM):
    """Answers from a function (image, question) -> 'yes'/'no'/other text. Counts calls."""

    name = "fake"

    def __init__(self, rule: Callable[[object, str], str] | None = None):
        self.rule = rule or (lambda image, question: "yes")
        self.calls: list[str] = []

    def ask(self, image, question: str) -> Answer:
        self.calls.append(question)
        raw = self.rule(image, question)
        return Answer(parse_answer(raw), raw)


def make_vlm(dsg_cfg: dict) -> VLM:
    backend = dsg_cfg.get("backend", "ollama")
    if backend == "ollama":
        return OllamaVLM(dsg_cfg["model"], dsg_cfg.get("ollama_host", "http://localhost:11434"),
                         dsg_cfg.get("temperature", 0))
    if backend == "fake":
        return FakeVLM()
    raise SystemExit(f"Unknown dsg.backend '{backend}' (use: ollama, fake)")
