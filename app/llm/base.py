from __future__ import annotations

from abc import ABC, abstractmethod

from app.domain.models import LLMRequest, LLMResponse


class ProviderError(RuntimeError):
    pass


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def generate(self, model: str, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError
