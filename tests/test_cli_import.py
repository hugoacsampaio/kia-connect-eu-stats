from kia_connect_eu_stats import cli


def test_import_keeps_existing_log(tmp_path, capsys):
    old = tmp_path / "old"
    (old / "logs").mkdir(parents=True)
    (old / "history").mkdir()
    (old / "logs" / "kia-stats.log").write_text("old line\n")
    (old / "history" / "daily.json").write_text("{}")
    data = tmp_path / "data"
    # main() starts its own log file before import runs
    assert cli.main(["import", str(old), "--data-dir", str(data)]) == 0
    assert (data / "history" / "daily.json").exists()
    assert (data / "logs" / "kia-stats.imported.log").read_text() == "old line\n"
    assert "kia-stats.imported.log" in capsys.readouterr().out


def test_second_import_copies_nothing(tmp_path, capsys):
    old = tmp_path / "old"
    (old / "logs").mkdir(parents=True)
    (old / "history").mkdir()
    (old / "logs" / "kia-stats.log").write_text("old line\n")
    (old / "history" / "daily.json").write_text("{}")
    data = tmp_path / "data"
    cli.main(["import", str(old), "--data-dir", str(data)])
    capsys.readouterr()
    cli.main(["import", str(old), "--data-dir", str(data)])
    assert "nothing new" in capsys.readouterr().out
    assert not (data / "history" / "daily.imported.json").exists()
