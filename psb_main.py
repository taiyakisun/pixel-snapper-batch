#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from PySide6.QtCore import Qt, QObject, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from PIL import Image

CONFIG_FILE = Path(__file__).with_name("psb_config.json")


class ConversionWorker(QObject):
    progress = Signal(str)
    finished = Signal()

    def __init__(self, pixel_dir, output_dir, name_part, files, start_num, mode, parent=None):
        super().__init__(parent)
        self.pixel_dir = pixel_dir
        self.output_dir = output_dir
        self.name_part = name_part
        self.files = files
        self.start_num = start_num
        self.mode = mode

    def run(self):
        try:
            if self.mode == "1スプレッドシート処理方式":
                self._run_spreadsheet_mode()
            else:
                self._run_individual_mode()
        finally:
            self.finished.emit()

    def _run_individual_mode(self):
        current_num = self.start_num
        for img_path in self.files:
            number_str = f"{current_num:03d}"
            output_path = f"{self.output_dir}{number_str}_{self.name_part}.png"
            cmd = ["cargo", "run", img_path, output_path, "24"]
            try:
                result = subprocess.run(
                    cmd,
                    cwd=self.pixel_dir,
                    capture_output=True,
                    text=True,
                )
                if result.returncode == 0:
                    self.progress.emit(f"成功: {img_path} -> {output_path}")
                else:
                    err_text = result.stderr.strip() or result.stdout.strip() or "不明なエラー"
                    self.progress.emit(f"失敗: {img_path}: {err_text}")
            except Exception as exc:
                self.progress.emit(f"失敗: {img_path}: {exc}")
            current_num += 5

    def _run_spreadsheet_mode(self):
        tmp_dir = Path(tempfile.gettempdir())
        base_name = uuid.uuid4().hex
        tmp1 = tmp_dir / f"{base_name}_tmp1.png"
        tmp2 = tmp_dir / f"{base_name}_tmp2.png"

        try:
            images = []
            for path in self.files:
                with Image.open(path) as img:
                    # コピーしておかないとファイルクローズ後に使えないのでcopy()する
                    images.append(img.convert("RGBA").copy())

            if not images:
                self.progress.emit("画像の読み込みに失敗しました。")
                return

            limit = 10000

            placements = []
            rows_counts = []
            current_x = 0
            current_y = 0
            row_height = 0
            row_count = 0
            max_width = 0

            for im in images:
                if im.width > limit or im.height > limit:
                    self.progress.emit(
                        f"画像の一枚が上限({limit}x{limit})を超えています。サイズ: {im.width}x{im.height}。"
                    )
                    self.progress.emit("画像サイズを小さくするか、個別方式で再実行してください。")
                    return

                if current_x > 0 and current_x + im.width > limit:
                    current_y += row_height
                    current_x = 0
                    row_height = 0
                    rows_counts.append(row_count)
                    row_count = 0

                placements.append((current_x, current_y, im.width, im.height))
                current_x += im.width
                row_height = max(row_height, im.height)
                row_count += 1
                max_width = max(max_width, current_x)

            rows_counts.append(row_count)
            total_height = current_y + row_height
            cols = max(rows_counts) if rows_counts else 0
            rows = len(rows_counts)

            if max_width > limit or total_height > limit:
                self.progress.emit(
                    f"連結後の画像サイズがPixel Snapperの上限({limit}x{limit})を超えています。現在のサイズ: {max_width}x{total_height}。"
                )
                self.progress.emit("画像枚数を減らすか、個別方式で再実行してください。")
                return

            combined = Image.new("RGBA", (max_width, total_height), (0, 0, 0, 0))

            for im, pos in zip(images, placements):
                x, y, _, _ = pos
                combined.paste(im, (x, y))

            combined.save(tmp1)
            self.progress.emit(f"一時ファイルを作成しました: {tmp1}")

            cmd = ["cargo", "run", str(tmp1), str(tmp2), "24"]
            result = subprocess.run(
                cmd,
                cwd=self.pixel_dir,
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                err_text = result.stderr.strip() or result.stdout.strip() or "不明なエラー"
                self.progress.emit(f"変換に失敗しました: {err_text}")
                return

            if not tmp2.exists():
                self.progress.emit("第二の一時ファイルが生成されませんでした。")
                return

            with Image.open(tmp2) as processed:
                width = processed.width
                height = processed.height

                if rows == 0 or cols == 0:
                    self.progress.emit("分割レイアウトが空です。")
                    return

                padded_w = ((width + cols - 1) // cols) * cols
                padded_h = ((height + rows - 1) // rows) * rows
                if padded_w != width or padded_h != height:
                    padded = Image.new(processed.mode, (padded_w, padded_h))
                    padded.paste(processed, (0, 0))
                    processed = padded
                    width = padded_w
                    height = padded_h

                base_w = width // cols
                base_h = height // rows

                current_num = self.start_num
                idx = 0
                for r in range(rows):
                    for c in range(cols):
                        if idx >= len(images):
                            break
                        left = base_w * c
                        right = base_w * (c + 1)
                        top = base_h * r
                        bottom = base_h * (r + 1)
                        part = processed.crop((left, top, right, bottom))
                        number_str = f"{current_num:03d}"
                        output_path = f"{self.output_dir}{number_str}_{self.name_part}.png"
                        part.save(output_path)
                        self.progress.emit(f"出力: {output_path}")
                        current_num += 5
                        idx += 1

            self.progress.emit("1スプレッドシート処理方式が完了しました。")
        finally:
            for path in (tmp1, tmp2):
                try:
                    if path.exists():
                        path.unlink()
                except Exception:
                    # 後片付け失敗は致命的でないので無視する
                    pass


class FileListWidget(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        # Allow selecting only one item at a time
        self.setSelectionMode(QListWidget.SingleSelection)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                if path:
                    self.add_path(path)
            event.acceptProposedAction()
        else:
            event.ignore()

    def add_path(self, path: str):
        # Avoid duplicates to keep order predictable
        existing = [self.item(i).text() for i in range(self.count())]
        if path not in existing:
            self.addItem(path)


class AutoPixelSnapper(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("pixel-snapper-batch")
        self.resize(800, 600)
        self._build_ui()
        self._load_config()
        self.worker_thread = None
        self.worker = None

    def _build_ui(self):
        layout = QVBoxLayout()

        grid = QGridLayout()
        row = 0

        # ① Pixel Snapper path
        grid.addWidget(QLabel("① Pixel Snapper インストールフォルダ"), row, 0)
        self.pixel_path = QLineEdit()
        grid.addWidget(self.pixel_path, row, 1)
        browse_pixel = QPushButton("参照")
        browse_pixel.clicked.connect(self._browse_pixel_path)
        grid.addWidget(browse_pixel, row, 2)
        row += 1

        # ② output folder
        grid.addWidget(QLabel("② 出力フォルダ"), row, 0)
        self.output_dir = QLineEdit()
        grid.addWidget(self.output_dir, row, 1)
        browse_output = QPushButton("参照")
        browse_output.clicked.connect(self._browse_output_dir)
        grid.addWidget(browse_output, row, 2)
        row += 1

        # ③ file name partial
        grid.addWidget(QLabel("③ 出力ファイル名のテキスト部分"), row, 0)
        self.name_part = QLineEdit()
        grid.addWidget(self.name_part, row, 1)
        row += 1

        # ⑧ processing mode
        grid.addWidget(QLabel("処理方式"), row, 0)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["1スプレッドシート処理方式", "個別方式(非推奨)"])
        grid.addWidget(self.mode_combo, row, 1)
        row += 1

        # ④ starting number
        grid.addWidget(QLabel("④ 出力接頭辞の開始番号"), row, 0)
        self.start_number = QLineEdit("5")
        grid.addWidget(self.start_number, row, 1)
        row += 1

        # ⑤ list box with controls
        grid.addWidget(QLabel("⑤ 変換する画像ファイル一覧 (ドラッグ＆ドロップ可)\n※背景を透明にしたものを指定することを推奨\n1スプレッドシート方式の場合は幅と高さを揃えること"), row, 0)
        list_layout = QHBoxLayout()
        self.file_list = FileListWidget()
        list_layout.addWidget(self.file_list, 1)
        buttons_layout = QVBoxLayout()
        self.up_button = QPushButton("上へ")
        self.down_button = QPushButton("下へ")
        self.up_button.clicked.connect(lambda: self._move_selected(-1))
        self.down_button.clicked.connect(lambda: self._move_selected(1))
        buttons_layout.addWidget(self.up_button)
        buttons_layout.addWidget(self.down_button)
        buttons_layout.addStretch()
        list_layout.addLayout(buttons_layout)
        grid.addLayout(list_layout, row, 1, 1, 2)
        row += 1

        layout.addLayout(grid)

        # Delete shortcut
        QShortcut(QKeySequence.Delete, self, activated=self._delete_selected)

        # ⑥ error box
        layout.addWidget(QLabel("⑥ メッセージ"))
        self.message_box = QTextEdit()
        self.message_box.setReadOnly(True)
        layout.addWidget(self.message_box)

        # ⑦ execute button
        self.run_button = QPushButton("⑦ 実行")
        self.run_button.clicked.connect(self.run_conversion)
        layout.addWidget(self.run_button)

        self.setLayout(layout)

    def _browse_pixel_path(self):
        directory = QFileDialog.getExistingDirectory(self, "Pixel Snapper フォルダ選択")
        if directory:
            self.pixel_path.setText(directory)

    def _browse_output_dir(self):
        directory = QFileDialog.getExistingDirectory(self, "出力フォルダ選択")
        if directory:
            self.output_dir.setText(directory)

    def _delete_selected(self):
        row = self.file_list.currentRow()
        if row >= 0:
            self.file_list.takeItem(row)

    def _move_selected(self, delta: int):
        row = self.file_list.currentRow()
        if row < 0:
            return
        new_row = row + delta
        if new_row < 0 or new_row >= self.file_list.count():
            return
        item = self.file_list.takeItem(row)
        self.file_list.insertItem(new_row, item)
        self.file_list.setCurrentRow(new_row)

    def append_message(self, text: str):
        current = self.message_box.toPlainText()
        if current:
            new_text = current + "\n" + text
        else:
            new_text = text
        self.message_box.setPlainText(new_text)

    def _load_config(self):
        if CONFIG_FILE.exists():
            try:
                data = json.loads(CONFIG_FILE.read_text())
                pixel = data.get("pixel_snapper_path")
                if pixel:
                    self.pixel_path.setText(pixel)
            except Exception:
                # Ignore malformed config
                pass

    def _save_config(self):
        try:
            CONFIG_FILE.write_text(json.dumps({"pixel_snapper_path": self.pixel_path.text().strip()}))
        except Exception:
            # Non-fatal
            pass

    def closeEvent(self, event):
        self._save_config()
        return super().closeEvent(event)

    def run_conversion(self):
        self.message_box.clear()
        self._save_config()

        pixel_dir = self.pixel_path.text().strip()
        output_dir = self.output_dir.text().strip()
        name_part = self.name_part.text().strip()

        # ⑥-1 existence checks
        if not pixel_dir:
            self.append_message("Pixel Snapperフォルダが指定されていません。")
            return
        if not os.path.isdir(pixel_dir):
            self.append_message(f"フォルダが存在しません: {pixel_dir}")
            return
        if not output_dir:
            self.append_message("出力フォルダが指定されていません。")
            return
        if not os.path.isdir(output_dir):
            self.append_message(f"出力フォルダが存在しません: {output_dir}")
            return

        files = [self.file_list.item(i).text() for i in range(self.file_list.count())]
        if not files:
            self.append_message("画像ファイルが指定されていません。")
            return
        for f in files:
            if not os.path.isfile(f):
                self.append_message(f"画像ファイルが存在しません: {f}")
                return

        # ⑥-2 name part non-empty
        if len(name_part) < 1:
            self.append_message("出力ファイル名のテキスト部分を入力してください。")
            return

        # ② trailing backslash handling
        if not output_dir.endswith("\\"):
            output_dir = output_dir + "\\"
            self.output_dir.setText(output_dir)

        # start number
        try:
            start_num = int(self.start_number.text().strip() or "0")
        except ValueError:
            self.append_message("開始番号は整数で入力してください。")
            return

        mode = self.mode_combo.currentText()

        # 非同期実行のセットアップ
        self.run_button.setEnabled(False)
        self.run_button.setText("実行中...")

        self.worker_thread = QThread(self)
        self.worker = ConversionWorker(pixel_dir, output_dir, name_part, files, start_num, mode)
        self.worker.moveToThread(self.worker_thread)

        self.worker.progress.connect(self.append_message)
        self.worker.finished.connect(self._on_run_finished)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)
        self.worker_thread.finished.connect(self._clear_worker_refs)

        self.worker_thread.started.connect(self.worker.run)
        self.worker_thread.start()

    def _clear_worker_refs(self):
        self.worker_thread = None
        self.worker = None

    def _on_run_finished(self):
        self.run_button.setEnabled(True)
        self.run_button.setText("⑥ 実行")
        QMessageBox.information(self, "完了", "変換処理が終了しました。")


def main():
    app = QApplication(sys.argv)
    window = AutoPixelSnapper()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
