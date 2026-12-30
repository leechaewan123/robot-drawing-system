import math
import time

from pymodbus.client import ModbusTcpClient


DART_IP = "192.168.100.100"
DART_PORT = 502
TIMEOUT_SECONDS = 3
DART_DEVICE_ID = 255
ACK_TIMEOUT_SECONDS = 10
DRAW_TIMEOUT_SECONDS = 120

# Task Writer의 개수 기반 수신 규칙과 함께 사용한다.
DRAW_WORKSPACE_MM = 150.0
DRAW_MAX_POINTS = 3000  # 펜 올림/내림 항목도 포함
DRAW_MAX_COORDINATE = 1500  # 150mm를 10배 한 전송값


# DART 수신 코드에서도 같은 주소를 사용한다.
DRAW_SEQUENCE_REG = 140  # Python 기록: 좌표 순번, 0=새 데이터 없음
DRAW_X_REG = 141         # Python 기록: 종이 기준 X, 0.1mm 단위
DRAW_Y_REG = 142         # Python 기록: 종이 기준 Y, 0.1mm 단위
DRAW_PEN_REG = 143       # Python 기록: 0=펜 올림, 1=펜 내림
DRAW_ACK_REG = 144       # DART 기록: 저장을 완료한 좌표 순번
DRAW_STATUS_REG = 145    # DART 기록: 0=대기/좌표 수집, 2=전체 저장, 3=그리는 중, 4=완료, 9=오류
DRAW_TOTAL_REG = 146     # Python 기록: 이번 그림의 전체 전송 좌표 수
DRAW_COMMAND_REG = 149   # PC: 3=그리기, 4=비우기. 1/2는 사용하지 않음. DART: 비운 뒤 0 응답.

DRAW_COORDINATE_SCALE = 10  # 12.5mm -> 125 
DRAW_PEN_UP = 0
DRAW_PEN_DOWN = 1
DRAW_STATUS_IDLE = 0
DRAW_STATUS_READY = 2
DRAW_STATUS_DRAWING = 3
DRAW_STATUS_DONE = 4
DRAW_STATUS_ERROR = 9
DRAW_COMMAND_START = 3
DRAW_COMMAND_CLEAR = 4

# 좌표/펜 -> 순번 전송 -> ACK 확인 -> 다음 좌표.
# 수신 시작/종료 명령 없이 146번 전체 개수로 저장 완료를 판단한다. 그림판 호출 방식은 유지한다.
# 147/148은 사용하지 않으며, 매 전송 전 149번 비우기 요청의 처리 완료를 확인한다.
# ACK는 좌표 저장 확인이며 이동 완료가 아니다.


class DARTConnection:
    def __init__(self, ip=DART_IP, port=DART_PORT, timeout=TIMEOUT_SECONDS):
        self.ip = ip
        self.port = port
        self.timeout = timeout
        self.client = None
        self.uploaded_count = 0
        self.drawing_requested = False

    @property
    def connected(self):
        # 마지막 접속 결과이며, 원격 연결 유지 여부를 주기적으로 검사하지는 않는다. @하면 ()안나옴
        client = self.client
        return client is not None and client.connected

    def connect(self):
        self.disconnect()  # 재연결할때 이전 연결 남기지않기위해
        self.client = ModbusTcpClient(
            host=self.ip, port=self.port, timeout=self.timeout,
            retries=0, # 요청 실패하면 자동 재시도 하지않도록 지정
        )
        try:
            if not self.client.connect():
                self.disconnect()
                return False
            return True
        except Exception:
            self.disconnect()
            raise

    def disconnect(self):
        client = self.client
        self.client = None
        self.uploaded_count = 0
        self.drawing_requested = False
        if client is not None:
            client.close()

    def read_register(self, address):
        if not self.connected:
            raise ConnectionError("DART에 먼저 연결해주세요.")
        response = self.client.read_holding_registers(
            address=address, count=1, device_id=DART_DEVICE_ID
        )
        if response.isError() or len(response.registers) != 1:
            raise RuntimeError(f"레지스터 {address} 읽기 실패: {response}")
        return response.registers[0]

    def write_register(self, address, value):
        if not self.connected:
            raise ConnectionError("DART에 먼저 연결해주세요.")
        if not isinstance(value, int) or not 0 <= value <= 65535:
            raise ValueError("레지스터 값은 0~65535 정수여야 합니다.")
        response = self.client.write_register(
            address=address, value=value, device_id=DART_DEVICE_ID
        )
        if response.isError():
            raise RuntimeError(f"레지스터 {address} 쓰기 실패: {response}")

    def get_drawing_status(self):
        status = self.read_register(DRAW_STATUS_REG)
        if status not in (0, 2, 3, 4, 9):
            raise RuntimeError(f"알 수 없는 DART 상태: {status}")
        return status

    def prepare_drawing(self, strokes_mm, workspace_mm=DRAW_WORKSPACE_MM):
        if not math.isfinite(workspace_mm) or not 0 < workspace_mm <= DRAW_WORKSPACE_MM:
            raise ValueError("현재 DART 수신 범위는 가로·세로 최대 150mm입니다.")
        points = []
        for stroke in strokes_mm:
            if not stroke:
                continue
            converted = []
            for x, y in stroke:
                if not (math.isfinite(x) and math.isfinite(y)
                        and 0 <= x <= workspace_mm and 0 <= y <= workspace_mm):
                    raise ValueError("그림 좌표가 실제 그리기 영역을 벗어났습니다.")
                px = round(x * DRAW_COORDINATE_SCALE)
                py = round(y * DRAW_COORDINATE_SCALE)
                if not (0 <= px <= DRAW_MAX_COORDINATE and 0 <= py <= DRAW_MAX_COORDINATE):
                    raise ValueError("DART 수신 좌표 범위 0~1500을 벗어났습니다.")
                converted.append((px, py))
            # 펜을 올려 첫 점으로 이동 -> 내려서 그리기 -> 마지막 점에서 올리기.
            points.append((*converted[0], DRAW_PEN_UP))
            points.extend((x, y, DRAW_PEN_DOWN) for x, y in converted)
            points.append((*converted[-1], DRAW_PEN_UP))
        if not points:
            raise ValueError("전송할 그림 좌표가 없습니다.")
        if len(points) > DRAW_MAX_POINTS:
            raise ValueError(
                f"전송 항목 {len(points)}개: DART 수신 제한은 {DRAW_MAX_POINTS}개입니다. "
                "펜 올림/내림 항목을 포함한 개수입니다."
            )
        return points

    def wait_for_ack(self, sequence, expected_status, cancel_event):
        deadline = time.monotonic() + ACK_TIMEOUT_SECONDS
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("좌표 전송이 취소되었습니다.")
            status = self.read_register(DRAW_STATUS_REG)
            if status == DRAW_STATUS_ERROR:
                raise RuntimeError("DART 수신 오류(145번=9). 원인을 확인한 뒤 수신 Task를 다시 초기화해주세요.")
            if status not in (DRAW_STATUS_IDLE, DRAW_STATUS_READY, DRAW_STATUS_DONE):
                raise RuntimeError(f"알 수 없는 DART 수신 상태: {status}")
            if (status == expected_status
                    and self.read_register(DRAW_ACK_REG) == sequence):
                return
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"DART 수신 확인 시간 초과(좌표 {sequence}). "
                    "DART 수신 프로그램을 확인해주세요."
                )
            if cancel_event is not None:
                cancel_event.wait(0.01)
            else:
                time.sleep(0.01)

    def send_drawing(self, strokes_mm, workspace_mm=DRAW_WORKSPACE_MM, cancel_event=None):
        points = self.prepare_drawing(strokes_mm, workspace_mm)
        if not self.connected:
            raise ConnectionError("DART에 먼저 연결해주세요.")
        try:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("좌표 전송이 취소되었습니다.")
            status = self.get_drawing_status()
            if status not in (DRAW_STATUS_IDLE, DRAW_STATUS_READY, DRAW_STATUS_DONE):
                raise RuntimeError("DART가 수신 가능한 상태가 아닙니다. DART 작업 상태를 확인해주세요.")
            # 새 그림마다 목록 비우기 완료를 먼저 확인한다.
            self.clear_drawing(cancel_event)
            self.write_register(DRAW_TOTAL_REG, len(points))
            # X/Y/펜을 먼저 쓰고 순번을 마지막에 쓴다. DART는 새 순번만 저장한다.
            for sequence, (x, y, pen) in enumerate(points, start=1):
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("좌표 전송이 취소되었습니다.")
                self.write_register(DRAW_X_REG, x)
                self.write_register(DRAW_Y_REG, y)
                self.write_register(DRAW_PEN_REG, pen)
                self.write_register(DRAW_SEQUENCE_REG, sequence)
                expected_status = DRAW_STATUS_READY if sequence == len(points) else DRAW_STATUS_IDLE
                self.wait_for_ack(sequence, expected_status, cancel_event)

            # 마지막 ACK와 145=2를 확인했으므로 별도 종료 요청은 필요 없다.
            self.uploaded_count = len(points)
            return len(points)
        except Exception:
            # 실패한 전송은 자동으로 반복하지 않는다.
            self.disconnect()
            raise

    def _check_saved_drawing(self):
        if self.uploaded_count == 0:
            raise RuntimeError("이 연결에서 그림을 먼저 전송하고 저장 확인을 받아주세요.")
        if self.drawing_requested:
            raise RuntimeError("이미 그리기를 요청한 그림입니다. 같은 명령을 반복하지 않습니다.")
        if self.get_drawing_status() != DRAW_STATUS_READY:
            raise RuntimeError("DART가 그림 저장 완료 상태(145번=2)가 아닙니다.")
        expected = {
            DRAW_SEQUENCE_REG: self.uploaded_count,
            DRAW_ACK_REG: self.uploaded_count,
            DRAW_TOTAL_REG: self.uploaded_count,
        }
        for address, value in expected.items():
            if self.read_register(address) != value:
                raise RuntimeError("DART의 저장된 좌표 개수/순번이 전송한 그림과 다릅니다.")

    def _wait_motion_status(self, expected_states, timeout, cancel_event):
        deadline = time.monotonic() + timeout
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("상태 확인 대기를 취소했습니다. 로봇 정지 명령은 아닙니다.")
            if (self.read_register(DRAW_ACK_REG) != self.uploaded_count
                    or self.read_register(DRAW_TOTAL_REG) != self.uploaded_count):
                raise RuntimeError("그리기 확인 중 DART의 좌표 개수/순번이 변경되었습니다.")
            status = self.get_drawing_status()
            if status == DRAW_STATUS_ERROR:
                raise RuntimeError("DART 그리기 오류(145번=9). 로봇 상태를 확인해주세요.")
            if status in expected_states:
                return status
            if status not in (DRAW_STATUS_READY, DRAW_STATUS_DRAWING):
                raise RuntimeError(f"그리기 확인 중 예상하지 못한 상태: {status}")
            if time.monotonic() >= deadline:
                raise TimeoutError("DART 그리기 응답 시간 초과. 자동 재요청하지 않습니다. 로봇 상태를 확인해주세요.")
            if cancel_event is not None:
                cancel_event.wait(0.05)
            else:
                time.sleep(0.05)

    def start_robot_drawing(self, cancel_event=None):
        # DART에 149번=3 처리와 145번=3/4 응답을 구현한 후 사용한다.
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("그리기 요청이 취소되었습니다.")
        self._check_saved_drawing()
        self.drawing_requested = True
        try:
            self.write_register(DRAW_COMMAND_REG, DRAW_COMMAND_START)
            return self._wait_motion_status(
                (DRAW_STATUS_DRAWING, DRAW_STATUS_DONE), ACK_TIMEOUT_SECONDS, cancel_event
            )
        except Exception:
            self.disconnect()
            raise

    def wait_robot_finished(self, timeout=DRAW_TIMEOUT_SECONDS, cancel_event=None):
        if not math.isfinite(timeout) or timeout < 0:
            raise ValueError("완료 대기 시간은 0 이상의 유한한 값이어야 합니다.")
        if self.uploaded_count == 0 or not self.drawing_requested:
            raise RuntimeError("그림 전송과 그리기 시작 요청을 먼저 실행해주세요.")
        try:
            self._wait_motion_status((DRAW_STATUS_DONE,), timeout, cancel_event)
            return True
        except Exception:
            self.disconnect()
            raise

    def clear_drawing(self, cancel_event=None):
        # 대기/저장 완료/그리기 완료 상태에서만 목록 비우기를 요청한다.
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("목록 비우기 요청이 취소되었습니다.")
        if self.get_drawing_status() not in (DRAW_STATUS_IDLE, DRAW_STATUS_READY, DRAW_STATUS_DONE):
            raise RuntimeError("수신 중이거나 그리는 중에는 목록을 비울 수 없습니다.")
        try:
            self.uploaded_count = 0
            self.drawing_requested = False
            # 비우기 완료 직후 옛 순번/총개수를 새 그림으로 읽지 않도록 먼저 리셋한다.
            self.write_register(DRAW_SEQUENCE_REG, 0)
            self.write_register(DRAW_TOTAL_REG, 0)
            self.write_register(DRAW_COMMAND_REG, DRAW_COMMAND_CLEAR)
            deadline = time.monotonic() + ACK_TIMEOUT_SECONDS
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("목록 비우기 확인을 취소했습니다.")
                command = self.read_register(DRAW_COMMAND_REG)
                status = self.get_drawing_status()
                if command == 0:
                    if status == DRAW_STATUS_IDLE and self.read_register(DRAW_ACK_REG) == 0:
                        return True
                    raise RuntimeError(f"목록 비우기 응답 불일치: 상태 {status}")
                if status == DRAW_STATUS_DRAWING:
                    raise RuntimeError("목록 비우기 중 로봇이 그리는 상태로 변경되었습니다.")
                if time.monotonic() >= deadline:
                    raise TimeoutError("DART 목록 비우기 응답 시간 초과. 149번=4 처리를 확인해주세요.")
                if cancel_event is not None:
                    cancel_event.wait(0.05)
                else:
                    time.sleep(0.05)
        except Exception:
            self.disconnect()
            raise


def main():
    connection = DARTConnection()
    print(f"DART Modbus TCP 연결 확인 중 ({DART_IP}:{DART_PORT})")
    try:
        if not connection.connect():
            print("DART Modbus TCP 연결 실패")
            return 1
        print("DART Modbus TCP 연결 성공")
        return 0
    except OSError as error:
        print(f"DART Modbus TCP 연결 실패: {error}")
        return 1
    finally:
        connection.disconnect()


if __name__ == "__main__":
    raise SystemExit(main())
