from abc import ABC, abstractmethod

from pydantic import BaseModel


class LLMError(Exception):
    pass


class BaseLLMProvider(ABC):
    model: str

    @abstractmethod
    def generate_structured(self, prompt: str, schema: type[BaseModel],
                            file: tuple[bytes, str] | None = None) -> BaseModel:
        ...