"""
src/capture/elgato.py

Elgato 4K S frame capture. Phase 2.

Will wrap OpenCV's VideoCapture. Kept as a stub in Phase 1 so the module
structure is visible to Claude Code, but not implemented yet.

Design (Phase 2):
    class ElgatoCapture:
        def __init__(self, device_index: int, width: int, height: int) -> None: ...
        def grab(self) -> np.ndarray: ...   # returns BGR frame
        def close(self) -> None: ...

Why a class and not a function: VideoCapture holds device state that must be
opened once and closed cleanly. Wrapping in a class makes the lifetime explicit.
"""

# TODO: implement in Phase 2
