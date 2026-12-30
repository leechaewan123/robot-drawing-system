import argparse
import tkinter as tk

from pymodbus.exceptions import ModbusException

from rainbow_drawing_connection import RainbowDrawingConnection, prepare_points
from robot_drawing_pad import DrawingPad


class RainbowDrawingPad(DrawingPad):
    def __init__(self, parent, draw_enabled):
        super().__init__(parent)
        self.draw_enabled = draw_enabled
        self.start_button.configure(text="로봇 시작" if draw_enabled else "좌표 보내기")
        self.status.set("그림을 그리고 버튼을 누르세요.")

    def start_drawing(self):
        super().start_drawing()
        if self.sending:
            self.status.set("레인보우 연결 및 전체 좌표 전송 중…")

    def send_worker(self, strokes):
        connection = RainbowDrawingConnection()
        try:
            points = prepare_points(strokes)
            connection.connect()
            connection.send(points, self.cancel_transfer)
            message = f"레인보우 전체 저장 확인 · {len(points)}개"
            if self.draw_enabled:
                self.connection_results.put(("progress", f"{message} · 그리기 진행 중…"))
                connection.draw(len(points), self.cancel_transfer)
                message = f"레인보우 그리기 완료 · {len(points)}개"
        except (ModbusException, OSError, ValueError, RuntimeError) as error:
            message = f"레인보우 작업 중단 · {error}"
        finally:
            connection.disconnect()
        self.connection_results.put(("transfer", message))


def main():
    parser = argparse.ArgumentParser(description="레인보우 그림판")
    parser.add_argument("--draw", action="store_true", help="좌표 저장 확인 후 그리기 시작 요청을 전송")
    args = parser.parse_args()

    root = tk.Tk()
    root.title("레인보우 그림판")
    root.resizable(False, False)
    pad = RainbowDrawingPad(root, draw_enabled=args.draw)
    pad.pack()
    root.protocol("WM_DELETE_WINDOW", pad.close)
    root.mainloop()


if __name__ == "__main__":
    main()
