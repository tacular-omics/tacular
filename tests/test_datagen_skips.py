"""Skip reports for the OBO builders."""

from tacular._datagen import gno, psimod, resid, unimod, xlmod


def _check_skips(tmp_path, builder, prefix, good, missing, expected, extra=""):
    path = tmp_path / builder.OBO_NAME
    path.write_text(
        "data-version: test\ndate: test date\n\n"
        f"[Term]\nid: {prefix}:1\nname: kept\n{good}\n\n"
        f"[Term]\nid: {prefix}:2\nname: empty\n{missing}\n\n"
        f"[Term]\nid: {prefix}:3\nname: old\nis_obsolete: true\n\n"
        f"{extra}"
    )
    version, infos, skipped = builder.build_with_skips(path)
    assert version == ("test date" if builder is unimod else "test")
    assert [info.name for info in infos] == ["kept"]
    assert list(skipped.items()) == list(expected.items())
    assert len(infos) + sum(skipped.values()) == 3 + extra.count("[Term]")
    assert builder.build(path) == (version, infos)


def test_psimod_skip_counts(tmp_path):
    _check_skips(
        tmp_path,
        psimod,
        "MOD",
        'xref: DiffMono: "1.0"',
        'xref: DiffMono: "none"\nxref: MassMono: "155.045667"',
        {"obsolete": 1, "with no mass difference": 1},
    )


def test_resid_skip_counts(tmp_path):
    _check_skips(
        tmp_path,
        resid,
        "MOD",
        'def: "first" [RESID:AA0001]\nxref: DiffMono: "1.0"',
        'def: "second" [RESID:AA0002]',
        {"obsolete": 1, "with no mass difference": 1},
    )


def test_resid_missing_and_duplicate_ids(tmp_path):
    path = tmp_path / resid.OBO_NAME
    path.write_text(
        '[Term]\nid: MOD:1\nname: first\ndef: "x" [RESID:AA0001, RESID:AA0002]\nxref: DiffMono: "1.0"\n\n'
        '[Term]\nid: MOD:2\nname: second\ndef: "y" [RESID:AA0001]\nxref: DiffMono: "2.0"\n\n'
        "[Term]\nid: MOD:3\nname: third\n"
    )
    _, infos, skipped = resid.build_with_skips(path)
    assert [info.id for info in infos] == ["AA0002"]
    assert list(skipped.items()) == [("with no RESID ID", 1), ("with duplicate RESID IDs", 1)]


def test_unimod_skip_counts(tmp_path):
    _check_skips(
        tmp_path,
        unimod,
        "UNIMOD",
        'xref: delta_mono_mass "1.0"',
        "",
        {"obsolete": 1, "root node": 1, "with no formula and no mass": 1},
        "[Term]\nid: UNIMOD:0\nname: unimod root node\n",
    )


def test_xlmod_skip_counts(tmp_path):
    _check_skips(
        tmp_path,
        xlmod,
        "XLMOD",
        'property_value: monoIsotopicMass: "1.0" xsd:double',
        "",
        {"obsolete": 1, "with no formula and no mass": 1},
    )


def test_gno_skip_counts(tmp_path):
    _check_skips(
        tmp_path,
        gno,
        "GNO",
        'property_value: GNO:00000202 "Hex(2)" xsd:string',
        "",
        {"obsolete": 1, "with no formula and no mass": 1},
    )
