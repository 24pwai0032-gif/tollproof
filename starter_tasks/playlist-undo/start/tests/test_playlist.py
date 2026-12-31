import pytest

from music_queue import Playlist
from track_info import Track


def test_append_and_remove():
    one, two = Track("North"), Track("South")
    queue = Playlist([one])
    queue.add(two)
    assert queue.remove(0) == one
    assert queue.tracks() == [two]


def test_move_uses_final_index():
    a, b, c = Track("A"), Track("B"), Track("C")
    queue = Playlist([a, b, c])
    queue.move(0, 2)
    assert queue.tracks() == [b, c, a]


def test_negative_index_is_invalid():
    queue = Playlist([Track("A")])
    with pytest.raises(IndexError):
        queue.remove(-1)
    assert queue.tracks() == [Track("A")]


def test_returns_copy_of_tracks():
    queue = Playlist([Track("A")])
    queue.tracks().clear()
    assert queue.tracks() == [Track("A")]
