"""Tests for the `tacular` CLI (src/tacular/update.py, __main__.py)."""

import logging
import subprocess
import sys
from pathlib import Path

import pytest

from tacular import TacularError, _cache
from tacular import update as update_mod

REPO = Path(__file__).resolve().parent.parent
OBO_DIR = REPO / "data_gen" / "data"


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    """Every test in this file gets its own empty cache dir."""
    monkeypatch.setenv(_cache.ENV_DATA_DIR, str(tmp_path))
    monkeypatch.delenv(_cache.ENV_DISABLE, raising=False)
    return tmp_path


@pytest.fixture(autouse=True)
def restore_root_logger():
    # Every test in this file calls main(), which calls _configure_logging() ->
    # logging.basicConfig(force=True) -- that replaces the root logger's handlers
    # process-wide (including pytest's own caplog handler). Restore afterwards so
    # other test files in this session aren't affected by test ordering.
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


@pytest.mark.parametrize(
    "verbosity,expected_level",
    [(0, 30), (1, 20), (2, 10), (3, 10)],  # WARNING, INFO, DEBUG, DEBUG (caps at -vv)
)
def test_configure_logging_maps_verbosity_to_level(verbosity, expected_level):
    update_mod._configure_logging(verbosity)
    assert logging.getLogger().getEffectiveLevel() == expected_level


def test_cli_requires_a_subcommand():
    with pytest.raises(SystemExit):
        update_mod.main([])


def test_cli_where_prints_cache_dir(capsys):
    rc = update_mod.main(["where"])
    assert rc == 0
    assert str(_cache.cache_dir()) in capsys.readouterr().out


def test_cli_status_runs_with_no_cache(capsys):
    rc = update_mod.main(["status"])
    assert rc == 0
    out = capsys.readouterr().out
    for name in update_mod._ONTOLOGIES:
        assert name in out
    assert "cache enabled" in out


def test_cli_status_reports_disabled_cache(monkeypatch, capsys):
    monkeypatch.setenv(_cache.ENV_DISABLE, "1")
    rc = update_mod.main(["status"])
    assert rc == 0
    assert "cache DISABLED" in capsys.readouterr().out


def test_cli_status_reports_cached_entries(tmp_path, capsys):
    from tacular.unimod.dclass import UnimodInfo

    info = UnimodInfo("1", "Test", "C", 12.0, 12.01, {"C": 1})
    _cache.save("unimodifications.json", "unimodifications", [info], "v1")
    rc = update_mod.main(["status"])
    assert rc == 0
    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if line.startswith("unimod")]
    assert lines and lines[0].split()[1] == "yes"


def test_cli_clear_with_nothing_cached(capsys):
    rc = update_mod.main(["clear"])
    assert rc == 0
    assert "no cached data to remove" in capsys.readouterr().out


def test_cli_clear_removes_cache(tmp_path, capsys):
    from tacular.unimod.dclass import UnimodInfo

    info = UnimodInfo("1", "Test", "C", 12.0, 12.01, {"C": 1})
    path = _cache.save("unimodifications.json", "unimodifications", [info], "v1")
    assert path.is_file()

    rc = update_mod.main(["clear"])
    assert rc == 0
    assert "removed cached data" in capsys.readouterr().out
    assert not path.is_file()


def test_cli_clear_removes_downloaded_sources(capsys):
    obo = _cache.obo_dir()
    obo.mkdir(parents=True)
    (obo / "UNIMOD.obo").write_text("stale")

    rc = update_mod.main(["clear"])
    assert rc == 0
    assert "removed downloaded sources" in capsys.readouterr().out
    assert not obo.exists()


def test_update_always_redownloads_sources(monkeypatch, capsys):
    obo = _cache.obo_dir()
    obo.mkdir(parents=True)
    stale = obo / "UNIMOD.obo"
    stale.write_text("stale")
    fresh = 'date: fresh\n\n[Term]\nid: UNIMOD:1\nname: Fresh\nxref: delta_composition "C(1)"\n'
    downloads = []

    def fake_download(url, dest):
        downloads.append(url)
        dest.write_text(fresh)

    monkeypatch.setattr(update_mod, "_download", fake_download)
    assert update_mod.update(["unimod"]) == ["unimod"]
    assert downloads == [update_mod._OBO_SOURCES["unimod"][0]]
    assert stale.read_text() == fresh


def test_cli_update_rejects_unknown_ontology(capsys):
    rc = update_mod.main(["update", "not-a-real-ontology"])
    assert rc == 1
    assert "unknown ontologies" in capsys.readouterr().err


def test_cli_update_offline_missing_obo_errors(tmp_path, capsys):
    rc = update_mod.main(["update", "unimod", "--offline", str(tmp_path)])
    assert rc == 1
    assert "not found" in capsys.readouterr().err


def test_cli_update_malformed_source_is_a_one_line_error(tmp_path, capsys):
    # A term with no id makes the builder raise a ValueError, which update() wraps in
    # TacularError: the CLI must still exit 1 with one line, not a traceback.
    (tmp_path / "UNIMOD.obo").write_text("format-version: 1.2\n\n[Term]\nname: no id here\n")
    rc = update_mod.main(["update", "unimod", "--offline", str(tmp_path)])
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith("error: TacularError: could not parse unimod source")
    assert "hint:" not in err  # the offline hint is only for failed downloads


def test_update_wraps_parse_errors_in_tacular_error(tmp_path):
    (tmp_path / "UNIMOD.obo").write_text("format-version: 1.2\n\n[Term]\nname: no id here\n")
    with pytest.raises(TacularError, match="could not parse unimod") as info:
        update_mod.update(["unimod"], offline=tmp_path)
    assert type(info.value.__cause__) is ValueError


def test_cli_update_download_failure_hints_offline_mode(monkeypatch, capsys):
    def failing_download(url, dest):
        raise OSError("connection timed out")

    monkeypatch.setattr(update_mod, "_download", failing_download)
    rc = update_mod.main(["update", "unimod"])
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith("error: OSError: connection timed out")
    assert "tacular update --offline $(tacular where)/obo" in err


def test_cli_update_offline_success(capsys):
    if not (OBO_DIR / "UNIMOD.obo").is_file():
        pytest.skip("developer OBO sources not available")
    rc = update_mod.main(["update", "unimod", "--offline", str(OBO_DIR)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "done: refreshed ['unimod']" in out


def test_update_function_rejects_unknown_ontology():
    with pytest.raises(TacularError, match="unknown ontologies"):
        update_mod.update(["not-a-real-ontology"])


def test_update_prints_mass_mismatch_note(tmp_path, capsys):
    obo_dir = tmp_path / "obo"
    obo_dir.mkdir()
    (obo_dir / "UNIMOD.obo").write_text(
        'date: test\n\n[Term]\nid: UNIMOD:1\nname: Bad\nxref: delta_composition "C(1)"\nxref: delta_mono_mass "999.0"\n'
    )
    update_mod.update(["unimod"], offline=obo_dir)
    out = capsys.readouterr().out
    assert "internally inconsistent in the source" in out
    assert "Bad" in out


def test_cli_update_all_ontologies_warns_about_large_download(monkeypatch, capsys):
    # Don't actually hit the network/129MB GNOme download in a unit test: stub update()
    # and just verify the CLI's up-front warning and argument wiring.
    calls = []
    monkeypatch.setattr(update_mod, "update", lambda names, offline: calls.append((names, offline)) or [])

    rc = update_mod.main(["update"])
    assert rc == 0
    assert calls == [(None, None)]
    assert "large download" in capsys.readouterr().out


def test_mass_mismatches_flags_disagreement():
    from tacular.unimod.dclass import UnimodInfo

    consistent = UnimodInfo("1", "Acetyl", "C2H2O", 42.010565, 42.0367, {"C": 2, "H": 2, "O": 1})
    inconsistent = UnimodInfo("2", "Bad", "C1", 999.0, 999.0, {"C": 1})
    no_comp = UnimodInfo("3", "NoComp", None, 5.0, 5.0, None)
    no_mass = UnimodInfo("4", "NoMass", "C1", None, None, {"C": 1})

    mismatches = update_mod._mass_mismatches([consistent, inconsistent, no_comp, no_mass])
    ids = [m[0] for m in mismatches]
    assert ids == ["2"]
    _id, name, delta = mismatches[0]
    assert name == "Bad"
    assert delta == pytest.approx(999.0 - 12.0, abs=1e-6)


def test_mass_mismatches_skips_unknown_element_symbol():
    from tacular.unimod.dclass import UnimodInfo

    unknown_elem = UnimodInfo("1", "Bad", "Xx", 5.0, 5.0, {"Xx": 1})
    assert update_mod._mass_mismatches([unknown_elem]) == []


def test_download_writes_file_atomically(tmp_path, monkeypatch):
    import io

    class _FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    timeouts = []

    def fake_urlopen(req, timeout):
        timeouts.append(timeout)
        return _FakeResponse(b"fake obo contents")

    monkeypatch.setattr(update_mod.urllib.request, "urlopen", fake_urlopen)

    dest = tmp_path / "Fake.obo"
    update_mod._download("https://example.invalid/fake.obo", dest)

    assert dest.is_file()
    assert dest.read_bytes() == b"fake obo contents"
    assert not dest.with_suffix(dest.suffix + ".part").exists()
    assert timeouts == [60]


def test_download_failure_removes_part_file(tmp_path, monkeypatch):
    class _BrokenResponse:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, *args):
            raise TimeoutError("read timed out")

    monkeypatch.setattr(update_mod.urllib.request, "urlopen", lambda req, timeout: _BrokenResponse())

    dest = tmp_path / "Fake.obo"
    with pytest.raises(TimeoutError):
        update_mod._download("https://example.invalid/fake.obo", dest)
    assert not dest.exists()
    assert not dest.with_suffix(dest.suffix + ".part").exists()


def test_module_cli_subprocess_smoke(isolated_cache):
    # One real subprocess invocation as an end-to-end smoke test of the console entrypoint wiring.
    result = subprocess.run(
        [sys.executable, "-m", "tacular", "where"],
        capture_output=True,
        text=True,
        cwd=REPO,
        env={**__import__("os").environ, _cache.ENV_DATA_DIR: str(isolated_cache)},
    )
    assert result.returncode == 0
    assert str(isolated_cache) in result.stdout


def test_main_module_runs_in_process(isolated_cache, monkeypatch, capsys):
    # Run __main__.py in-process (via runpy) so coverage attributes it correctly,
    # unlike the subprocess smoke test above.
    import runpy

    monkeypatch.setattr(sys, "argv", ["tacular", "where"])
    with pytest.raises(SystemExit) as exc_info:
        runpy.run_module("tacular.__main__", run_name="__main__")
    assert exc_info.value.code == 0
    assert str(isolated_cache) in capsys.readouterr().out


_PTM_STANZA = "ID   {name}\nAC   PTM-{n:04d}\nFT   {ft}\nTG   Serine.\nCF   {cf}\n//\n"
_PTM_STANZA_NO_AC = "ID   {name}\nFT   MOD_RES\nTG   Serine.\nCF   H O3 P\n//\n"
_PTM_STANZA_NO_FORMULA = "ID   {name}\nAC   PTM-{n:04d}\nFT   MOD_RES\nTG   Serine.\n//\n"


def _write_ptmlist(path, stanzas):
    path.write_text("Release: 2099_01 of 01-Jan-2099\n//\n" + "".join(stanzas))


def test_update_reports_skipped_uniprot_ptm_records(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    _write_ptmlist(
        src / "ptmlist.txt",
        [
            _PTM_STANZA.format(name="Phospho", n=1, ft="MOD_RES", cf="H O3 P"),
            _PTM_STANZA.format(name="Link", n=2, ft="CROSSLNK", cf="H O3 P"),
        ],
    )
    update_mod.update(["uniprot_ptm"], offline=src)
    out = capsys.readouterr().out
    assert "note: skipped 1 uniprot_ptm source record (1 crosslink); 1 kept" in out
    assert "uniprot_ptm: 1 entries" in out


def test_update_prints_no_skip_note_when_nothing_skipped(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    _write_ptmlist(src / "ptmlist.txt", [_PTM_STANZA.format(name="Phospho", n=1, ft="MOD_RES", cf="H O3 P")])
    update_mod.update(["uniprot_ptm"], offline=src)
    assert "skipped" not in capsys.readouterr().out


def test_update_counts_a_stanza_with_no_ac(tmp_path, capsys):
    """A stanza without an AC line is dropped, and counted under its own reason."""
    src = tmp_path / "src"
    src.mkdir()
    _write_ptmlist(
        src / "ptmlist.txt",
        [
            _PTM_STANZA.format(name="Phospho", n=1, ft="MOD_RES", cf="H O3 P"),
            _PTM_STANZA_NO_AC.format(name="Nameless"),
        ],
    )
    update_mod.update(["uniprot_ptm"], offline=src)
    out = capsys.readouterr().out
    assert "note: skipped 1 uniprot_ptm source record (1 no ID or AC); 1 kept" in out


def test_skip_reasons_are_reported_in_a_fixed_order(tmp_path, capsys):
    """The reasons read in SKIP_REASONS order, not in the order the file happens to use."""
    from tacular._datagen import uniprot_ptm

    src = tmp_path / "src"
    src.mkdir()
    _write_ptmlist(
        src / "ptmlist.txt",
        [
            _PTM_STANZA.format(name="Phospho", n=1, ft="MOD_RES", cf="H O3 P"),
            _PTM_STANZA_NO_FORMULA.format(name="Massless", n=2),
            _PTM_STANZA_NO_AC.format(name="Nameless"),
            _PTM_STANZA.format(name="Link", n=3, ft="CROSSLNK", cf="H O3 P"),
        ],
    )
    _version, infos, skipped = uniprot_ptm.build_with_skips(src / "ptmlist.txt")
    assert len(infos) == 1
    assert list(skipped) == list(uniprot_ptm.SKIP_REASONS)
    update_mod.update(["uniprot_ptm"], offline=src)
    assert (
        "note: skipped 3 uniprot_ptm source records (1 crosslink, 1 no ID or AC, 1 with no formula and no mass); 1 kept"
    ) in capsys.readouterr().out


def test_bundled_ptmlist_skip_counts():
    from tacular._datagen import uniprot_ptm

    _version, infos, skipped = uniprot_ptm.build_with_skips(OBO_DIR / "ptmlist.txt")
    assert len(infos) == 440
    assert skipped == {"crosslink": 159, "with no formula and no mass": 151}
    assert uniprot_ptm.build(OBO_DIR / "ptmlist.txt")[1] == infos


def test_update_reports_skipped_psimod_records(capsys):
    update_mod.update(["psimod"], offline=OBO_DIR)
    out = capsys.readouterr().out
    assert "note: skipped 509 psimod source records (145 obsolete, 364 with no mass difference); 1607 kept" in out
    assert "psimod: 1607 entries" in out
