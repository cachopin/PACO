"""Test the public installed CLI contract and honest bootstrap status."""

import json
import socket
import subprocess
import sys
from importlib.metadata import version

from typer.testing import CliRunner

from paco.cli import app

runner = CliRunner()


def test_help() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "Polynomial Algebra" in result.output


def test_version_matches_package_metadata() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.output.strip() == version("paco-engine")


def test_doctor_is_offline_and_does_not_create_workspace(tmp_path, monkeypatch) -> None:
    def reject_network(*args, **kwargs):
        raise AssertionError("Diagnostics must not access the network")

    monkeypatch.setattr(socket.socket, "connect", reject_network)
    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    status = json.loads(result.output)
    assert status["phase"] == "06.5"
    assert status["learn_available"] is True
    assert status["compute_available"] is True
    assert status["emergence_available"] is True
    assert status["identity_available"] is True
    assert status["algebra_available"] is True
    assert status["ledger_available"] is True
    assert status["engine_available"] is True
    assert status["llm_required"] is False
    assert list(tmp_path.iterdir()) == []


def test_unknown_command_fails() -> None:
    assert runner.invoke(app, ["demo"]).exit_code == 2


def test_module_entrypoint() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "paco", "doctor"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout)["status"] == "persistent-local-service"


def test_shared_example_and_attributed_learn_cli(tmp_path):
    example = runner.invoke(app, ["shared-knowledge-example"])
    assert example.exit_code == 0, example.output
    result = json.loads(example.output)
    assert result["fact_count"] == 1 and result["claim_count"] == 2
    assert result["retried_insert_count"] == 0
    assert result["historical_reproduced"]
    from paco.shared_example import fixture

    data = fixture()
    events = data["batches"]["A"]
    for event in events:
        event["writer"] = data["writers"]["A"]
        event["namespace"] = "cli-team"
    path = tmp_path / "events.json"
    path.write_text(json.dumps(events), encoding="utf-8")
    args = [
        "learn",
        str(path),
        "--database",
        str(tmp_path / "cli.duckdb"),
        "--namespace",
        "cli-team",
    ]
    for expected in (len(events), 0):
        written = runner.invoke(app, args)
        assert written.exit_code == 0, written.output
        assert json.loads(written.output)["inserted_events"] == expected


def test_identity_example_and_read_commands(tmp_path):
    result = runner.invoke(app, ["identity-example"])
    assert result.exit_code == 0, result.output
    output = json.loads(result.output)
    assert output["alias_kept_partition"]
    assert output["verified_conflict_rejected"]
    assert output["retracted_partition_restored"]
    assert output["fact_claim_evidence_unchanged"]
    assert output["projected_fact_rows"] == output["original_fact_count"] == 2
    database = str(tmp_path / "example.duckdb")
    assert runner.invoke(app, ["ledger-example", "--database", database]).exit_code == 0
    for command in ("identities", "candidates"):
        read = runner.invoke(app, [command, "--database", database])
        assert read.exit_code == 0, read.output
        assert isinstance(json.loads(read.output), dict)


def test_emergence_example_and_readonly_proposals(tmp_path):
    example = runner.invoke(app, ["emergence-example"])
    assert example.exit_code == 0, example.output
    result = json.loads(example.output)
    assert result["original_events_unchanged"] and result["facts_unchanged"]
    assert result["new_dimension_status"] == "candidate"
    path = str(tmp_path / "example.duckdb")
    assert runner.invoke(app, ["ledger-example", "--database", path]).exit_code == 0
    read = runner.invoke(app, ["emerge", "--database", path, "--valid-at", "2026-01-05T00:00:00Z"])
    assert read.exit_code == 0, read.output
    assert json.loads(read.output)["complete"]
    partial = runner.invoke(
        app,
        ["emerge", "--database", path, "--valid-at", "2026-01-05T00:00:00Z", "--max-concepts", "1"],
    )
    assert partial.exit_code == 0, partial.output
    assert not json.loads(partial.output)["complete"]
    bad = runner.invoke(app, ["emerge", "--database", path, "--valid-at", "2026-01-05"])
    assert bad.exit_code == 2


def test_packaged_ledger_example_and_read_commands(tmp_path):
    database = str(tmp_path / "example.duckdb")
    result = runner.invoke(app, ["ledger-example", "--database", database])
    assert result.exit_code == 0, result.output
    output = json.loads(result.output)
    assert output["previous_value"] == "100000.00"
    assert output["revised_value"] == "120000.00"
    assert output["aggregation_available"] is False
    again = runner.invoke(app, ["ledger-example", "--database", database])
    assert again.exit_code == 0, again.output
    assert json.loads(again.output)["inserted_events"] == 0
    result = runner.invoke(app, ["history", "--database", database])
    assert result.exit_code == 0, result.output
    assert len(json.loads(result.output)) == output["inserted_events"]
    result = runner.invoke(
        app, ["snapshot", "--database", database, "--valid-at", "2026-01-03T00:00:00Z"]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["facts"]["fact:budget"]["active_claim_ids"] == ["claim:120k"]
    bad = runner.invoke(
        app, ["snapshot", "--database", database, "--valid-at", "2026-01-03T00:00:00"]
    )
    assert bad.exit_code == 2


def test_algebra_cli_counterfactuals():
    baseline = runner.invoke(app, ["algebra-example"])
    assert baseline.exit_code == 0, baseline.output
    result = json.loads(baseline.output)
    assert result["total"] == ["120000", "200000"]
    assert result["trace"]
    removed = runner.invoke(app, ["algebra-example", "--remove-evidence", "evidence:location"])
    assert removed.exit_code == 0, removed.output
    assert json.loads(removed.output)["rows"] == {"__unknown__": ["120000", "200000"]}
    bad = runner.invoke(app, ["algebra-example", "--remove-evidence", "invented"])
    assert bad.exit_code == 2
