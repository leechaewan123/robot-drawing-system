import argparse
from ipaddress import IPv4Address

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException


MODBUS_PORT = 502
ACK_REGISTER = 144
FIRST_INPUT_REGISTER = 150
FIRST_OUTPUT_REGISTER = 156
TEST_POINTS = [(0, 0), (10, 0), (20, 0)]
ALTERNATE_POINTS = [(1, 2), (11, 3), (21, 4)]


def main():
    parser = argparse.ArgumentParser(description="레인보우 좌표 3점 묶음 전송 테스트")
    parser.add_argument("ip", type=IPv4Address, help="레인보우 제어기 IPv4 주소")
    args = parser.parse_args()

    client = ModbusTcpClient(str(args.ip), port=MODBUS_PORT, timeout=2, retries=0)
    try:
        if not client.connect():
            print(f"접속 실패 · {args.ip}:{MODBUS_PORT}")
            return 1

        previous = client.read_holding_registers(FIRST_OUTPUT_REGISTER, count=6, device_id=1)
        if previous.isError():
            print(f"기존 응답 좌표 읽기 실패 · {previous}")
            return 1

        points = TEST_POINTS
        values = [value for point in points for value in point]
        if previous.registers == values:
            # 같은 테스트를 연속 실행해도 이전 응답이 성공으로 처리되지 않게 한다.
            points = ALTERNATE_POINTS
            values = [value for point in points for value in point]

        written = client.write_registers(FIRST_INPUT_REGISTER, values, device_id=1)
        if written.isError():
            print(f"좌표 쓰기 실패 · {written}")
            return 1

        print(f"150~155번에 한 번에 전송 완료 · {points}")
        input("레인보우 Make에서 좌표 테스트 Script를 실행한 뒤 Enter를 누르세요. ")

        ack = client.read_holding_registers(ACK_REGISTER, count=1, device_id=1)
        if ack.isError():
            print(f"저장 개수 읽기 실패 · {ack}")
            return 1

        echo = client.read_holding_registers(FIRST_OUTPUT_REGISTER, count=len(values), device_id=1)
        if echo.isError():
            print(f"응답 좌표 읽기 실패 · {echo}")
            return 1

        saved_count = ack.registers[0]
        received_points = list(zip(echo.registers[::2], echo.registers[1::2]))
        print(f"144번 저장 개수 · {saved_count}")
        print(f"156~161번 응답 좌표 · {received_points}")
        if saved_count != len(points) or received_points != points:
            print("확인 실패 · Make Script 실행 여부와 레지스터 주소를 확인하세요.")
            return 1

        print("성공 · 세 점의 X와 Y가 모두 일치합니다.")
        return 0
    except (ModbusException, OSError) as error:
        print(f"Modbus 통신 오류 · {error}")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\n테스트를 중단했습니다.")
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
