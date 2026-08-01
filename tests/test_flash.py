"""白闪隔离测试 — 逐个排查主窗口重绘时白框来源。"""
import sys, os, json, tempfile, time

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
tmp = tempfile.mkdtemp(prefix="mv_flash_")
data_dir = os.path.join(tmp, "ProgramData", "MediaVault")
os.makedirs(data_dir)
with open(os.path.join(data_dir, "libraries.json"), "w") as f:
    json.dump({}, f)
media_dir = os.path.join(tmp, "media")
for d in ["video/a", "image/a"]:
    os.makedirs(os.path.join(media_dir, d), exist_ok=True)

from components import library
library.DATA_DIR = data_dir
library.create("flashtest", media_dir)
library.switch("db1")

from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QPushButton, QLabel, QFrame, QStackedWidget, QScrollArea)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPalette
from ui.styles import C, QSS

app = QApplication(sys.argv)
app.setStyle("Fusion")
app.setStyleSheet(QSS)

# ═══════════════════════════════════════════════════════════
# Test 1: 最简窗口 — WA_TranslucentBackground + 暗色背景
# ═══════════════════════════════════════════════════════════
print("=== Test 1: Minimal window with WA_TranslucentBackground ===")
win1 = QMainWindow()
win1.setWindowTitle("Test1: TranslucentBackground only")
win1.resize(600, 400)
win1.setWindowFlags(Qt.Window)
win1.setAttribute(Qt.WA_TranslucentBackground)
outer1 = QWidget()
outer1.setStyleSheet(f"background-color: {C['bg']};")
win1.setCentralWidget(outer1)
layout1 = QVBoxLayout(outer1)
layout1.setContentsMargins(8, 8, 8, 8)
btn1 = QPushButton("Trigger Repaint (Test1)")
count1 = [0]
def rebuild1():
    count1[0] += 1
    # 模拟大量 widget 销毁重建
    while layout1.count() > 1:
        w = layout1.takeAt(1).widget()
        if w: w.deleteLater()
    for i in range(20):
        lbl = QLabel(f"Item {count1[0]}-{i}")
        lbl.setStyleSheet("color: white; padding: 2px;")
        layout1.addWidget(lbl)
    print(f"  Test1 rebuild #{count1[0]}")
btn1.clicked.connect(rebuild1)
layout1.addWidget(btn1)
win1.show()

# ═══════════════════════════════════════════════════════════
# Test 2: 加上 WA_NoSystemBackground
# ═══════════════════════════════════════════════════════════
print("=== Test 2: WA_TranslucentBackground + NoSystemBackground ===")
win2 = QMainWindow()
win2.setWindowTitle("Test2: +NoSystemBackground")
win2.resize(600, 400)
win2.move(620, 0)
win2.setWindowFlags(Qt.Window)
win2.setAttribute(Qt.WA_TranslucentBackground)
win2.setAttribute(Qt.WA_NoSystemBackground, True)
outer2 = QWidget()
outer2.setStyleSheet(f"background-color: {C['bg']};")
win2.setCentralWidget(outer2)
layout2 = QVBoxLayout(outer2)
layout2.setContentsMargins(8, 8, 8, 8)
btn2 = QPushButton("Trigger Repaint (Test2)")
count2 = [0]
def rebuild2():
    count2[0] += 1
    while layout2.count() > 1:
        w = layout2.takeAt(1).widget()
        if w: w.deleteLater()
    for i in range(20):
        lbl = QLabel(f"Item {count2[0]}-{i}")
        lbl.setStyleSheet("color: white; padding: 2px;")
        layout2.addWidget(lbl)
    print(f"  Test2 rebuild #{count2[0]}")
btn2.clicked.connect(rebuild2)
layout2.addWidget(btn2)
win2.show()

# ═══════════════════════════════════════════════════════════
# Test 3: NoSystemBackground + autoFillBackground
# ═══════════════════════════════════════════════════════════
print("=== Test 3: +NoSystemBackground +AutoFillBackground ===")
win3 = QMainWindow()
win3.setWindowTitle("Test3: +NoSystemBg +AutoFill")
win3.resize(600, 400)
win3.move(0, 420)
win3.setWindowFlags(Qt.Window)
win3.setAttribute(Qt.WA_TranslucentBackground)
win3.setAttribute(Qt.WA_NoSystemBackground, True)
outer3 = QWidget()
outer3.setAttribute(Qt.WA_NoSystemBackground, True)
outer3.setAutoFillBackground(True)
outer3.setStyleSheet(f"background-color: {C['bg']};")
win3.setCentralWidget(outer3)
layout3 = QVBoxLayout(outer3)
layout3.setContentsMargins(8, 8, 8, 8)
btn3 = QPushButton("Trigger Repaint (Test3)")
count3 = [0]
def rebuild3():
    count3[0] += 1
    while layout3.count() > 1:
        w = layout3.takeAt(1).widget()
        if w: w.deleteLater()
    for i in range(20):
        lbl = QLabel(f"Item {count3[0]}-{i}")
        lbl.setStyleSheet("color: white; padding: 2px;")
        layout3.addWidget(lbl)
    print(f"  Test3 rebuild #{count3[0]}")
btn3.clicked.connect(rebuild3)
layout3.addWidget(btn3)
win3.show()

# ═══════════════════════════════════════════════════════════
# Test 4: 不用 WA_TranslucentBackground（原生标题栏）
# ═══════════════════════════════════════════════════════════
print("=== Test 4: No TranslucentBackground (native title bar) ===")
win4 = QMainWindow()
win4.setWindowTitle("Test4: Native title bar")
win4.resize(600, 400)
win4.move(620, 420)
outer4 = QWidget()
outer4.setStyleSheet(f"background-color: {C['bg']};")
win4.setCentralWidget(outer4)
layout4 = QVBoxLayout(outer4)
layout4.setContentsMargins(8, 8, 8, 8)
btn4 = QPushButton("Trigger Repaint (Test4)")
count4 = [0]
def rebuild4():
    count4[0] += 1
    while layout4.count() > 1:
        w = layout4.takeAt(1).widget()
        if w: w.deleteLater()
    for i in range(20):
        lbl = QLabel(f"Item {count4[0]}-{i}")
        lbl.setStyleSheet("color: white; padding: 2px;")
        layout4.addWidget(lbl)
    print(f"  Test4 rebuild #{count4[0]}")
btn4.clicked.connect(rebuild4)
layout4.addWidget(btn4)
win4.show()

# ═══════════════════════════════════════════════════════════
# Test 5: 带 FramelessWindowHint + NoSystemBg
# ═══════════════════════════════════════════════════════════
print("=== Test 5: FramelessWindowHint + NoSystemBg ===")
win5 = QMainWindow()
win5.setWindowTitle("Test5: Frameless + NoSystemBg")
win5.resize(600, 400)
win5.move(0, 840)
win5.setWindowFlags(Qt.FramelessWindowHint)
win5.setAttribute(Qt.WA_TranslucentBackground)
win5.setAttribute(Qt.WA_NoSystemBackground, True)
outer5 = QWidget()
outer5.setAttribute(Qt.WA_NoSystemBackground, True)
outer5.setAutoFillBackground(True)
outer5.setStyleSheet(f"background-color: {C['bg']}; border: 1px solid {C['border']};")
win5.setCentralWidget(outer5)
layout5 = QVBoxLayout(outer5)
layout5.setContentsMargins(8, 8, 8, 8)
btn5 = QPushButton("Trigger Repaint (Test5)")
count5 = [0]
def rebuild5():
    count5[0] += 1
    while layout5.count() > 1:
        w = layout5.takeAt(1).widget()
        if w: w.deleteLater()
    for i in range(20):
        lbl = QLabel(f"Item {count5[0]}-{i}")
        lbl.setStyleSheet("color: white; padding: 2px;")
        layout5.addWidget(lbl)
    print(f"  Test5 rebuild #{count5[0]}")
btn5.clicked.connect(rebuild5)
layout5.addWidget(btn5)
win5.show()

# ═══════════════════════════════════════════════════════════
# ═══════════════════════════════════════════════════════════
print()
print("=" * 50)
print("5 windows open. Click 'Trigger Repaint' on each one.")
print("Watch for white flash on clicks 1, 2, 3 (simulating first 3 tag selections).")
print("Press Ctrl+C in terminal to close all.")
print("=" * 50)

app.exec()
