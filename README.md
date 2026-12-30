# Robot Drawing System

## 프로젝트 개요
Python 기반 이미지 처리와 Modbus TCP 통신을 활용하여 두산 협동로봇이 실제 종이 위에 그림을 그리도록 구현한 프로젝트입니다.

## 개발 환경 및 사용 기술
- Python
- Tkinter
- Pillow
- Otsu Thresholding
- Zhang–Suen Thinning
- Modbus TCP
- Doosan Robotics DART

## 주요 기능
- 이미지 불러오기 및 밝기·대비 보정
- Otsu 이진화를 통한 선과 배경 분리
- Zhang–Suen 세선화를 통한 중심선 추출
- 로봇 작화 경로 미리보기
- 320×320 픽셀 좌표를 150×150mm 작업 영역으로 변환
- Modbus TCP 기반 좌표 및 펜 상태 전송
- MoveL 명령을 활용한 로봇 드로잉
- 3점 교시 기반 사용자 좌표계 설정

## 시스템 동작 과정
이미지 입력 → 이미지 전처리 → Otsu 이진화 → Zhang–Suen 세선화 → 경로 추출 및 미리보기 → 좌표 변환 → Modbus TCP 전송 → 로봇 작화

## 프로젝트 성과
이미지 처리 알고리즘과 산업용 통신 기술을 실제 협동로봇에 적용하여 소프트웨어와 하드웨어 간 연동 시스템을 구현했습니다.
