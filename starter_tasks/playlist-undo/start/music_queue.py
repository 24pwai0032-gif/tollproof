from track_info import Track


class Playlist:
    def __init__(self, tracks: list[Track]):
        self._tracks = tracks.copy()

    def tracks(self) -> list[Track]:
        return self._tracks.copy()

    def _check(self, index: int) -> None:
        if not 0 <= index < len(self._tracks):
            raise IndexError(index)

    def add(self, track: Track) -> None:
        self._tracks.append(track)

    def remove(self, index: int) -> Track:
        self._check(index)
        return self._tracks.pop(index)

    def move(self, start: int, end: int) -> None:
        self._check(start)
        self._check(end)
        track = self._tracks.pop(start)
        self._tracks.insert(end, track)
