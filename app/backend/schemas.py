"""Request bodies and the French messages the API answers with.

Validation lives here so a bad request is refused before any model is loaded, and so the
messages a user sees are in one place (the front end has its own file for its own strings).
"""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

MESSAGES = {
    "question_empty": "La question est vide.",
    "question_too_long": "La question est trop longue ({n} caractères, maximum {max}).",
    "conversation_unknown": "Conversation introuvable.",
    "message_unknown": "Message introuvable.",
    "article_unknown": "L'article {id} ne figure pas dans le Code général des impôts 2026.",
    "rate_limited": ("Trop de requêtes. Patientez quelques secondes avant de poser une "
                     "nouvelle question."),
    "llm_unavailable": ("Le modèle de langue n'est pas disponible : la clé d'API n'est pas "
                        "configurée côté serveur. La recherche d'articles reste utilisable."),
    "internal": "Une erreur interne est survenue. La requête n'a pas abouti.",
    "title_empty": "Le titre est vide.",
}


def message(key: str, **kwargs) -> str:
    return MESSAGES[key].format(**kwargs)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=64)
    stream: bool = True

    @field_validator("question")
    @classmethod
    def _strip(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(MESSAGES["question_empty"])
        return cleaned


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def _strip(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError(MESSAGES["title_empty"])
        return cleaned


class FeedbackRequest(BaseModel):
    message_id: str = Field(min_length=1, max_length=64)
    rating: str = Field(pattern="^(up|down)$")
    comment: str = Field(default="", max_length=4000)

    @field_validator("comment")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()
