import os
from pathlib import Path
from typing import Annotated

from pydantic import Field, StringConstraints, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

# client/.env regardless of the working directory. ENV_FILE overrides it (tests, deploys).
_DEFAULT_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=os.environ.get("ENV_FILE", _DEFAULT_ENV_FILE),
        extra="ignore",
    )

    # Required: the service refuses to start without them (see .env.example)
    SERVICE_KEY: Required
    OPENAI_API_KEY: Required
    GROQ_API_KEY: Required
    PINECONE_API_KEY: Required
    PINECONE_INDEX_NAME: Required
    UPSTASH_REDIS_REST_URL: Required
    UPSTASH_REDIS_REST_TOKEN: Required

    # Groq helper model (providers retire models; override in .env)
    GROQ_MODEL: str = "openai/gpt-oss-20b"
    GROQ_REASONING_EFFORT: str = "low"

    # OpenAI models. A new embedding model means re-embedding every document.
    OPENAI_CHAT_MODEL: str = "gpt-6-luna"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"
    VISION_BUDGET_USD: float = 0.50  # Estimated per-document limit for opt-in vision extraction.

    # Set NODE_ENV=production in deployments to disable API documentation.
    NODE_ENV: str = "development"

    QUERY_DEADLINE_SECONDS: float = Field(default=110.0, gt=0, lt=120)

    PORT: int = 8001
    BACKEND_URL: str = "http://localhost:8000"


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as e:
        # pydantic's own message echoes input values (secrets), so report names only
        names = ", ".join(sorted({str(err["loc"][0]) for err in e.errors()}))
        raise RuntimeError(
            f"Missing or blank required settings: {names}. "
            "Set them in client/.env (see client/.env.example)."
        ) from None


# Single instance: from config.settings import settings
settings = load_settings()
