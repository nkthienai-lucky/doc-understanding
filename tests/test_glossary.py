import json
from pathlib import Path

from docu.glossary import DATA, MAX_QUERIES, expand_query, load_glossary

GLOSSARY = [
    (("cầm sổ", "gửi sổ bảo hiểm làm tin"), ("cầm cố sổ bảo hiểm xã hội",)),
    (("làm muối",), ("nghề làm muối",)),
    (("nghỉ ốm",), ("chế độ ốm đau",)),
]


def test_matches_everyday_phrases_case_and_space_insensitively():
    assert expand_query("Tôi  đem CẦM SỔ bảo hiểm để vay được không?", GLOSSARY) == [
        "cầm cố sổ bảo hiểm xã hội"
    ]
    assert expand_query("thời gian thử việc", GLOSSARY) == []


def test_longest_match_first_and_capped_and_deduplicated():
    q = "nghỉ ốm và làm muối ở ruộng, gửi sổ bảo hiểm làm tin, cầm sổ"
    out = expand_query(q, GLOSSARY)
    assert out[0] == "cầm cố sổ bảo hiểm xã hội"  # the longest matching phrase
    assert len(out) == 3 and len(out) <= MAX_QUERIES
    many = [((f"cụm số {i}",), (f"pháp lý {i}",)) for i in range(9)]
    assert (
        len(expand_query(" ".join(f"cụm số {i}" for i in range(9)), many))
        == MAX_QUERIES
    )


def test_shipped_glossary_loads_and_is_well_formed():
    entries = json.loads(Path(DATA).read_text(encoding="utf-8"))
    assert len(entries) >= 200
    for e in entries:
        assert e["law"] in {"BLLD", "BHXH"} and e["lay"] and e["legal"]
        assert all(len(p.split()) >= 2 for p in e["lay"])
    assert len(load_glossary()) >= 200


def test_keep_filter_drops_generic_phrases_and_empty_entries():
    glossary = [
        (("nghỉ ốm",), ("lương hưu", "chế độ ốm đau")),
        (("làm muối",), ("lương hưu",)),
    ]
    keep = lambda phrase: phrase != "lương hưu"
    assert expand_query("nghỉ ốm và làm muối", glossary, keep) == ["chế độ ốm đau"]
