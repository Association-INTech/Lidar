from rplidar import RPLidar
import time
from typing import List, Generator, Any, Tuple

import numpy as np


class LidarController:
    """Encapsulates RPLidar setup and a 360-element distance buffer.

    Usage:
        lidar = LidarController(device='/dev/ttyUSB0', baudrate=256000)
        print(lidar.get_info())
        for scan in lidar.iter_scans():
            # lidar.tableau_lidar_mm is kept up-to-date
            tableau = lidar.get_tableau()
            # ... process tableau ...
        lidar.stop()
    """

    def __init__(self, device: str = "/dev/ttyUSB0", baudrate: int = 115200, lidar_range: int = 12000):
        self.device = device
        self.baudrate = baudrate
        self.lidar_range = lidar_range

        # 360-degree buffer (index 0..359)
        self.tableau_lidar_mm: List[int] = [0] * 360

        # create and initialize the RPLidar object
        self.lidar = RPLidar(self.device, baudrate=self.baudrate)
        # Attempt to disconnect first to clear any stale connection
        try:
            self.lidar.disconnect()
        except Exception:
            # ignore if already disconnected
            pass

        time.sleep(0.1)
        self.lidar.connect()
        # start motor
        try:
            self.lidar.start_motor()
        except Exception:
            # some setups auto-start; ignore errors
            pass
        time.sleep(0.2)

    def __enter__(self) -> "LidarController":
        return self

    def __exit__(self, exc_type, exc, tb):
        self.stop()

    def get_info(self) -> Any:
        """Return RPLidar device info (passes through to underlying object)."""
        return self.lidar.get_info()

    def stop(self) -> None:
        """Safely stop lidar motor and disconnect device."""
        try:
            self.lidar.stop_motor()
        except Exception:
            pass
        try:
            self.lidar.stop()
        except Exception:
            pass
        try:
            self.lidar.disconnect()
        except Exception:
            pass

    def update_tableau_from_scan(self, scan: List[Tuple[int, float, int]]) -> None:
        """Update internal `tableau_lidar_mm` buffer from a single scan.

        Expects `scan` as returned by `rplidar.iter_scans()` where each
        element is (quality, angle, distance).
        """
        for point in scan:
            # unpack defensively
            try:
                _, angle, distance = point
            except Exception:
                continue
            # map angle to index used in original code: index = min(359, max(0, 359 - int(angle)))
            try:
                angle_idx = min(359, max(0, 359 - int(angle)))
            except Exception:
                continue
            self.tableau_lidar_mm[angle_idx] = distance

    def iter_scans(self, max_buf_meas: int = 500, min_len: int = 5) -> Generator[List[Tuple[int, float, int]], None, None]:
        """Generator that yields raw scans and keeps `tableau_lidar_mm` updated.

        This wraps the underlying `rplidar.RPLidar.iter_scans()` call. The
        installed `rplidar` package expects `max_buf_meas` and `min_len`
        parameters (older/newer versions may differ), so we expose those
        here rather than `scan_type`.

        Yields the raw `scan` (list of (quality, angle, distance) tuples) for
        each iteration so caller can also access the scan when needed.
        """
        for scan in self.lidar.iter_scans(max_buf_meas=max_buf_meas, min_len=min_len):
            self.update_tableau_from_scan(scan)
            yield scan

    def get_tableau(self) -> List[int]:
        """Return the raw 360-element distance buffer in millimetres."""
        return self.tableau_lidar_mm

    def get_normalized_window(self, left_start: int = 0, left_end: int = 100, right_start: int = 260, right_end: int = 359) -> np.ndarray:
        """Return concatenated normalized lidar window like original code.

        The returned numpy array is dtype float64 with values divided by
        `lidar_range` (useful for ML inputs).
        """
        left = self.tableau_lidar_mm[left_start:left_end + 1]
        right = self.tableau_lidar_mm[right_start:right_end + 1]
        data = np.concatenate((np.array(left, dtype="float64"), np.array(right, dtype="float64")), axis=None)
        return data / float(self.lidar_range)


if __name__ == "__main__":
    # small smoke test when run standalone (requires RPLidar hardware)
    try:
        lidar = LidarController()
        print(lidar.get_info())
        count = 0
        for scan in lidar.iter_scans():
            count += 1
            if count % 10 == 0:
                print("Sample tableau slice:", lidar.get_tableau()[0:10])
            if count > 20:
                break
    finally:
        lidar.stop()

