import pytest

from music_queue import Playlist
from track_info import Track


def test_undo_multiple_edits():
    a, b, c = Track("A"), Track("B"), Track("C")
    queue = Playlist([a, b])
    queue.add(c)
    queue.move(2, 0)
    queue.remove(1)
    assert queue.undo() is True
    assert queue.tracks() == [c, a, b]
    assert queue.undo() is True
    assert queue.tracks() == [a, b, c]
    assert queue.undo() is True
    assert queue.tracks() == [a, b]
    assert queue.undo() is False
    assert queue.tracks() == [a, b]


def test_duplicate_track_positions_survive_undo():
    a, b = Track("A"), Track("B")
    queue = Playlist([a, b, a])
    queue.remove(2)
    assert queue.undo() is True
    assert queue.tracks() == [a, b, a]


def test_failed_edits_and_no_op_move_do_not_count():
    queue = Playlist([])
    queue.add(Track("A"))
    with pytest.raises(IndexError):
        queue.move(0, 2)
    with pytest.raises(IndexError):
        queue.remove(1)
    queue.move(0, 0)
    assert queue.undo() is True
    assert queue.tracks() == []
    assert queue.undo() is False


def test_new_branch_and_separate_queues():
    one, two = Playlist([]), Playlist([])
    one.add(Track("Intro"))
    one.add(Track("A"))
    two.add(Track("B"))
    assert one.undo() is True
    one.add(Track("C"))
    assert two.tracks() == [Track("B")]
    assert two.undo() is True
    assert two.tracks() == []
    assert one.tracks() == [Track("Intro"), Track("C")]
    assert one.undo() is True
    assert one.tracks() == [Track("Intro")]
    assert one.undo() is True
    assert one.tracks() == []
    assert one.undo() is False
