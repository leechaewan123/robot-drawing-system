from time import monotonic

from pymodbus.client import ModbusTcpClient


RAINBOW_IP = "192.168.100.101"
MAX_POINTS = 198
ACK_TIMEOUT = 10
DRAW_TIMEOUT = 120

SEQUENCE = 140
X_REGISTER = 141
ACK = 144
STATUS = 145
TOTAL = 146
COMMAND = 149

IDLE, SAVED, DRAWING, DONE, ERROR = 0, 2, 3, 4, 9
START, CLEAR = 3, 4


def prepare_points(strokes):
    points = []
    for stroke in strokes:
        if not stroke:
            continue
        coordinates = []
        for x, y in stroke:
            if not (0 <= x <= 150 and 0 <= y <= 150):
                raise ValueError("좌표가 150 × 150 mm 그림판 범위를 벗어났어요.")
            coordinates.append((round(x * 10), round(y * 10)))

        points.append((*coordinates[0], 0))
        points.extend((x, y, 1) for x, y in coordinates)
        points.append((*coordinates[-1], 0))

    if not 3 <= len(points) <= MAX_POINTS:
        raise ValueError(f"전송 항목이 {len(points)}개예요. 입력 범위는 3~{MAX_POINTS}개예요.")
    return points


class RainbowDrawingConnection:
    def __init__(self):
        self.client = ModbusTcpClient(RAINBOW_IP, port=502, timeout=2, retries=0)

    def connect(self):
        if not self.client.connect():
            raise ConnectionError(f"레인보우 연결 실패 · {RAINBOW_IP}:502")

    def disconnect(self):
        self.client.close()

    def read(self, address, count=1):
        result = self.client.read_holding_registers(address, count=count, device_id=1)
        if result.isError() or len(result.registers) != count:
            raise ConnectionError(f"{address}번 읽기 실패 · {result}")
        return result.registers

    def write(self, address, value):
        result = self.client.write_register(address, value, device_id=1)
        if result.isError():
            raise ConnectionError(f"{address}번 쓰기 실패 · {result}")

    def send(self, points, cancel):
        if self.read(STATUS)[0] not in (IDLE, SAVED, DONE, ERROR):
            raise RuntimeError("레인보우가 좌표를 새로 받을 수 있는 상태가 아니에요.")

        if cancel.is_set():
            raise RuntimeError("좌표 전송을 취소했어요.")
        self.write(SEQUENCE, 0)
        self.write(TOTAL, 0)
        self.write(COMMAND, CLEAR)

        deadline = monotonic() + ACK_TIMEOUT
        while True:
            ack, status = self.read(ACK, 2)
            if self.read(COMMAND)[0] == 0 and ack == 0 and status == IDLE:
                break
            self.wait(deadline, cancel, "목록 비우기 확인 시간 초과 · Make 수신 프로그램을 실행했는지 확인하세요.")

        self.write(TOTAL, len(points))
        for sequence, point in enumerate(points, start=1):
            if cancel.is_set():
                raise RuntimeError("좌표 전송을 취소했어요.")
            result = self.client.write_registers(X_REGISTER, list(point), device_id=1)
            if result.isError():
                raise ConnectionError(f"{sequence}번 좌표 쓰기 실패 · {result}")
            # 좌표와 펜 상태가 준비된 뒤에 순번을 기록한다.
            self.write(SEQUENCE, sequence)
            expected = SAVED if sequence == len(points) else IDLE
            deadline = monotonic() + ACK_TIMEOUT
            while True:
                ack, status = self.read(ACK, 2)
                if status == ERROR:
                    raise RuntimeError(f"레인보우가 {sequence}번 좌표를 거부했어요.")
                if ack == sequence and status == expected:
                    break
                self.wait(deadline, cancel, f"{sequence}번 좌표의 저장 확인 시간 초과")

    def draw(self, count, cancel):
        if cancel.is_set():
            raise RuntimeError("그리기 요청을 취소했어요.")
        if self.read(ACK, 3) != [count, SAVED, count] or self.read(COMMAND)[0] != 0:
            raise RuntimeError("레인보우에 저장된 좌표 개수가 달라졌어요.")

        self.write(COMMAND, START)
        deadline = monotonic() + DRAW_TIMEOUT
        while True:
            ack, status, total = self.read(ACK, 3)
            if ack != count or total != count or status not in (SAVED, DRAWING, DONE):
                raise RuntimeError(f"레인보우 그리기 상태를 확인하세요. 상태값 {status}")
            if status == DONE:
                return
            self.wait(deadline, cancel, "그리기 완료 응답 시간 초과", drawing=True)

    @staticmethod
    def wait(deadline, cancel, timeout_message, *, drawing=False):
        if cancel.wait(0.01):
            message = "상태 확인을 취소했어요. Make에서 로봇 상태를 확인하세요." if drawing else "좌표 전송을 취소했어요."
            raise RuntimeError(message)
        if monotonic() >= deadline:
            raise TimeoutError(timeout_message)
