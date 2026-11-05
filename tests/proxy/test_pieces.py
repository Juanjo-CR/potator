from potator.proxy.pieces import Piece, piece_id, pieces_of_turn, split_into_paragraphs


def test_short_text_is_one_piece_without_part_idx():
    pieces = pieces_of_turn(3, "hello world", 1600)
    assert pieces == [Piece(turn_idx=3, part_idx=None, text="hello world")]
    assert piece_id(pieces[0]) == "t3"


def test_empty_or_whitespace_turn_yields_no_pieces():
    assert pieces_of_turn(0, "", 1600) == []
    assert pieces_of_turn(0, "  \n\n ", 1600) == []


def test_long_text_splits_on_paragraphs():
    paras = ["a" * 500, "b" * 500, "c" * 500, "d" * 500]
    text = "\n\n".join(paras)
    pieces = pieces_of_turn(7, text, 1600)
    assert [p.text for p in pieces] == paras
    assert [p.part_idx for p in pieces] == [0, 1, 2, 3]
    assert piece_id(pieces[2]) == "t7.2"


def test_single_newline_text_falls_back_to_lines():
    lines = ["x" * 700, "y" * 700, "z" * 700]
    pieces = split_into_paragraphs("\n".join(lines), 1600)
    assert pieces == lines


def test_oversized_paragraph_falls_back_to_words_and_respects_limit():
    text = " ".join(["word"] * 1000)  # one huge paragraph, ~5000 chars
    chunks = split_into_paragraphs(text, 1600)
    assert len(chunks) > 1
    assert all(len(c) <= 1600 for c in chunks)
    assert " ".join(chunks).split(" ") == text.split(" ")  # no words lost


def test_text_at_exact_limit_is_not_split():
    assert split_into_paragraphs("a" * 1600, 1600) == ["a" * 1600]
