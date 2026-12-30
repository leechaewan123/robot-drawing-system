import argparse
from ipaddress import IPv4Address

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException


MODBUS_PORT = 502
SEND_REGISTER = 140
ECHO_REGISTER = 144


def main():
    parser = argparse.ArgumentParser(description="레인보우 Modbus 왕복 통신 테스트")
    parser.add_argument("ip", type=IPv4Address, help="레인보우 제어기 IPv4 주소")
    parser.add_argument("--unit-id", type=int, choices=range(1, 256), default=1, metavar="ID")
    args = parser.parse_args()

    client = ModbusTcpClient(str(args.ip), port=MODBUS_PORT, timeout=2, retries=0)
    try:
        if not client.connect():
            print(f"접속 실패 · 레인보우 제어기 {args.ip}:{MODBUS_PORT}")
            return 1

        print(f"TCP 접속 성공 · {args.ip}:{MODBUS_PORT}")
        previous = client.read_holding_registers(ECHO_REGISTER, count=1, device_id=args.unit_id)
        if previous.isError():
            print(f"{ECHO_REGISTER}번 읽기 실패 · {previous}")
            return 1

        # 144번에 남아 있던 값과 다른 값을 보내 이번 실행 결과를 확인한다.
        test_value = 8 if previous.registers[0] == 7 else 7
        written = client.write_register(SEND_REGISTER, test_value, device_id=args.unit_id)
        if written.isError():
            print(f"{SEND_REGISTER}번 쓰기 실패 · {written}")
            return 1

        print(f"{SEND_REGISTER}번에 {test_value} 쓰기 완료")
        input("레인보우 Make에서 통신 테스트 Script가 실행된 후 Enter를 누르세요. ")

        echo = client.read_holding_registers(ECHO_REGISTER, count=1, device_id=args.unit_id)
        if echo.isError():
            print(f"{ECHO_REGISTER}번 읽기 실패 · {echo}")
            return 1

        received_value = echo.registers[0]
        if received_value != test_value:
            print(f"왕복 확인 실패 · {ECHO_REGISTER}번 값 {received_value}, 예상 값 {test_value}")
            return 1

        print(f"왕복 통신 성공 · {SEND_REGISTER}번에 보낸 {test_value}을(를) {ECHO_REGISTER}번에서 확인")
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
