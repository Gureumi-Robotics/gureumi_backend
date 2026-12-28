import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

from app.maps.service import MapNotFoundError, MapStore
from map_tools.generation import SvgGenerationSettings, generate_svg


def main() -> None:
    parser = argparse.ArgumentParser(description="원본 지도에서 map.svg를 생성합니다.")
    parser.add_argument("map_id", help="지도 폴더 이름")
    parser.add_argument(
        "--map-directory",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "maps",
        help="지도 폴더를 담는 경로",
    )
    args = parser.parse_args()
    store = MapStore(args.map_directory)
    try:
        snapshot = store.load(args.map_id)
        display = store.load_display(args.map_id, snapshot)
        if display.warning is not None:
            parser.error(display.warning.message)
        svg = generate_svg(
            snapshot.png,
            snapshot.source,
            snapshot.version,
            display.rotation_deg,
            SvgGenerationSettings(),
            base_rotation_deg=display.base_rotation_deg,
        )
    except MapNotFoundError:
        parser.error(f"지도를 찾을 수 없습니다: {args.map_id}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))

    output = store.directory / args.map_id / "map.svg"
    temporary_path = None
    try:
        with NamedTemporaryFile(dir=output.parent, delete=False) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(svg)
        temporary_path.chmod(0o644)
        temporary_path.replace(output)
    except OSError as exc:
        parser.error(str(exc))
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    print(output)


if __name__ == "__main__":
    main()
