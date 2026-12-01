"""The gagoo desktop window. Its own window, not a browser tab and not Tk."""

from __future__ import annotations

import sys
from typing import List, Optional

from desktop import DesktopHub
from paths import OLLAMA_HOST
from session import ChatSession

# Bluey party. https://www.color-hex.com/color-palette/98219
NAVY = "#30598a"
SKY = "#72bfed"
CREAM = "#e4dcbd"
PEACH = "#f1b873"
ORANGE = "#e27a37"

STYLE = """
QMainWindow, QWidget {{
    background: {cream};
    color: {navy};
    font-family: "{ui}";
    font-size: 14px;
}}
QWidget#sidebar {{ background: {sky}; }}
QLabel#section {{
    background: {sky};
    color: {navy};
    font-family: "{ui}";
    font-size: 12px;
    font-weight: 600;
    padding: 6px 2px 2px 2px;
}}
QLabel#status {{
    background: {peach};
    color: {navy};
    font-family: "{ui}";
    font-size: 12px;
    padding: 6px 12px;
}}
QLabel#promptlabel {{
    background: transparent;
    color: {navy};
    font-family: "{ui}";
    font-size: 12px;
    font-weight: 600;
    padding: 0 2px 2px 2px;
}}
QListWidget, QTreeWidget {{
    background: {cream};
    color: {navy};
    border: none;
    border-radius: 6px;
}}
QTreeWidget::item:selected {{
    background: {peach};
    color: {navy};
}}
QListWidget::item:selected {{
    background: transparent;
    color: {navy};
}}
QComboBox, QMenu {{
    background: {cream};
    color: {navy};
    border: 2px solid {navy};
    border-radius: 6px;
    padding: 4px 8px;
}}
QMenu::item:selected {{
    background: {peach};
    color: {navy};
}}
QPlainTextEdit#log {{
    background: {cream};
    color: {navy};
    border: none;
    font-family: "{ui}";
    font-size: 15px;
}}
QPlainTextEdit#editor {{
    background: {cream};
    color: {navy};
    border: none;
    font-family: "{mono}";
    font-size: 13px;
}}
QPlainTextEdit#prompt {{
    background: {peach};
    color: {navy};
    border: 4px solid {orange};
    border-radius: 8px;
    padding: 8px;
    font-family: "{ui}";
    font-size: 15px;
}}
QPushButton {{
    background: {navy};
    color: {cream};
    border: none;
    border-radius: 6px;
    padding: 8px 12px;
    font-family: "{ui}";
    font-size: 14px;
}}
QPushButton#send {{
    background: {orange};
    color: {navy};
    font-weight: 700;
    padding: 8px 18px;
}}
QPushButton#chatx {{
    background: transparent;
    color: {navy};
    font-weight: 700;
    padding: 0 6px;
    border-radius: 4px;
}}
QPushButton#chatx:hover {{
    background: {orange};
}}
"""


def font_families() -> tuple:
    """UI face for the window, and a mono face for the file editor."""
    from PySide6.QtGui import QFontDatabase

    installed = set(QFontDatabase.families())

    def pick(names: tuple, fallback: str) -> str:
        for name in names:
            if name in installed:
                return name
        return fallback

    ui = pick(("Avenir Next", "Helvetica Neue", "Nimbus Sans", "DejaVu Sans"), "Helvetica")
    mono = pick(("Menlo", "Monaco", "DejaVu Sans Mono"), "Courier")
    return ui, mono


def stylesheet() -> str:
    ui, mono = font_families()
    return STYLE.format(
        navy=NAVY,
        sky=SKY,
        cream=CREAM,
        peach=PEACH,
        orange=ORANGE,
        ui=ui,
        mono=mono,
    )


def run_qt(
    session: ChatSession,
    model: str,
    notices: Optional[List[str]] = None,
    session_factory: Optional[object] = None,
) -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print(
            "The desktop window needs PySide6.\n"
            "From this repo: .venv/bin/python3 -m pip install 'PySide6>=6.6,<6.10'",
            file=sys.stderr,
        )
        return 1
    from PySide6.QtGui import QFont

    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    ui, _mono = font_families()
    face = QFont(ui)
    face.setPixelSize(14)
    app.setFont(face)
    app.setStyleSheet(stylesheet())
    hub = DesktopHub(
        session,
        model,
        notices=list(notices or []),
        session_factory=session_factory,
    )
    window = open_window(session, model, list(notices or []), hub=hub)
    window.watch_chat()
    window.resize(1100, 700)
    window.show()
    window.raise_()
    window.activateWindow()
    window.prompt.setFocus()
    try:
        return app.exec()
    finally:
        hub.request_stop()


def open_window(session, model, notices, hub=None):
    from PySide6.QtCore import QObject, QSize, Qt, Signal
    from PySide6.QtGui import QColor, QFont, QPalette
    from PySide6.QtWidgets import (
        QApplication,
        QComboBox,
        QFileDialog,
        QHBoxLayout,
        QInputDialog,
        QLabel,
        QMenu,
        QMessageBox,
        QListWidget,
        QListWidgetItem,
        QMainWindow,
        QPlainTextEdit,
        QPushButton,
        QSplitter,
        QTreeWidget,
        QTreeWidgetItem,
        QVBoxLayout,
        QWidget,
    )

    class PromptBox(QPlainTextEdit):
        def __init__(self, submit) -> None:
            super().__init__()
            self._submit = submit
            self.setObjectName("prompt")
            self.setPlaceholderText("Message gagoo…  (/help for commands)")
            self.setFixedHeight(88)
            self._paint()

        def _paint(self) -> None:
            palette = self.palette()
            palette.setColor(QPalette.Base, QColor(PEACH))
            palette.setColor(QPalette.Text, QColor(NAVY))
            self.setPalette(palette)

        def keyPressEvent(self, event) -> None:
            enter = event.key() in (Qt.Key_Return, Qt.Key_Enter)
            if enter and not (event.modifiers() & Qt.ShiftModifier):
                self._submit()
                return
            super().keyPressEvent(event)

    class ChatRow(QWidget):
        def __init__(self, chat_id: str, title: str, active: bool, on_open, on_close, on_menu) -> None:
            super().__init__()
            self._chat_id = chat_id
            self._on_open = on_open
            self._on_menu = on_menu
            self.setObjectName("chatrow")
            self.setProperty("active", bool(active))
            self.setProperty("chatId", chat_id)
            self.setAttribute(Qt.WA_StyledBackground, True)
            bg = PEACH if active else CREAM
            self.setStyleSheet(
                "QWidget#chatrow {{ background: {bg}; }} QLabel {{ background: transparent; color: {navy}; }}".format(
                    bg=bg,
                    navy=NAVY,
                )
            )
            lay = QHBoxLayout(self)
            lay.setContentsMargins(8, 0, 2, 0)
            lay.setSpacing(0)
            label = QLabel(title)
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            label.setToolTip("Chat id: {0}".format(chat_id))
            close = QPushButton("×")
            close.setObjectName("chatx")
            close.setFixedWidth(28)
            close.setCursor(Qt.PointingHandCursor)
            close.clicked.connect(lambda _checked=False, cid=chat_id: on_close(cid))
            lay.addWidget(label, 1)
            lay.addWidget(close)

        def mousePressEvent(self, event) -> None:
            if self._is_context_click(event):
                event.accept()
                self._on_menu(self._chat_id, self._global_pos(event))
                return
            if event.button() != Qt.LeftButton:
                event.ignore()
                return
            event.accept()
            chat_id = self._chat_id
            on_open = self._on_open
            on_open(chat_id)

        def contextMenuEvent(self, event) -> None:
            self._on_menu(self._chat_id, self._global_pos(event))
            event.accept()

        @staticmethod
        def _is_context_click(event) -> bool:
            if event.button() == Qt.RightButton:
                return True
            return bool(
                event.button() == Qt.LeftButton and (event.modifiers() & Qt.ControlModifier)
            )

        @staticmethod
        def _global_pos(event):
            if hasattr(event, "globalPosition"):
                return event.globalPosition().toPoint()
            return event.globalPos()

    class Window(QMainWindow):
        def __init__(self, chat: ChatSession, model_name: str, notes: List[str], hub=None) -> None:
            super().__init__()
            self.hub = hub if hub is not None else DesktopHub(chat, model_name, notices=notes)
            self._pulse = None
            self.setWindowTitle("gagoo")
            self._build()
            self.render(self.hub.state())

        def watch_chat(self) -> None:
            """Repaint when the hidden terminal finishes a turn or opens a chat."""

            class _Pulse(QObject):
                ping = Signal()

            self._pulse = _Pulse(self)
            self._pulse.ping.connect(self._refresh_from_hub)
            self.hub.set_on_change(self._pulse.ping.emit)

        def _refresh_from_hub(self) -> None:
            try:
                state = self.hub.state()
            except Exception:
                return
            self.render(state)

        def closeEvent(self, event) -> None:
            self.hub.request_stop()
            super().closeEvent(event)

        def _build(self) -> None:
            root = QWidget()
            self.setCentralWidget(root)
            outer = QVBoxLayout(root)
            outer.setContentsMargins(0, 0, 0, 0)
            outer.setSpacing(0)

            self.header = QLabel("gagoo")
            self.header.setObjectName("section")
            outer.addWidget(self.header)

            split = QSplitter()
            outer.addWidget(split, 1)

            side = QWidget()
            side.setObjectName("sidebar")
            side.setAttribute(Qt.WA_StyledBackground, True)
            side.setMinimumWidth(260)
            side_lay = QVBoxLayout(side)
            new_chat = QPushButton("New Chat")
            new_chat.clicked.connect(self._new_chat)
            side_lay.addWidget(new_chat)
            side_lay.addWidget(self._label("CHATS"))
            side_lay.addWidget(self._label("Order by"))
            self.order = QComboBox()
            self.order.addItem("Opened", "opened")
            self.order.addItem("Name", "name")
            self.order.addItem("Updated", "updated")
            self.order.currentIndexChanged.connect(self._sort_changed)
            side_lay.addWidget(self.order)
            self.chats = QListWidget()
            self.chats.setMinimumHeight(120)
            self.chats.itemClicked.connect(self._on_chat)
            side_lay.addWidget(self.chats, 1)
            side_lay.addWidget(self._label("FILES"))
            self.tree = QTreeWidget()
            self.tree.setHeaderHidden(True)
            self.tree.itemClicked.connect(self._on_tree)
            side_lay.addWidget(self.tree, 1)
            open_btn = QPushButton("Open existing…")
            open_btn.clicked.connect(self._open_folder)
            clone_btn = QPushButton("Clone repo…")
            clone_btn.clicked.connect(self._clone)
            side_lay.addWidget(open_btn)
            side_lay.addWidget(clone_btn)
            split.addWidget(side)

            main = QWidget()
            main_lay = QVBoxLayout(main)
            main_lay.setContentsMargins(0, 0, 0, 0)
            self.editor_bar = QWidget()
            bar = QHBoxLayout(self.editor_bar)
            self.editor_title = QLabel("")
            self.editor_title.setObjectName("section")
            bar.addWidget(self.editor_title, 1)
            save = QPushButton("Save")
            save.clicked.connect(self._save)
            close = QPushButton("Close")
            close.clicked.connect(self._close_file)
            bar.addWidget(save)
            bar.addWidget(close)
            main_lay.addWidget(self.editor_bar)
            _ui, mono = font_families()
            editor_font = QFont(mono)
            editor_font.setPixelSize(13)
            self.editor = QPlainTextEdit()
            self.editor.setObjectName("editor")
            self.editor.setFont(editor_font)
            main_lay.addWidget(self.editor, 2)
            self.editor_bar.hide()
            self.editor.hide()

            self.log = QPlainTextEdit()
            self.log.setObjectName("log")
            self.log.setReadOnly(True)
            main_lay.addWidget(self.log, 3)

            ask = QWidget()
            ask_lay = QVBoxLayout(ask)
            ask_lay.setContentsMargins(12, 8, 12, 8)
            row = QHBoxLayout()
            row.setSpacing(8)
            prompt_col = QVBoxLayout()
            prompt_col.setSpacing(2)
            prompt_col.setContentsMargins(0, 0, 0, 0)
            ask_label = QLabel("Type here")
            ask_label.setObjectName("promptlabel")
            prompt_col.addWidget(ask_label)
            self.prompt = PromptBox(self._send)
            prompt_col.addWidget(self.prompt)
            row.addLayout(prompt_col, 1)
            send = QPushButton("Send")
            send.setObjectName("send")
            send.clicked.connect(self._send)
            row.addWidget(send, 0, Qt.AlignBottom)
            ask_lay.addLayout(row)
            main_lay.addWidget(ask)
            split.addWidget(main)
            split.setStretchFactor(1, 1)

            self.status = QLabel("")
            self.status.setObjectName("status")
            outer.addWidget(self.status)

        def _label(self, text: str) -> QLabel:
            label = QLabel(text)
            label.setObjectName("section")
            return label

        def render(self, state: dict) -> None:
            self.header.setText("gagoo {0}    {1}".format(state.get("version") or "", state.get("model") or ""))
            bits = [state.get("status") or "", "ollama " + (state.get("ollama") or OLLAMA_HOST)]
            if state.get("busy"):
                bits.append("thinking…")
            self.status.setText("    ".join(bit for bit in bits if bit))
            self._sync_sort(str(state.get("sort") or "opened"))
            self.chats.blockSignals(True)
            self.chats.clear()
            active_row = 0
            for index, row in enumerate(state.get("chats") or []):
                chat_id = row.get("id") or ""
                title = row.get("title") or "New chat"
                active = bool(row.get("active"))
                if active:
                    title = "●  " + title
                    active_row = index
                item = QListWidgetItem()
                item.setData(Qt.UserRole, chat_id)
                item.setSizeHint(QSize(240, 34))
                self.chats.addItem(item)
                self.chats.setItemWidget(
                    item,
                    ChatRow(
                        chat_id,
                        title,
                        active,
                        self._open_chat,
                        self._close_chat,
                        self._chat_menu,
                    ),
                )
            if self.chats.count():
                self.chats.setCurrentRow(active_row)
            self.chats.blockSignals(False)
            self.tree.clear()
            for root in state.get("tree") or []:
                top = QTreeWidgetItem([root.get("id") or ""])
                self.tree.addTopLevelItem(top)
                self._fill_tree(top, root.get("id") or "", root, "")
                top.setExpanded(True)
            parts = []
            for line in state.get("lines") or []:
                kind = line.get("kind")
                text = line.get("text") or ""
                if kind == "you":
                    parts.append("you> " + text)
                elif kind == "gagoo":
                    parts.append("gagoo> " + text)
                else:
                    parts.append(text)
            self.log.setPlainText("\n\n".join(parts))
            bar = self.log.verticalScrollBar()
            bar.setValue(bar.maximum())
            opened = state.get("file")
            if opened:
                self.editor_bar.show()
                self.editor.show()
                self.editor_title.setText("{0}/{1}".format(opened.get("repo"), opened.get("path")))
                if not self.editor.hasFocus():
                    self.editor.setPlainText(opened.get("text") or "")
                self.editor.setReadOnly(bool(opened.get("locked")))
            else:
                self.editor_bar.hide()
                self.editor.hide()

        def _fill_tree(self, parent, repo: str, node: dict, prefix: str) -> None:
            for name in node.get("files") or []:
                rel = "{0}/{1}".format(prefix, name) if prefix else name
                item = QTreeWidgetItem([name])
                item.setData(0, Qt.UserRole, (repo, rel))
                parent.addChild(item)
            dirs = node.get("dirs") or {}
            for name in sorted(dirs):
                rel = "{0}/{1}".format(prefix, name) if prefix else name
                item = QTreeWidgetItem([name + "/"])
                parent.addChild(item)
                self._fill_tree(item, repo, dirs[name], rel)

        def _new_chat(self) -> None:
            self.render(self.hub.new_chat())

        def _sync_sort(self, mode: str) -> None:
            index = self.order.findData(mode)
            if index < 0:
                index = 0
            self.order.blockSignals(True)
            self.order.setCurrentIndex(index)
            self.order.blockSignals(False)

        def _sort_changed(self, _index: int) -> None:
            mode = self.order.currentData()
            if mode:
                self.render(self.hub.set_sort(str(mode)))

        def _open_chat(self, chat_id: str) -> None:
            if chat_id:
                self.render(self.hub.select_chat(str(chat_id)))

        def _chat_menu(self, chat_id: str, pos) -> None:
            if getattr(self, "_menu_open", False):
                return
            row = self._chat_row_state(chat_id)
            if not row:
                return
            self._menu_open = True
            menu = QMenu(self)
            rename = menu.addAction("Rename…")
            copy_id = menu.addAction("Copy chat id")
            info = menu.addAction("Chat info…")
            try:
                chosen = menu.exec(pos)
            finally:
                self._menu_open = False
            if chosen == rename:
                self._rename_chat(chat_id, str(row.get("title") or ""))
            elif chosen == copy_id:
                QApplication.clipboard().setText(chat_id)
            elif chosen == info:
                self._show_chat_info(row)

        def _chat_row_state(self, chat_id: str):
            for row in self.hub.state().get("chats") or []:
                if row.get("id") == chat_id:
                    return row
            return None

        def _rename_chat(self, chat_id: str, current: str) -> None:
            text, ok = QInputDialog.getText(self, "Rename chat", "Name", text=current)
            if not ok:
                return
            self.render(self.hub.rename_chat(chat_id, str(text)))

        def _show_chat_info(self, row: dict) -> None:
            chat_id = str(row.get("id") or "")
            lines = [
                "Chat id: {0}".format(chat_id),
                "Model: {0}".format(row.get("model") or ""),
                "Opened: {0}".format(row.get("created_at") or ""),
                "Updated: {0}".format(row.get("updated_at") or ""),
                "File: .chats/{0}.json".format(chat_id),
            ]
            box = QMessageBox(self)
            box.setWindowTitle("Chat info")
            box.setText("\n".join(lines))
            box.setTextInteractionFlags(Qt.TextSelectableByMouse)
            box.exec()

        def _close_chat(self, chat_id: str) -> None:
            self.render(self.hub.close_chat(chat_id))

        def _on_chat(self, item) -> None:
            chat_id = item.data(Qt.UserRole)
            if chat_id:
                self.render(self.hub.select_chat(str(chat_id)))

        def _on_tree(self, item, _column) -> None:
            data = item.data(0, Qt.UserRole)
            if not data:
                return
            repo, rel = data
            self.render(self.hub.open_file(str(repo), str(rel)))

        def _save(self) -> None:
            opened = (self.hub.state().get("file") or {})
            if not opened or opened.get("locked"):
                return
            self.render(
                self.hub.save_file(
                    str(opened.get("repo") or ""),
                    str(opened.get("path") or ""),
                    self.editor.toPlainText(),
                )
            )

        def _close_file(self) -> None:
            self.render(self.hub.close_file())

        def _open_folder(self) -> None:
            path = QFileDialog.getExistingDirectory(self, "Open existing checkout")
            if path:
                self.render(self.hub.open_folder(path))

        def _clone(self) -> None:
            url, ok = QInputDialog.getText(self, "Clone repository", "Git URL")
            if not ok or not str(url).strip():
                return
            dest = QFileDialog.getExistingDirectory(self, "Clone into folder")
            if dest:
                self.render(self.hub.clone(str(url).strip(), dest))

        def _send(self) -> None:
            if self.hub.state().get("busy"):
                return
            text = self.prompt.toPlainText()
            self.prompt.clear()
            self.render(self.hub.arm(text))

    return Window(session, model, notices, hub=hub)
