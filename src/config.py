import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    s3_endpoint: str
    s3_access_key: str
    s3_secret_key: str
    s3_region: str
    s3_bucket: str
    group_id: int = 24073
    collection_sigla: str = "JTG"
    collection_name: str = "SV09: Journey Together"
    collection_release_date: str = "2025-03-28"
    responsavel: str = "Beatriz de Souza Ferreira"
    user_agent: str = "colecao-jtg-beatriz/1.0"


def load_settings() -> Settings:
    missing = [
        var
        for var in ("S3_ENDPOINT", "S3_ACCESS_KEY", "S3_SECRET_KEY", "S3_BUCKET")
        if not os.getenv(var)
    ]
    if missing:
        raise RuntimeError(
            f"Variáveis obrigatórias ausentes no ambiente/.env: {', '.join(missing)}"
        )

    return Settings(
        s3_endpoint=os.environ["S3_ENDPOINT"],
        s3_access_key=os.environ["S3_ACCESS_KEY"],
        s3_secret_key=os.environ["S3_SECRET_KEY"],
        s3_region=os.getenv("S3_REGION", "us-east-1"),
        s3_bucket=os.environ["S3_BUCKET"],
    )