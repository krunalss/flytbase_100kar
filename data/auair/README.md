# Real drone footage

Three minutes from the AU-AIR dataset by Ilker Bozcan and Erdal Kayacan ("AU-AIR: A Multi-modal
Unmanned Aerial Vehicle Dataset for Low Altitude Traffic Surveillance", ICRA 2020,
https://bozcani.github.io/auairdataset). **For non-commercial use only.** The website names the CC BY
license, and the dataset's own files name CC BY-NC-SA 2.0 and CC BY-NC 2.0, so the stricter terms are
followed here.

| File | What it is | Made by |
| --- | --- | --- |
| `frames/` | Pictures 2265 to 3225 of recording `frame_20190829091111_x`, one a second, made smaller | AU-AIR |
| `telemetry.csv` | The drone's position, height and direction for each picture | AU-AIR |
| `detections.csv` | Who and what is in each picture, and where on the map | `scripts/prepare_footage.py` |
| `frames.csv` | One sentence for each picture | `scripts/prepare_footage.py` |
| `map.webp` | The property from above, stitched from the pictures | `scripts/stitch_map.py` |
