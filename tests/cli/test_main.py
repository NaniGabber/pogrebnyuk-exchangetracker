from pathlib import Path

import httpx
import pytest

from exchangetracker import cli
from exchangetracker.cli import main
from exchangetracker.services.pipeline import PipelineStats
from exchangetracker.services.ports import Source
from exchangetracker.sources.api import ApiSource


def test_missing_file_exits_with_code_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing = tmp_path / "missing.jsonl"

    monkeypatch.setattr(
        "sys.argv",
        ["exchangetracker", str(missing)],
    )

    with pytest.raises(SystemExit) as exc:
        main()

    assert exc.value.code == 1


def test_missing_sources_exits_with_code_1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("sys.argv", ["exchangetracker"])
    monkeypatch.delenv("API_BASE_URL", raising=False)

    with pytest.raises(SystemExit) as exc:
        main()

    assert exc.value.code == 1


def test_api_url_is_used_as_a_source(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class Client(httpx.Client):
        def __init__(self) -> None:
            super().__init__(base_url="https://rates.example.test")
            self.closed_by_cli = False

        def close(self) -> None:
            self.closed_by_cli = True
            super().close()

    client = Client()
    captured: dict[str, object] = {}

    def make_client(base_url: str, token: str) -> httpx.Client:
        captured["base_url"] = base_url
        captured["token"] = token
        return client

    def run_with_storage(
        sources: list[Source],
        database_url: str,
    ) -> PipelineStats:
        captured["sources"] = sources
        return PipelineStats()

    monkeypatch.setattr(cli, "make_client", make_client)
    monkeypatch.setattr(cli, "run_with_storage", run_with_storage)
    monkeypatch.setattr(
        "sys.argv",
        ["exchangetracker", "--api-url", "https://rates.example.test"],
    )

    cli.main()

    assert captured["base_url"] == "https://rates.example.test"
    sources = captured["sources"]
    assert isinstance(sources, list)
    assert len(sources) == 1
    assert isinstance(sources[0], ApiSource)
    assert sources[0].name == "api"
    assert client.closed_by_cli
    assert "Written to database: 0" in capsys.readouterr().out
