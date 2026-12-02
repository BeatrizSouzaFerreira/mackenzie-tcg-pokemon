from datetime import date
from src.coletor import run_collection
from src.config import Settings


class FakeStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.upload_calls: int = 0

    def object_exists(self, key: str) -> bool:
        return key in self.objects

    def upload_bytes(self, key: str, data: bytes, content_type: str = "") -> None:
        self.objects[key] = data
        self.upload_calls += 1


def _fake_settings() -> Settings:
    return Settings(
        s3_endpoint="https://fake-lake.local",
        s3_access_key="fake-user",
        s3_secret_key="fake-pass",
        s3_region="us-east-1",
        s3_bucket="tcg",
        group_id=24073,
    )


def test_coletor_idempotente_nao_sobrescreve_no_mesmo_dia(monkeypatch):
    fake_storage = FakeStorage()
    http_calls: list[str] = []

    def fake_fetch(url: str, headers: dict[str, str], timeout: int = 30) -> bytes:
        http_calls.append(url)
        return b'{"results": []}'

    monkeypatch.setattr("src.coletor.fetch_bytes", fake_fetch)
    monkeypatch.setattr("src.coletor.time.sleep", lambda _: None)

    ref = date(2026, 12, 2)
    res1 = run_collection(_fake_settings(), fake_storage, ref)
    assert all(status == "written" for status in res1.values())
    assert fake_storage.upload_calls == 5
    assert len(http_calls) == 5

    # Segunda execução no mesmo dia: deve dar SKIP em tudo e zero novas gravações
    res2 = run_collection(_fake_settings(), fake_storage, ref)
    assert all(status == "skipped" for status in res2.values())
    assert fake_storage.upload_calls == 5
    assert len(http_calls) == 5