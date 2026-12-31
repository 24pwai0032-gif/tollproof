from track_info import Track


class Playlist:
    def __init__(self, tracks: list[Track]):
        self._tracks = tracks.copy()
        self._history: list[list[Track]] = []

    def undo(self) -> bool:
        if not self._history:
            return False
        self._tracks = self._history.pop()
        return True

    def tracks(self) -> list[Track]:
        return self._tracks.copy()

    def _check(self, index: int) -> None:
        if not 0 <= index < len(self._tracks):
            raise IndexError(index)

    def add(self, track: Track) -> None:
        self._history.append(self.tracks())
        self._tracks.append(track)

    def remove(self, index: int) -> Track:
        self._check(index)
        self._history.append(self.tracks())
        return self._tracks.pop(index)

    def move(self, start: int, end: int) -> None:
        self._check(start)
        self._check(end)
        if start == end:
            return
        self._history.append(self.tracks())
        track = self._tracks.pop(start)
        self._tracks.insert(end, track)
