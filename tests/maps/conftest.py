import pytest
import yaml
from PIL import Image


@pytest.fixture
def map_files(tmp_path):
    directory = tmp_path / "room"
    directory.mkdir()
    image = Image.new("L", (3, 2))
    image.putdata([0, 205, 254, 255, 13, 100])
    image.save(directory / "room.pgm")
    source = {
        "image": "room.pgm",
        "resolution": 0.05,
        "origin": [-0.5, -3.5, 0.2],
        "negate": 0,
        "occupied_thresh": 0.65,
        "free_thresh": 0.25,
    }
    (directory / "map.yaml").write_text(yaml.safe_dump(source))
    return tmp_path, source
