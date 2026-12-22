from docu.accents import AccentRestorer, is_unaccented

CORPUS = [
    "Thời gian thử việc tối đa là 60 ngày đối với công việc cần trình độ cao đẳng",
    "Người lao động được nghỉ hằng năm 12 ngày làm việc hưởng nguyên lương",
    "Hợp đồng lao động xác định thời hạn được ký tối đa bao nhiêu tháng",
    "Thời gian thử việc do hai bên thỏa thuận",
]


def restorer(texts=CORPUS):
    r = AccentRestorer()
    r.add_texts(texts)
    return r


def test_is_unaccented():
    assert is_unaccented("thoi gian thu viec")
    assert is_unaccented("What is the probation period?")
    assert not is_unaccented("thời gian thử việc")
    assert not is_unaccented("thoi gian thử viec")  # one accented word: trust the user
    assert not is_unaccented("12 345 ?!")  # no letters
    assert not is_unaccented("")


def test_restores_diacritics_from_corpus_forms():
    r = restorer()
    assert r.restore("thoi gian thu viec toi da") == "thời gian thử việc tối đa"
    assert r.restore("hop dong lao dong xac dinh thoi han") == (
        "hợp đồng lao động xác định thời hạn"
    )


def test_context_disambiguates_with_bigrams():
    r = AccentRestorer()
    r.add_texts(
        ["bao nhiêu tháng", "bao nhiêu ngày", "bao nhiêu tiền", "bạo lực gia đình"]
    )
    assert r.restore("bao nhieu thang") == "bao nhiêu tháng"
    assert r.restore("bao luc") == "bạo lực"  # "bao" is rarer than "bạo" before "lực"


def test_trusts_accented_tokens_and_keeps_unknown_ones():
    r = restorer()
    assert r.restore("thời gian thu viec") == "thời gian thử việc"
    assert r.restore("xyzzy thu viec") == "xyzzy thử việc"
    assert r.restore("12 ngay") == "12 ngày"


def test_empty_corpus_and_query_are_noops():
    assert AccentRestorer().restore("thoi gian") == "thoi gian"
    assert restorer().restore("") == ""
    assert restorer().restore("???") == "???"


def test_incremental_counts_shift_the_choice_and_bigrams_are_bounded():
    r = AccentRestorer(max_bigrams=5)
    r.add_texts(["ca phê sáng"] * 3)
    assert r.restore("ca phe") == "ca phê"
    r.add_texts([f"từ{i} từ{i + 1} từ{i + 2}" for i in range(50)])  # forces pruning
    assert len(r._bi) <= 100
    assert r.restore("ca phe") == "ca phê"  # frequent pairs survive the pruning


def test_unigram_weight_trades_bigram_context_for_word_frequency():
    from docu.accents import AccentRestorer

    texts = ["thủ tục"] * 3 + ["thử việc"] * 30  # 'thử' is far more frequent than 'thủ'
    low = AccentRestorer(unigram_weight=0.0)
    high = AccentRestorer(unigram_weight=3.0)
    for restorer in (low, high):
        restorer.add_texts(texts)
    # With no unigram weight only the bigram context decides: "thu tuc" -> "thủ tục".
    assert low.restore("thu tuc") == "thủ tục"
    # A heavy frequency prior can override a rare bigram; the default sits between.
    assert AccentRestorer().unigram_weight == 1.5
    assert high.restore("thu viec") == "thử việc"
