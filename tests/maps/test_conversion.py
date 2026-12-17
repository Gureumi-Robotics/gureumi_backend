import io

from PIL import Image

from app.maps.service import MapStore


def test_png_conversion_preserves_grayscale_values(map_files):
    snapshot = MapStore(map_files[0]).load("room")
    with Image.open(io.BytesIO(snapshot.png)) as image:
        assert image.format == "PNG"
        assert image.size == (snapshot.width, snapshot.height) == (3, 2)
        assert list(image.tobytes()) == [0, 205, 254, 255, 13, 100]
