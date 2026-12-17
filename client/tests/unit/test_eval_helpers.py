"""N1 (refusal detector) and gap 6 (line-ending-proof data hash) from the Day 3 audit."""
from eval.score import data_sha256, is_refusal


def test_refusal_phrase_at_start():
    assert is_refusal("I could not find that in your notes.")


def test_refusal_phrase_past_250_chars():
    assert is_refusal("x" * 300 + " I could not find this in your notes.")


def test_partial_refusal_with_other_words_between():
    assert is_refusal("I could not find a specific example in your notes, but in general ...")


def test_notes_do_not_specify():
    assert is_refusal("The notes do not specify the value.")


def test_normal_answer_is_not_a_refusal():
    assert not is_refusal("A transformer uses self-attention to weigh tokens.")
    assert not is_refusal("")
    assert not is_refusal(None)


def test_hash_ignores_line_endings(tmp_path):
    lf = tmp_path / "lf.json"
    crlf = tmp_path / "crlf.json"
    lf.write_bytes(b'{\n  "a": 1\n}\n')
    crlf.write_bytes(b'{\r\n  "a": 1\r\n}\r\n')
    assert data_sha256(lf) == data_sha256(crlf)


def test_hash_changes_with_content(tmp_path):
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    a.write_bytes(b"one\n")
    b.write_bytes(b"two\n")
    assert data_sha256(a) != data_sha256(b)
