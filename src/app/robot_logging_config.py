import logging
from datetime import date
from pathlib import Path

ROBOT_LOG_DIR = Path(__file__).resolve().parents[2] / "robot_communication_logs"

robot_logger = logging.getLogger("gureumi.robot")
robot_logger.setLevel(logging.INFO)


# 호기 날짜별 로그 파일 경로 생성
def get_robot_log_path(robot_id: int, log_date: date) -> Path:
    return ROBOT_LOG_DIR / str(robot_id) / f"{log_date.isoformat()}.log"


def append_robot_log(robot_id: int, log_date: date, message: str) -> None:
    path = get_robot_log_path(robot_id, log_date)

    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as f:
        f.write(message + "\n")


class RobotLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        robot_id = getattr(record, "robot_id", None)
        if type(robot_id) is not int:
            return
        log_date = date.fromtimestamp(record.created)

        try:
            append_robot_log(robot_id, log_date, self.format(record))
        except OSError:
            self.handleError(record)


handler = RobotLogHandler()
handler.setFormatter(logging.Formatter("[%(asctime)s] %(message)s", datefmt="%H:%M:%S"))
robot_logger.addHandler(handler)
