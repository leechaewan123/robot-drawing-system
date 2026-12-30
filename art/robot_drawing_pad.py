import math
import tkinter as tk
import queue
import threading
from pathlib import Path
from tkinter import filedialog, ttk

from dart_connect_test import DARTConnection, DRAW_MAX_POINTS
from image_lines import extract_image_strokes


class DrawingPad(ttk.Frame):
    SIZE_PX = 320
    WORKSPACE_MM = 150.0 # 실제 크기 15cm 조정

    def __init__(self, parent):
        super().__init__(parent, padding=16)
        self.strokes_mm = []
        self.current_stroke_px = None
        self.selected_shape = None
        self.drag_start_px = None
        self.shape_preview = None
        self.selected_image_path = None
        self.dart = DARTConnection()
        self.connection_results = queue.Queue()
        self.sending = False
        self.processing_image = False
        self.cancel_transfer = threading.Event()
        self.closing = False
        self.status = tk.StringVar(value="그림을 그리고 로봇 시작을 누르세요.")
        ttk.Style(self).configure("Shape.TButton", font=("Segoe UI Symbol", 16), padding=(2, 0), foreground="black")
        ttk.Style(self).map("Shape.TButton", foreground=[("disabled", "#a3a3a3"), ("selected", "black"), ("!disabled", "black")])
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 8))
        self.image_button = ttk.Button(
            toolbar, text="이미지 추가", command=self.choose_image,
        )
        self.image_button.pack(side="left")
        shape_bar = ttk.Frame(toolbar)
        shape_bar.pack(side="right")
        self.shape_buttons = {}
        for shape, label in (
            ("triangle", "△"),
            ("square", "□"),
            ("circle", "○"),
            ("star", "☆"),
        ):
            button = ttk.Button(
                shape_bar, text=label, width=3, style="Shape.TButton",
                command=lambda name=shape: self.select_shape(name),
            )
            button.pack(side="left", padx=2)
            self.shape_buttons[shape] = button

        self.canvas = tk.Canvas(
            self, width=self.SIZE_PX, height=self.SIZE_PX,
            background="white", highlightthickness=1, highlightbackground="#aab2bf",
            cursor="crosshair",
        )
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self.start_stroke)
        self.canvas.bind("<B1-Motion>", self.draw_segment)
        self.canvas.bind("<ButtonRelease-1>", self.finish_stroke)

        buttons = ttk.Frame(self)
        buttons.pack(pady=(12, 0))
        self.start_button = ttk.Button(
            buttons, text="로봇 시작", command=self.start_drawing, width=12, state="disabled"
        )
        self.start_button.pack(side="left", padx=4)
        self.clear_button = ttk.Button(
            buttons, text="지우기", command=self.clear_drawing, width=12
        )
        self.clear_button.pack(side="left", padx=4)
        ttk.Label(self, textvariable=self.status, wraplength=self.SIZE_PX, justify="center").pack(pady=(9, 0))
        self.after(100, self.poll_connection)

    def poll_connection(self):
        try:
            result_type, message = self.connection_results.get_nowait()
        except queue.Empty:
            pass # 결과없으면 작억 없이 다음코드 넘기기
        else:
            if result_type == "image_ready":
                self.processing_image = False
                if not self.closing:
                    path, strokes_px = message
                    self.apply_image_lines(path, strokes_px)
            elif result_type == "image_error":
                self.processing_image = False
                if not self.closing:
                    self.status.set(message)
            else:
                if result_type != "progress":
                    self.sending = False
                self.status.set(message)
        self.update_start_button()
        if self.closing and not self.sending and not self.processing_image:
            self.dart.disconnect()
            self.winfo_toplevel().destroy()
            return
        self.after(100, self.poll_connection)
        # 0.1초 뒤 함수 다시 실행

    def close(self):
        self.closing = True
        self.cancel_transfer.set()
        self.winfo_toplevel().withdraw()

    def mouse_position_px(self, event):
        # 테두리 1픽셀을 빼고 그리기 범위 안으로 제한한다.
        last_pixel = self.SIZE_PX - 1
        x = max(0, min(last_pixel, event.x - 1))
        y = max(0, min(last_pixel, event.y - 1))
        return x, y

    def choose_image(self):
        if self.sending or self.processing_image or self.closing or self.current_stroke_px is not None:
            return
        path = filedialog.askopenfilename(
            parent=self.winfo_toplevel(),
            title="이미지 선택",
            filetypes=(
                ("이미지 파일", ("*.png", "*.jpg", "*.jpeg", "*.bmp", "*.gif", "*.webp")),
                ("모든 파일", "*.*"),
            ),
        )
        if not path:
            return
        self.processing_image = True
        self.status.set(f"그림 경로 추출 중: {Path(path).name}")
        self.update_start_button()
        threading.Thread(target=self.extract_image_worker, args=(path,), daemon=True).start()

    def extract_image_worker(self, path):
        try:
            strokes_px = extract_image_strokes(path, self.SIZE_PX, DRAW_MAX_POINTS)
            self.connection_results.put(("image_ready", (path, strokes_px)))
        except Exception as error:
            self.connection_results.put(("image_error", f"이미지 경로 추출 실패: {error}"))

    def apply_image_lines(self, path, strokes_px):
        strokes_mm = [[self.to_workspace_mm(point) for point in stroke] for stroke in strokes_px]
        self.canvas.delete("all")
        for stroke in strokes_px:
            coordinates = [coordinate for point in stroke for coordinate in point]
            self.canvas.create_line(*coordinates, fill="#20242b", width=2, capstyle=tk.ROUND)
        self.strokes_mm = strokes_mm
        self.current_stroke_px = None
        self.drag_start_px = None
        self.shape_preview = None
        self.selected_shape = None
        self.selected_image_path = path
        count = sum(len(stroke) + 2 for stroke in strokes_mm)
        self.status.set(f"경로 {len(strokes_mm)}획 추출 완료 · 전송 {count}개 · 확인 후 로봇 시작")

    def to_workspace_mm(self, point):
        # 왼쪽 위 (0, 0)부터 오른쪽 아래 (150, 150)mm까지 변환한다.
        scale = self.WORKSPACE_MM / (self.SIZE_PX - 1)
        x, y = point
        return round(x * scale, 3), round(y * scale, 3)
# 상대 좌표? 로봇 실제 위치 바꾸는 처리 추후 필요?
    def start_stroke(self, event):
        if self.sending or self.processing_image or self.closing:
            return
        point = self.mouse_position_px(event)
        self.current_stroke_px = [point]
        self.drag_start_px = point
        self.update_start_button()
        if self.selected_shape is not None:
            return
        x, y = point
        self.canvas.create_oval(x, y, x + 2, y + 2, fill="#20242b", outline="")

    def draw_segment(self, event):
        if self.current_stroke_px is None:
            return
        point = self.mouse_position_px(event)
        if self.selected_shape is not None:
            points = self.shape_points(self.selected_shape, self.drag_start_px, point)
            self.current_stroke_px = points
            if not points:
                if self.shape_preview is not None:
                    self.canvas.delete(self.shape_preview)
                    self.shape_preview = None
                return
            coordinates = [coordinate for vertex in points for coordinate in vertex]
            if self.shape_preview is None:
                self.shape_preview = self.canvas.create_line(
                    *coordinates, fill="#20242b", width=3, capstyle=tk.ROUND,
                )
            else:
                self.canvas.coords(self.shape_preview, *coordinates)
            return
        previous_point = self.current_stroke_px[-1]
        if point == previous_point:
            return
        x1, y1 = previous_point
        x2, y2 = point
        self.canvas.create_line( # 이전 점 현재점 연결 화면 선 표시
            x1, y1, x2, y2, fill="#20242b", width=3, capstyle=tk.ROUND
        )
        self.current_stroke_px.append(point) # 현재 점 경로데이터 저장?

    def finish_stroke(self, event):
        if self.current_stroke_px is None:
            return
        self.draw_segment(event)        #한 획 저장
        stroke_mm = []
        for point in self.current_stroke_px:
            stroke_mm.append(self.to_workspace_mm(point))
        if stroke_mm:
            self.strokes_mm.append(stroke_mm)
        self.current_stroke_px = None
        self.drag_start_px = None
        self.shape_preview = None
        self.update_start_button()
        self.status.set(f"{len(self.strokes_mm)}획 저장됨")

    def clear_drawing(self):
        if self.sending or self.processing_image or self.closing:
            return
        self.canvas.delete("all")
        self.strokes_mm.clear()
        self.current_stroke_px = None
        self.drag_start_px = None
        self.shape_preview = None
        self.selected_image_path = None
        self.status.set("그림을 그려주세요.")
        self.update_start_button()

    def shape_points(self, shape, start, end):
        dx, dy = end[0] - start[0], end[1] - start[1]
        direction_x = -1 if dx < 0 else 1
        direction_y = -1 if dy < 0 else 1
        last_pixel = self.SIZE_PX - 1
        available_x = start[0] if dx < 0 else last_pixel - start[0]
        available_y = start[1] if dy < 0 else last_pixel - start[1]
        side = min(max(abs(dx), abs(dy)), available_x, available_y)
        if side < 2:
            return []
        opposite_x = start[0] + direction_x * side
        opposite_y = start[1] + direction_y * side
        left, right = sorted((start[0], opposite_x))
        top, bottom = sorted((start[1], opposite_y))
        center_x, center_y = (left + right) / 2.0, (top + bottom) / 2.0
        radius = side / 2.0
        if shape == "square":
            points = [(left, top), (right, top), (right, bottom), (left, bottom)]
        else:
            if shape == "triangle":
                count = 3
            elif shape == "circle":
                count = 72
            elif shape == "star":
                count = 10
            else:
                raise ValueError("지원하지 않는 도형입니다.")
            points = []
            for index in range(count):
                angle = -math.pi / 2.0 + 2.0 * math.pi * index / count
                point_radius = radius * 0.4 if shape == "star" and index % 2 else radius
                points.append((
                    center_x + point_radius * math.cos(angle),
                    center_y + point_radius * math.sin(angle),
                ))
        points.append(points[0])
        return points

    def select_shape(self, shape):
        if self.sending or self.processing_image or self.closing or self.current_stroke_px is not None:
            return
        self.selected_shape = None if self.selected_shape == shape else shape
        if self.selected_shape is None:
            self.status.set("자유 그리기 모드입니다.")
        else:
            symbol = self.shape_buttons[shape].cget("text")
            self.status.set(f"{symbol} 선택: 드래그로 크기 조절 · 다시 누르면 자유 그리기")
        self.update_start_button()

    def update_start_button(self):
        enabled = (bool(self.strokes_mm)
                   and self.current_stroke_px is None
                   and not (self.sending or self.processing_image or self.closing))
        self.start_button.state(["!disabled"] if enabled else ["disabled"])
        self.clear_button.state(["disabled"] if self.sending or self.processing_image or self.closing else ["!disabled"])
        shape_state = ["disabled"] if self.sending or self.processing_image or self.closing or self.current_stroke_px is not None else ["!disabled"]
        self.image_button.state(shape_state)
        for shape, button in self.shape_buttons.items():
            button.state(shape_state)
            button.state(["selected"] if shape == self.selected_shape else ["!selected"])

    def start_drawing(self):
        if self.sending or self.processing_image or self.closing:
            return
        if not self.strokes_mm or self.current_stroke_px is not None:
            self.status.set("그림을 그리고 시작해주세요.")
            return
        strokes = [list(stroke) for stroke in self.strokes_mm]
        self.sending = True
        self.cancel_transfer.clear()
        self.update_start_button()
        self.status.set("DART 연결 및 좌표 전송 중…")
        threading.Thread(target=self.send_worker, args=(strokes,), daemon=True).start()

    def send_worker(self, strokes):
        try:
            # 시작 버튼에서 자동 접속하고, 접속된 경우 기존 연결을 사용한다.
            if not self.dart.connected and not self.dart.connect():
                raise ConnectionError("DART 연결 실패 · IP/랜선 연결을 확인해주세요.")
            count = self.dart.send_drawing(strokes, self.WORKSPACE_MM, self.cancel_transfer)
            self.connection_results.put(("progress", f"좌표 {count}개 저장 완료 · 경로 실행 요청 중…"))
            self.dart.start_robot_drawing(self.cancel_transfer)
            self.connection_results.put(("progress", "로봇 경로 실행 중 · DART 완료 신호 대기…"))
            self.dart.wait_robot_finished(cancel_event=self.cancel_transfer)
            message = f"좌표 {count}개 경로 실행 완료 · DART 완료 신호 확인"
        except Exception as error:
            message = f"작업 확인 중단: {error}"
        self.connection_results.put(("transfer", message))


def main():
    root = tk.Tk()
    root.title("로봇 그림판")
    root.resizable(False, False)
    pad = DrawingPad(root)
    pad.pack()
    root.protocol("WM_DELETE_WINDOW", pad.close)
    root.mainloop()


if __name__ == "__main__":
    main()
