import argparse

from dart_connect_test import DARTConnection


def main():
    parser = argparse.ArgumentParser(description="DART 수신 시험. 기본 실행은 읽기만 수행합니다.")
    parser.add_argument("--send", action="store_true", help="수신 전용 Task가 실행 중일 때 시험 좌표 전송")
    args = parser.parse_args()
    dart = DARTConnection()
    try:
        if not dart.connect():
            print("DART 연결 실패")
            return 1
        print("DART 연결 성공")
        if args.send:
            # 3개 그림 좌표 + 획 시작/종료 펜 올림 = 총 5개 전송 항목.
            count = dart.send_drawing([[(10, 10), (20, 10), (20, 20)]])
            print(f"수신 완료 응답 확인: {count}개")

        registers = {address: dart.read_register(address) for address in range(140, 150) if address not in (147, 148)}
        for address, value in registers.items():
            print(f"레지스터 {address}: {value}")

        if not args.send:
            print("읽기만 완료했습니다. Task가 실행 중인지 이 값만으로는 판단할 수 없습니다.")
            return 0

        expected = {140: 5, 141: 200, 142: 200, 143: 0, 144: 5, 145: 2, 146: 5, 149: 0}
        if all(registers[address] == value for address, value in expected.items()):
            print("성공: 마지막 좌표·ACK·전체 개수·저장 완료 상태가 일치합니다.")
            print("로봇 이동과 저장 목록 전체의 내용은 이번 시험에서 검증하지 않았습니다.")
            return 0
        print("실패: 최종 레지스터 값이 예상과 다릅니다.")
        return 1
    except Exception as error:
        print(f"수신 시험 중단: {error}")
        return 1
    finally:
        dart.disconnect()


if __name__ == "__main__":
    raise SystemExit(main())
