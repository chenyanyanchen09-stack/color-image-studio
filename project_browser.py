"""文件夹浏览和项目保存对话框。"""
from datetime import datetime
from weakref import ref
from PyQt5 import sip
from zipfile import BadZipFile
from pathlib import Path

from PyQt5 import QtCore as core, QtGui as gui, QtWidgets as qt

from colors import SPACES
from styles import scaled_style
from navigation import FolderPage, Navigation, PageZoom, PopupMenu, recent_pages
from project_store import available_name, valid_name

Qt = core.Qt


class SheetCombo(qt.QComboBox):
    """对话框内的下拉列表使用独立的透明窗口。"""
    def __init__(self):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)

    def showPopup(self):
        if not self.count():
            return
        menu = PopupMenu(self)
        menu.setMinimumWidth(self.width())
        for index in range(self.count()):
            text = self.itemText(index)
            label = menu.fontMetrics().elidedText(text, Qt.ElideMiddle, self.width() - 56)
            action = menu.addAction(label.replace("&", "&&"))
            action.setData(index)
            action.setToolTip(text)
        menu.setToolTipsVisible(True)
        menu.triggered.connect(lambda action: self.setCurrentIndex(action.data()))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.mapToGlobal(core.QPoint(0, self.height() + 4)))
        if self.currentIndex() >= 0:
            menu.setActiveAction(menu.actions()[self.currentIndex()])

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = gui.QPainter(self)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.setPen(gui.QPen(gui.QColor("#646b7c"), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 16, self.height() // 2
        painter.drawPolyline(gui.QPolygon([core.QPoint(x - 4, y - 2), core.QPoint(x, y + 2),
                                          core.QPoint(x + 4, y - 2)]))


class Sheet(qt.QDialog):
    def __init__(self, parent, title, width=440):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setWindowTitle(title)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(width)
        self.setStyleSheet("""
            QDialog {background:transparent;}
            QFrame#sheet {background:#fafafb;border:1px solid #e1e2e7;border-radius:14px;}
            QLabel {background:transparent;}
            QLineEdit {padding:0 12px;border:1px solid #dedfe4;border-radius:17px;background:white;min-height:32px;}
            QComboBox {background:white;border:1px solid #dedfe4;border-radius:17px;padding:0 22px 0 12px;min-height:32px;}
            QLineEdit:focus, QComboBox:focus {border-color:#f27865;}
            QComboBox::drop-down {border:none;width:22px;}
            QComboBox::down-arrow {image:none;}
            QTableWidget {border:1px solid #e3e4e8;border-radius:12px;background:white;gridline-color:#eceef1;}
            QHeaderView::section {border:0;background:#f1f2f4;padding:5px;}
            QPushButton {background:#fcfcfd;border:1px solid #e2e3e7;border-radius:16px;padding:0 14px;min-height:30px;}
            QPushButton:hover {background:#edeff2;border-color:#d8dadd;}
            QPushButton:pressed {background:#e7e8ec;}
            QPushButton#close {background:transparent;border:none;font:23px Arial;color:#747989;padding:0;min-height:0;border-radius:12px;}
            QPushButton#close:hover {color:#c93f2c;background:#ffede9;}
            QPushButton#primary, QPushButton#confirm {background:#ffede9;color:#bc3827;border-color:#f9cfc6;}
            QPushButton#primary:hover, QPushButton#confirm:hover {background:#ffdfd8;border-color:#f5b2a6;}
            QPushButton:disabled {background:#f3f3f5;color:#9b9da7;border-color:#e7e7eb;}
        """)
        outer = qt.QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 14)
        sheet = qt.QFrame()
        sheet.setObjectName("sheet")
        shadow = qt.QGraphicsDropShadowEffect(sheet)
        shadow.setBlurRadius(22)
        shadow.setOffset(0, 3)
        shadow.setColor(gui.QColor(32, 36, 45, 74))
        sheet.setGraphicsEffect(shadow)
        outer.addWidget(sheet)
        self.content = layout = qt.QVBoxLayout(sheet)
        layout.setContentsMargins(21, 16, 21, 17)
        layout.setSpacing(7)
        row = qt.QHBoxLayout()
        title = qt.QLabel(self.windowTitle())
        title.setStyleSheet("font-size:18px;")
        row.addWidget(title, 1)
        close = qt.QPushButton("×")
        close.setObjectName("close")
        close.setAccessibleName("关闭")
        close.setFixedSize(24, 24)
        close.clicked.connect(self.reject)
        row.addWidget(close)
        layout.addLayout(row)
        layout.addSpacing(8)

    def showEvent(self, event):
        super().showEvent(event)
        parent = self.parentWidget().window()
        parent = getattr(parent, "page_view", None) or parent
        center = parent.mapToGlobal(parent.rect().center())
        area = (qt.QApplication.screenAt(center) or qt.QApplication.primaryScreen()).availableGeometry()
        self.move(max(area.left(), min(center.x() - self.width() // 2, area.right() - self.width())),
                  max(area.top(), min(center.y() - self.height() // 2, area.bottom() - self.height())))

    def message(self, text):
        message = qt.QLabel(text)
        message.setTextFormat(Qt.PlainText)
        message.setWordWrap(True)
        message.setStyleSheet("line-height:1.5;color:#505563;")
        self.content.addWidget(message)

    def buttons(self, action, *, danger=False, cancel=True, default=False):
        row = qt.QHBoxLayout()
        row.addStretch()
        if cancel:
            back = qt.QPushButton("取消")
            back.clicked.connect(self.reject)
            row.addWidget(back)
        confirm = qt.QPushButton(action)
        confirm.setObjectName("primary" if danger else "confirm")
        confirm.clicked.connect(self.accept)
        row.addWidget(confirm)
        (confirm if default or not cancel else back).setDefault(True)
        self.content.addSpacing(12)
        self.content.addLayout(row)
        return row


def notice(parent, title, text):
    dialog = Sheet(parent, title)
    dialog.message(text)
    dialog.buttons("知道了", cancel=False)
    dialog.exec_()
    dialog.deleteLater()


def ask(parent, title, text, action="确认", *, danger=False):
    dialog = Sheet(parent, title)
    dialog.message(text)
    dialog.buttons(action, danger=danger)
    accepted = dialog.exec_() == qt.QDialog.Accepted
    dialog.deleteLater()
    return accepted


def choose(parent, title, text, options):
    dialog = Sheet(parent, title)
    dialog.message(text)
    combo = SheetCombo()
    combo.addItems(options)
    dialog.content.addWidget(combo)
    dialog.buttons("确认")
    accepted = dialog.exec_()
    value = combo.currentText()
    dialog.deleteLater()
    return value, accepted


class FolderDialog(Sheet):
    def __init__(self, parent, store):
        super().__init__(parent, "新建文件夹", 490)
        self.store = store
        self.result_path = None
        layout = self.content
        caption = qt.QLabel("文件夹名称")
        caption.setObjectName("hint")
        layout.addWidget(caption)
        self.name = qt.QLineEdit()
        self.name.setMaxLength(64)
        self.name.setPlaceholderText("文件夹名称")
        self.name.setFixedHeight(36)
        self.name.selectAll()
        self.name.setFocus()
        layout.addWidget(self.name)
        self.error = qt.QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color:#c93f2c;font-size:13px;")
        self.error.hide()
        layout.addWidget(self.error)
        layout.addSpacing(6)
        rule = qt.QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet("background:#e1e2e7;")
        layout.addWidget(rule)
        layout.addSpacing(6)
        buttons = qt.QHBoxLayout()
        buttons.addStretch()
        cancel = qt.QPushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.confirm = qt.QPushButton("创建")
        self.confirm.setObjectName("confirm")
        self.confirm.setDefault(True)
        self.confirm.clicked.connect(self.submit)
        buttons.addWidget(self.confirm)
        layout.addLayout(buttons)
        self.name.textChanged.connect(self.changed)
        self.name.returnPressed.connect(self.confirm.click)
        self.changed()

    def showEvent(self, event):
        super().showEvent(event)
        self.name.setFocus(Qt.OtherFocusReason)

    def changed(self):
        self.error.hide()
        self.confirm.setEnabled(bool(self.name.text().strip()))

    def submit(self):
        try:
            self.result_path = self.store.create_folder(self.name.text())
        except FileExistsError:
            self.error.setText("已有同名文件夹，请换一个名称。")
        except (ValueError, OSError) as error:
            self.error.setText(str(error))
        else:
            self.accept()
            return
        self.error.show()
        self.name.setFocus()


def new_folder(parent, store):
    dialog = FolderDialog(parent, store)
    dialog.exec_()
    dialog.deleteLater()
    return dialog.result_path


def action_icon(kind):
    image = gui.QPixmap(16, 16)
    image.fill(Qt.transparent)
    painter = gui.QPainter(image)
    painter.setRenderHint(gui.QPainter.Antialiasing)
    painter.setPen(gui.QPen(gui.QColor("#646b7c"), 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    lines = {
        "download": [(8, 2, 8, 10), (5, 7, 8, 10), (8, 10, 11, 7),
                     (2, 10, 2, 14), (2, 14, 14, 14), (14, 14, 14, 10)],
        "rename": [(2, 5, 2, 14), (2, 14, 12, 14), (12, 14, 12, 9),
                   (2, 5, 7, 5), (5, 11, 13, 3), (5, 11, 5, 9), (5, 9, 12, 2)],
        "pin": [(2, 14, 7, 9), (4, 6, 10, 12), (4, 6, 8, 6), (8, 6, 11, 3),
                (10, 2, 14, 6), (13, 5, 10, 8), (10, 8, 10, 12)],
        "move": [(1, 13, 1, 3), (1, 3, 6, 3), (6, 3, 8, 5), (8, 5, 15, 5),
                 (15, 5, 15, 13), (15, 13, 1, 13)],
        "archive": [(2, 3, 14, 3), (14, 3, 14, 6), (14, 6, 2, 6), (2, 6, 2, 3),
                    (3, 6, 3, 14), (3, 14, 13, 14), (13, 14, 13, 6), (6, 9, 10, 9)],
        "trash": [(2, 4, 14, 4), (6, 4, 6, 2), (6, 2, 10, 2), (10, 2, 10, 4),
                  (3, 5, 4, 14), (4, 14, 12, 14), (12, 14, 13, 5), (7, 7, 7, 11), (9, 7, 9, 11)],
    }
    for line in lines[kind]:
        painter.drawLine(*line)
    painter.end()
    return gui.QIcon(image)


class FolderNameEdit(qt.QLineEdit):
    """快捷列表和文件夹卡片共用的名称编辑框。"""
    def __init__(self, owner, folder, status):
        super().__init__(folder.name)
        self.owner = owner
        self.folder = folder
        self.status = status
        self.detail = status.text()
        self.setObjectName("folderName")
        self.setAccessibleName("重命名文件夹")
        self.setMaxLength(64)
        self.setFixedHeight(28)
        self.setStyleSheet("""
            QLineEdit {background:white;padding:2px 7px;border:1px solid #ef624f;
                       border-radius:14px;selection-background-color:#f27865;selection-color:white;}
        """)
        self.textChanged.connect(self.clear_error)
        self.editingFinished.connect(self.submit)

    def clear_error(self):
        self.status.setText(self.detail)
        self.status.setStyleSheet("")
        self.status.setVisible(bool(self.detail))

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.owner.finish_rename(self.folder)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.submit()
        else:
            super().keyPressEvent(event)

    def submit(self):
        if self.owner.rename_edit is not self:
            return
        studio = self.owner.studio
        try:
            name = valid_name(self.text())
            studio.folder_menu.prepare_move(self.folder)
            target = studio.store.relocate(self.folder, self.folder.parent, name)
        except FileExistsError:
            message = "已有同名文件夹，请换一个名称。"
        except (ValueError, OSError) as error:
            message = str(error)
        else:
            studio.folder_moved(self.folder, target)
            self.owner.finish_rename(target)
            return
        self.status.setStyleSheet("color:#c93f2c;font-size:13px;")
        self.status.setWordWrap(True)
        self.status.setText(message)
        self.status.show()
        self.setFocus(Qt.OtherFocusReason)
        self.selectAll()


class RailLabel(qt.QPushButton):
    """在侧栏图标原位展开文字，点击时沿用原图标的操作。"""
    def __init__(self, button, studio):
        super().__init__(button.accessibleName(), studio)
        self.button = button
        self.setFixedSize(94, 34)
        self.setIcon(button.icon())
        self.setCheckable(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("background:#ffede9;border:1px solid #ffd6cf;color:#c93f2c;border-radius:17px;")
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(self.activate)
        self.hide()

    def activate(self):
        menu = self.parentWidget().folder_menu
        menu.blocked = self.parentWidget().page_point(gui.QCursor.pos())
        self.button.click()

    def expand(self):
        self.setChecked(True)
        self.move(self.button.mapTo(self.parent(), core.QPoint()))
        self.show()
        self.raise_()


class FolderFlyout(qt.QFrame):
    """最大化时嵌入导航栏，普通窗口使用相同的目录列表作为浮层。"""
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.docked = False
        self.menu_open = False
        self.rename_edit = None
        self.rows = {}
        self.row_actions = {}
        self.setObjectName("flyout")
        self.setStyleSheet("""
            QFrame#flyout {background:#ffffff;border:1px solid #e0e1e6;border-radius:18px;}
            QFrame#flyout[docked="true"] {background:transparent;border:0;}
            QScrollArea, QWidget#list, QWidget#row {background:transparent;border:0;}
            QScrollBar:vertical {background:transparent;width:6px;}
            QScrollBar::handle:vertical {background:#d6d8e0;border-radius:3px;min-height:30px;}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0px;}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:transparent;}
            QPushButton {background:transparent;border:0;border-radius:16px;text-align:left;padding:6px 12px;}
            QPushButton:hover {background:#eff0f3;color:#252731;}
            QPushButton[current="true"] {background:#ffede9;color:#c93f2c;}
            QPushButton#more {font:bold 17px Arial;text-align:center;padding:0;}
            QPushButton#more[revealed="false"] {color:transparent;}
        """)
        self.base_style = self.styleSheet()
        self.setFixedWidth(226)
        self.setAttribute(Qt.WA_StyledBackground)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(9, 9, 9, 9)
        layout.setSpacing(2)
        self.create = self.add_button(layout, "＋ 新建文件夹", studio.create_folder)
        self.scroll = qt.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(qt.QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll)
        self.all_button = self.add_button(layout, "所有文件夹", lambda: studio.browse(page=FolderPage(None)))
        self.add_button(layout, "已归档", lambda: studio.browse(studio.store.archive))
        self.add_button(layout, "回收站", lambda: studio.browse(studio.store.trash))
        self.save_as = self.add_button(layout, "另存为新项目", studio.save_as)
        self.pill = RailLabel(studio.folder_button, studio)
        self.editor_label = RailLabel(studio.editor_button, studio)
        self.hist_label = RailLabel(studio.hist_button, studio)
        self.hovered = None
        self.blocked = None
        self.hide()
        self.delay = core.QTimer(self, interval=60, singleShot=True)
        self.delay.timeout.connect(self.hide)
        studio.setAttribute(Qt.WA_Hover)
        studio.installEventFilter(self)
        self.watcher = core.QFileSystemWatcher(self)
        self.refresh_timer = core.QTimer(self, interval=80, singleShot=True)
        self.refresh_timer.timeout.connect(self.populate)
        self.watcher.directoryChanged.connect(self.invalidate)
        self.populate()

    def add_button(self, layout, text, action):
        button = qt.QPushButton(text)
        button.setCursor(Qt.PointingHandCursor)
        button.setFixedHeight(self.studio.px(34))
        button.clicked.connect(self.close_labels)
        button.clicked.connect(lambda: action())
        layout.addWidget(button)
        return button

    def invalidate(self):
        self.refresh_timer.start()

    def prepare_move(self, folder):
        # Windows 上目录监视句柄会阻止父文件夹改名或迁移。
        paths = [path for path in self.watcher.directories() if Path(path).is_relative_to(folder)]
        if paths:
            self.watcher.removePaths(paths)
            self.invalidate()

    def eventFilter(self, obj, event):
        if event.type() == core.QEvent.HoverMove:
            self.track_pointer(event.pos())
        elif event.type() in (core.QEvent.Resize, core.QEvent.WindowDeactivate, core.QEvent.HoverLeave):
            self.blocked = None
            if self.rename_edit is None and not self.menu_open and not qt.QApplication.activePopupWidget():
                self.close_labels()
        return super().eventFilter(obj, event)

    def close_labels(self):
        if self.menu_open:
            return
        self.editor_label.hide()
        self.hist_label.hide()
        if not self.docked:
            self.hide()

    def begin_options(self):
        self.delay.stop()
        self.menu_open = True

    def end_options(self):
        self.menu_open = False

    def set_docked(self, docked):
        if docked == self.docked:
            return
        self.docked = docked
        self.delay.stop()
        self.blocked = None
        self.pill.hide()
        self.setProperty("docked", docked)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update_scale()
        self.setSizePolicy(qt.QSizePolicy.Fixed, qt.QSizePolicy.Fixed)
        for button in (self.studio.editor_button, self.studio.hist_button, self.studio.folder_button):
            button.setText(button.accessibleName() if docked else "")
        self.studio.folder_toggle.setVisible(docked)
        if docked:
            self.studio.rail.insertWidget(self.studio.rail.count() - 1, self, 0, Qt.AlignTop)
            self.toggle_tree(self.studio.folder_toggle.isChecked())
        else:
            self.studio.rail.removeWidget(self)
            self.hide()
        self.update_size()
        self.sync_selection()

    def update_scale(self):
        px = self.studio.px
        style = scaled_style(self.base_style, self.studio.scale)
        if self.styleSheet() != style:
            self.setStyleSheet(style)
        self.setFixedWidth(px(194 if self.docked else 226))
        margin = 0 if self.docked else px(9)
        self.layout().setContentsMargins(margin, margin, margin, margin)
        self.layout().setSpacing(px(2))
        for button in (self.studio.editor_button, self.studio.hist_button, self.studio.folder_button):
            width = 160 if button is self.studio.folder_button else 194
            button.setFixedWidth(px(width if self.docked else 44))
            button.setStyleSheet(f"QPushButton#rail {{text-align:left;padding-left:{px(12)}px;}}"
                                 if self.docked else "")
        for label in (self.editor_label, self.pill, self.hist_label):
            label.setFixedSize(px(94), px(34))
            label.setIconSize(label.button.iconSize())
        for button in self.findChildren(qt.QPushButton, options=Qt.FindDirectChildrenOnly):
            button.setFixedHeight(px(34))
        for row, _, name, more, _ in self.rows.values():
            name.setProperty("docked", None)
            name.setFixedHeight(px(34))
            more.setFixedSize(px(32), px(32))
        self.update_size()

    def toggle_tree(self, expanded):
        toggle = self.studio.folder_toggle
        toggle.setToolTip("收起目录" if expanded else "展开目录")
        if self.docked:
            self.setVisible(expanded)
            if expanded:
                self.sync_selection()

    def sync_selection(self):
        current = self.studio.browser.folder if self.studio.browser.isVisible() else None
        for path, (_, _, button, _, _) in self.rows.items():
            selected = current == path
            if button.property("current") != selected:
                button.setProperty("current", selected)
                button.style().unpolish(button)
                button.style().polish(button)
            if selected and self.isVisible():
                self.scroll.ensureWidgetVisible(button, 0, 0)

    def track_pointer(self, point):
        if self.menu_open or self.rename_edit is not None or qt.QApplication.activePopupWidget():
            return
        # 以页面坐标判断命中，避免悬停标签覆盖图标时重复触发进入和离开。
        labels = () if self.docked else (self.editor_label, self.pill, self.hist_label)
        active = next((label for label in labels if label.button.isEnabled() and
                       (label.button.geometry().contains(point) or
                        (label.isVisible() and label.geometry().contains(point)))), None)
        if self.blocked is not None:
            if (self.blocked - point).manhattanLength() <= 2:
                return
            self.blocked = None
        inside = self.isVisible() and self.geometry().contains(point)
        if self.docked:
            self.delay.stop()
        elif active is self.pill or inside:
            self.delay.stop()
            if not self.isVisible():
                self.open_list()
        elif active or not self.isVisible():
            self.hide()
        elif not self.delay.isActive():
            self.delay.start()
        for label in (self.editor_label, self.hist_label):
            if active is label and not label.isVisible():
                label.expand()
            elif active is not label:
                label.hide()
        child = self.childAt(self.mapFromParent(point)) if inside else None
        button = child if isinstance(child, qt.QPushButton) else None
        self.set_hovered(button)

    def set_hovered(self, button):
        if self.hovered is button:
            return
        previous = self.hovered
        self.hovered = button
        for target, hovered in ((previous, False), (button, True)):
            if target is not None:
                target.setAttribute(Qt.WA_UnderMouse, hovered)
                target.update()
        old_action = self.row_actions.get(previous)
        new_action = self.row_actions.get(button)
        if old_action is not new_action:
            for more, revealed in ((old_action, False), (new_action, True)):
                if more is not None:
                    more.setProperty("revealed", revealed)
                    more.style().unpolish(more)
                    more.style().polish(more)

    def hideEvent(self, event):
        self.rename_edit = None
        self.delay.stop()
        self.set_hovered(None)
        self.pill.hide()
        super().hideEvent(event)

    def open_list(self):
        if self.docked:
            self.studio.folder_toggle.setChecked(True)
            return
        self.editor_label.hide()
        self.update_size()
        pos = self.studio.folder_button.mapTo(self.studio, core.QPoint())
        visible = self.studio.visible_rect()
        x = min(pos.x() + self.pill.width() - 1, visible.right() - self.width() - 4)
        y = min(pos.y() - 5, visible.bottom() - self.height() - 4)
        self.move(max(visible.left() + 4, x), max(visible.top() + 4, y))
        self.show()
        self.raise_()
        self.pill.expand()

    def populate(self):
        if self.rename_edit is not None:
            return
        try:
            folders = list(self.studio.store.all_folders())
        except OSError as error:
            notice(self.studio, "读取文件夹失败", str(error))
            return
        paths = {str(self.studio.store.root), *map(str, folders)}
        watched = set(self.watcher.directories())
        if watched - paths:
            self.watcher.removePaths(list(watched - paths))
        if paths - watched:
            self.watcher.addPaths(list(paths - watched))
        if self.scroll.widget() is not None and list(self.rows) == folders and all(
                self.studio.store.pinned(path) == (not self.rows[path][2].icon().isNull()) for path in folders):
            return
        self.set_hovered(None)
        self.row_actions.clear()
        self.rows.clear()
        items = qt.QWidget()
        items.setObjectName("list")
        layout = qt.QVBoxLayout(items)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        for folder in folders:
            row = qt.QWidget()
            row.setObjectName("row")
            line = qt.QVBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(1)
            controls = qt.QHBoxLayout()
            controls.setSpacing(1)
            line.addLayout(controls)
            text = self.studio.store.label(folder)
            name = self.add_button(controls, "", lambda path=folder: self.studio.browse(path))
            name.setToolTip(text)
            name.setMinimumWidth(0)
            if self.studio.store.pinned(folder):
                name.setIcon(action_icon("pin"))
            more = qt.QPushButton("···")
            more.setObjectName("more")
            more.setProperty("revealed", False)
            more.setToolTip("文件夹操作")
            more.setAccessibleName("文件夹操作")
            more.setFixedSize(self.studio.px(32), self.studio.px(32))
            more.setCursor(Qt.PointingHandCursor)
            more.clicked.connect(lambda checked, path=folder, anchor=more: manage_folder(self.studio, path, anchor))
            controls.addWidget(more)
            status = qt.QLabel()
            status.hide()
            line.addWidget(status)
            self.rows[folder] = (row, controls, name, more, status)
            self.row_actions[name] = self.row_actions[more] = more
            layout.addWidget(row)
        old = self.scroll.takeWidget()
        if old:
            old.deleteLater()
        self.scroll.setWidget(items)
        self.update_size()
        self.sync_selection()

    def update_size(self):
        self.save_as.setVisible(not self.docked and self.studio.project is not None)
        self.all_button.setVisible(not self.docked)
        self.scroll.setVisible(bool(self.rows))
        available = self.studio.visible_rect().height() - self.studio.px(262 if self.docked else 218)
        height = min(self.scroll.widget().sizeHint().height() + 2, max(self.studio.px(40), available))
        if self.scroll.height() != height:
            self.scroll.setFixedHeight(height)
        for path, (row, _, name, _, _) in self.rows.items():
            if name.property("docked") == self.docked:
                continue
            name.setProperty("docked", self.docked)
            depth = len(path.relative_to(self.studio.store.root).parts) - 1
            inset = self.studio.px(min(depth, 4) * 13) if self.docked else 0
            row.layout().setContentsMargins(inset, 0, 0, 0)
            text = path.name if self.docked else name.toolTip()
            elide = Qt.ElideRight if self.docked else Qt.ElideMiddle
            name.setText(name.fontMetrics().elidedText(text, elide,
                                                        self.width() - self.studio.px(94) - inset).replace("&", "&&"))
        self.adjustSize()

    def begin_rename(self, folder):
        self.delay.stop()
        row, controls, name, more, status = self.rows[folder]
        name.hide()
        more.hide()
        edit = self.rename_edit = FolderNameEdit(self, folder, status)
        controls.addWidget(edit, 1)
        self.scroll.ensureWidgetVisible(row, 0, 0)
        edit.setFocus(Qt.OtherFocusReason)
        edit.selectAll()

    def finish_rename(self, target):
        self.rename_edit = None
        self.rows.clear()
        self.populate()
        if target in self.rows:
            self.scroll.ensureWidgetVisible(self.rows[target][0], 0, 0)


def folder_actions(owner, folder, anchor):
    browser = owner if isinstance(owner, Browser) else None
    studio = browser.studio if browser else owner
    store = studio.store
    archived = folder.is_relative_to(store.archive)
    menu = PopupMenu(owner if browser else studio.folder_menu)
    menu.setMinimumWidth(170)
    download = menu.addAction(action_icon("download"), "导出项目 ZIP")
    download.setToolTip("包含子文件夹、项目原图、编辑参数和缩略图")
    targets = {}
    if not archived:
        rename = menu.addAction(action_icon("rename"), "重命名")
        pin = menu.addAction(action_icon("pin"), "取消置顶" if store.pinned(folder) else "置顶")
        move = PopupMenu(menu)
        move.setTitle("迁移至")
        move.setIcon(action_icon("move"))
        menu.addMenu(move)
        if folder.parent != store.root:
            targets[move.addAction("项目库顶层")] = store.root
        for target in store.all_folders():
            if target != folder.parent and not target.is_relative_to(folder):
                text = move.fontMetrics().elidedText(store.label(target), Qt.ElideMiddle, 310)
                targets[move.addAction(text.replace("&", "&&"))] = target
        if not targets:
            move.addAction("暂无可迁移的文件夹").setEnabled(False)
    archive = menu.addAction(action_icon("archive"), "恢复文件夹" if archived else "归档文件夹")
    menu.addSeparator()
    delete = menu.addAction(action_icon("trash"), "删除文件夹")
    position = studio.screen_point(anchor, core.QPoint(anchor.width(), 0))
    flyout = studio.folder_menu
    flyout.begin_options()
    try:
        choice = menu.exec_(position)
    finally:
        flyout.end_options()
        menu.deleteLater()
    if choice is None:
        return
    if choice == delete:
        core.QTimer.singleShot(0, lambda: studio.remove_item(folder))
        return
    if not archived and choice == rename:
        (browser or flyout).begin_rename(folder)
        return
    if choice == download:
        directory = core.QStandardPaths.writableLocation(core.QStandardPaths.DownloadLocation)
        path, _ = qt.QFileDialog.getSaveFileName(owner, "下载文件夹",
                                                 str(Path(directory) / (folder.name + ".zip")),
                                                 "ZIP 压缩包 (*.zip)")
        if not path:
            return
        destination = Path(path)
        if destination.suffix.lower() != ".zip":
            destination = Path(path + ".zip")
            if destination.exists() and not ask(
                    owner, "下载文件夹", "目标压缩包已存在，是否覆盖？"):
                return
        if studio.run_task(owner, "正在导出项目 ZIP", lambda task: store.download(folder, destination, task)):
            notice(owner, "导出完成", str(destination))
        return
    if choice == archive:
        if not archived and not ask(
                owner, "归档文件夹", f"将“{folder.name}”及其子文件夹移至已归档？\n可在“已归档”中恢复。"
        ):
            return
        if archived:
            try:
                target = store.restore_folder(folder)
            except FileExistsError:
                options = [store.root, *store.all_folders()]
                labels = ["项目库顶层", *[store.label(p) for p in options[1:]]]
                choice, ok = choose(owner, "同名文件夹", "选择其他恢复位置", labels)
                if not ok:
                    return
                target = store.restore_folder(folder, options[labels.index(choice)])
        else:
            studio.folder_menu.prepare_move(folder)
            target = store.archive_folder(folder)
    elif not archived and choice == pin:
        store.toggle_pin(folder)
        target = folder
    elif choice in targets:
        studio.folder_menu.prepare_move(folder)
        target = store.relocate(folder, targets[choice])
    else:
        return
    if target != folder:
        studio.folder_moved(folder, target)
    elif browser:
        browser.reload_page()
    if studio.folder_menu.isVisible():
        core.QTimer.singleShot(0, studio.folder_menu.populate)


def manage_folder(owner, folder, anchor):
    try:
        folder_actions(owner, folder, anchor)
    except FileExistsError:
        notice(owner, "文件夹操作", "目标位置已有同名文件夹，请先重命名。")
    except (OSError, ValueError) as error:
        notice(owner, "文件夹操作", str(error))


class SaveProject(Sheet):
    def __init__(self, studio, folders, name, selected, *, source=None):
        title = "另存版本" if source or studio.project else "保存项目"
        super().__init__(studio, title, 500)
        self.source = source
        self.base_name = name[:64]
        layout = qt.QFormLayout()
        self.content.addLayout(layout)
        layout.setSpacing(12)
        layout.setFormAlignment(Qt.AlignTop)
        layout.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.name = qt.QLineEdit(self.base_name)
        self.name.setFixedHeight(34)
        self.name.setMaxLength(64)
        layout.addRow("项目名称", self.name)
        self.folders = SheetCombo()
        self.folders.setFixedHeight(34)
        self.folders.setSizeAdjustPolicy(qt.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.folders.setMinimumContentsLength(12)
        self.folders.setPlaceholderText("请先新建文件夹")
        for folder in folders:
            self.folders.addItem(studio.store.label(folder), folder)
        if folders:
            self.folders.setCurrentIndex(folders.index(selected) if selected in folders else 0)
        create = qt.QPushButton("＋ 新建文件夹")
        create.setCursor(Qt.PointingHandCursor)
        create.clicked.connect(self.add_folder)
        row = qt.QHBoxLayout()
        row.addWidget(self.folders, 1)
        row.addWidget(create)
        layout.addRow("文件夹", row)
        self.error = qt.QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color:#c93f2c;font-size:13px;")
        self.error.hide()
        self.content.addWidget(self.error)
        self.content.addSpacing(6)
        buttons = qt.QHBoxLayout()
        buttons.addStretch()
        cancel = qt.QPushButton("取消")
        cancel.clicked.connect(self.reject)
        save = qt.QPushButton(title)
        save.setObjectName("primary")
        save.setDefault(True)
        save.clicked.connect(self.save)
        for button in (cancel, save):
            button.setCursor(Qt.PointingHandCursor)
            buttons.addWidget(button)
        self.content.addLayout(buttons)
        self.folders.currentIndexChanged.connect(self.suggest_name)
        self.suggest_name()

    def suggest_name(self):
        folder = self.folders.currentData()
        if not folder or self.name.isModified():
            return
        self.name.setText(available_name(folder, self.base_name))
        self.name.selectAll()

    def add_folder(self):
        folder = new_folder(self, self.parent().store)
        if folder:
            self.folders.addItem(folder.name, folder)
            self.folders.setCurrentIndex(self.folders.count() - 1)

    def save(self):
        try:
            name = valid_name(self.name.text())
            folder = self.folders.currentData()
            if not folder:
                raise ValueError("请先新建文件夹。")
            destination = folder / (name + ".cproj")
            if self.source:
                self.parent().store.copy_version(self.source, destination)
                self.accept()
            elif self.parent().write_project(destination, replace=False):
                self.accept()
        except FileExistsError:
            self.error.setText("此文件夹中已有同名项目，请换一个名称。")
        except (ValueError, OSError, MemoryError) as error:
            self.error.setText(str(error))
        self.error.setVisible(bool(self.error.text()))


class CoverSignals(core.QObject):
    finished = core.pyqtSignal(object)


class CoverJob(core.QRunnable):
    def __init__(self, store, items, signals):
        super().__init__()
        self.store, self.items, self.signals = store, items, signals

    def run(self):
        try:
            pixels = [self.store.thumbnail(item) for item in self.items]
        except (OSError, ValueError, MemoryError, RuntimeError):
            pixels = [b""] * len(self.items)
        self.signals.finished.emit(pixels)


class CoverLoader(core.QObject):
    """一条后台读取队列。已滚出视口的卡片可直接跳过，重复请求合并。"""
    def __init__(self, browser):
        super().__init__(browser)
        self.store = browser.studio.store
        self.signals = CoverSignals()
        self.signals.finished.connect(self.deliver, Qt.QueuedConnection)
        self.pending = {}
        self.active = None

    def request(self, widget, items):
        key = tuple((item.path, item.revision) for item in items)
        widget.cover_key = key
        if not items or all(item.preview == b"" for item in items):
            widget.set_cover(items, [b""] * len(items))
            return
        if self.active and self.active[0] == key:
            self.active[2].append(ref(widget))
        else:
            self.pending.setdefault(key, (items, []))[1].append(ref(widget))
            self.start_next()

    @staticmethod
    def live(key, targets):
        for target in targets:
            widget = target()
            if widget is not None and not sip.isdeleted(widget) and widget.cover_key == key:
                yield widget

    def start_next(self):
        while self.active is None and self.pending:
            key = next(iter(self.pending))
            items, targets = self.pending.pop(key)
            if any(self.live(key, targets)):
                self.active = (key, items, targets)
                core.QThreadPool.globalInstance().start(CoverJob(self.store, items, self.signals))

    @core.pyqtSlot(object)
    def deliver(self, pixels):
        key, items, targets = self.active
        self.active = None
        for widget in self.live(key, targets):
            widget.set_cover(items, pixels)
        self.start_next()


def cover(items, size, mosaic, pixels):
    image = gui.QPixmap(size)
    image.fill(Qt.transparent)
    painter = gui.QPainter(image)
    painter.setRenderHint(gui.QPainter.Antialiasing)
    clip = gui.QPainterPath()
    clip.addRoundedRect(core.QRectF(image.rect()), 7, 7)
    painter.setClipPath(clip)
    painter.fillRect(image.rect(), gui.QColor("#e9eaee"))
    width, height = size.width(), size.height()
    mosaic = mosaic and len(items) != 1
    if mosaic:
        width, height = width // 2 - 1, height // 2 - 1
        if len(items) == 2:
            height = size.height()
        if not items:
            painter.fillRect(width, 0, 2, size.height(), gui.QColor("white"))
            painter.fillRect(0, height, size.width(), 2, gui.QColor("white"))
    for index, (project, data) in enumerate(zip(items, pixels)):
        if not data or not project.preview_size:
            continue
        w, h = project.preview_size
        thumb = gui.QPixmap.fromImage(gui.QImage(data, w, h, w * 3, gui.QImage.Format_RGB888))
        thumb = thumb.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        x, y = (index % 2) * (width + 2), (index // 2) * (height + 2)
        painter.drawPixmap(x, y, thumb, (thumb.width() - width) // 2,
                           (thumb.height() - height) // 2, width, height)
    painter.end()
    return image


class RecentCover(qt.QPushButton):
    def set_cover(self, items, pixels):
        self.setIcon(gui.QIcon(cover(items, self.size(), False, pixels)))


class ProjectCover(qt.QLabel):
    def __init__(self, loader, items, size, mosaic, status=None):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(size)
        self.loader, self.mosaic, self.status = loader, mosaic, status
        self.items = items
        self.cover_key = None

    def paintEvent(self, event):
        if self.items is not None:
            items, self.items = self.items, None
            self.loader.request(self, items[:4] if self.mosaic else items[:1])
        super().paintEvent(event)

    def set_cover(self, items, pixels):
        self.setPixmap(cover(items, self.size(), self.mosaic, pixels))
        if self.status is not None and not self.mosaic and pixels and not pixels[0]:
            self.status.setText("缩略图损坏 · 右键修复" if items[0].settings else "项目无法读取 · 右键定位")
            for action in qt.QWidget.actions(self.parentWidget()):
                action.setVisible(True)


def parameter_text(settings):
    if settings is None:
        return "参数不可用", "请检查项目文件"
    hue, saturation, brightness = settings["values"]
    summary = f"色调 {hue:+d}° · 饱和度 {saturation:+d}% · 亮度 {brightness:+d}%".replace("+0", "0")
    space = settings["space"]
    names = SPACES[space]
    if settings["mode"] == 1:
        mode = "分离 · " + names[settings["channel"]]
    elif settings["mode"] == 2:
        mode = "多通道预览"
    else:
        mode = "合并"
        excluded = [name for name, checked in zip(names, settings["checks"]) if not checked]
        if excluded:
            mode += " · 关闭 " + "、".join(excluded)
    return summary, space + " · " + mode


class LibraryTile(qt.QFrame):
    """接收完整的按下和释放事件，保证卡片点击与拖动行为一致。"""
    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)
        self.pressed = False

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.pressed = True
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.pressed:
            self.pressed = False
            event.accept()
            if self.rect().contains(event.pos()):
                # 页面切换会销毁当前卡片，等鼠标释放事件结束后再执行。
                core.QTimer.singleShot(0, self.open_action)
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            core.QTimer.singleShot(0, self.delete_action)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            core.QTimer.singleShot(0, self.open_action)
            return
        super().keyPressEvent(event)


class ProjectTile(LibraryTile):
    def __init__(self, browser, item):
        super().__init__()
        self.actions = qt.QWidget(self)
        self.actions.setObjectName("projectActions")
        row = qt.QHBoxLayout(self.actions)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        apply = qt.QPushButton("应用到当前图片")
        apply.setObjectName("primary")
        apply.setEnabled(item.settings is not None)
        apply.clicked.connect(lambda: browser.apply_project(item.path))
        copy = qt.QPushButton("复制已保存项目")
        copy.clicked.connect(lambda: browser.copy_version(item.path))
        for button in (apply, copy):
            row.addWidget(button)
        self.actions.hide()
        self.browser = browser
        for button in (apply, copy):
            action = qt.QAction(button.text(), self)
            action.setEnabled(button.isEnabled())
            action.triggered.connect(button.click)
            self.addAction(action)
        compare = qt.QAction("对比两个版本", self)
        compare.setEnabled(item.settings is not None)
        compare.triggered.connect(lambda: browser.compare_versions(item))
        self.addAction(compare)
        delete = qt.QAction(action_icon("trash"), "删除项目", self)
        delete.triggered.connect(lambda: core.QTimer.singleShot(0, self.delete_action))
        self.addAction(delete)
        if not item.preview:
            locate = qt.QAction("打开所在目录", self)
            locate.setVisible(item.preview == b"")
            locate.triggered.connect(lambda: gui.QDesktopServices.openUrl(core.QUrl.fromLocalFile(str(item.path.parent))))
            self.addAction(locate)
            if item.settings:
                repair = qt.QAction("重建缩略图并备份", self)
                repair.setVisible(item.preview == b"")
                repair.triggered.connect(lambda: browser.repair_preview(item.path))
                self.addAction(repair)

    def contextMenuEvent(self, event):
        point = self.browser.studio.screen_point(self, event.pos())
        self.menu.popup(point)
        event.accept()

    def enterEvent(self, event):
        picture = self.layout().itemAt(0).widget()
        self.actions.adjustSize()
        if self.actions.width() > self.width() - 12:
            self.actions.layout().setDirection(qt.QBoxLayout.TopToBottom)
            self.actions.adjustSize()
        self.actions.move((self.width() - self.actions.width()) // 2,
                          picture.geometry().bottom() - self.actions.height() - 8)
        self.actions.raise_()
        self.actions.show()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.actions.hide()
        super().leaveEvent(event)


class ProjectGallery(qt.QWidget):
    """按缩略图比例排好位置，只创建视口附近的项目卡片。"""
    def __init__(self, browser, projects, columns, show_folder):
        super().__init__()
        self.browser = browser
        self.show_folder = show_folder
        self.cards = {}
        self.positions = []
        self.columns = columns
        self.projects = projects
        self.card_height = browser.studio.px(63)  # 标题、摘要、边框和间距
        self.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Fixed)
        browser.scroll.verticalScrollBar().valueChanged.connect(self.update_visible)
        browser.scroll.verticalScrollBar().rangeChanged.connect(self.update_visible)
        self.layout_cards(browser.width() - browser.studio.px(46))

    def layout_cards(self, width):
        self.positions.clear()
        heights = [0] * self.columns
        card_width = self.browser.cover_size.width() + self.browser.studio.px(24)
        spacing = self.browser.studio.px(12)
        free = max(0, width - card_width * self.columns - spacing * (self.columns - 1))
        for item in self.projects:
            column = heights.index(min(heights))
            x = column * (card_width + spacing) + round((column + 0.5) * free / self.columns)
            height = self.browser.picture_size(item).height() + self.card_height
            self.positions.append(core.QRect(x, heights[column], card_width, height))
            heights[column] += height + spacing
        self.setFixedHeight(max(heights) - spacing)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.layout_cards(event.size().width())
        self.update_visible()

    def showEvent(self, event):
        super().showEvent(event)
        self.update_visible()

    def update_visible(self):
        if not self.isVisible():
            return
        viewport = self.browser.scroll.viewport()
        top = -self.mapTo(viewport, core.QPoint()).y()
        margin = viewport.height() // 2
        bottom = top + viewport.height() + margin
        visible = {i for i, rect in enumerate(self.positions)
                   if rect.bottom() >= top - margin and rect.top() <= bottom}
        for index in self.cards.keys() - visible:
            card = self.cards.pop(index)
            card.hide()
            card.deleteLater()
        for index in sorted(visible):
            if index not in self.cards:
                item = self.projects[index]
                detail = datetime.fromtimestamp(item.modified).strftime("%Y-%m-%d  %H:%M")
                if self.show_folder:
                    detail = self.browser.studio.store.label(item.path.parent) + "  ·  " + detail
                card = self.browser.tile(item.path.stem, detail, [item],
                                         lambda path=item.path: self.browser.open_project(path), None)
                card.setParent(self)
                self.cards[index] = card
                card.show()
            self.cards[index].setGeometry(self.positions[index])


class Browser(qt.QWidget):
    def __init__(self, studio, folder=None, *, page=None, history=None):
        super().__init__(studio)
        self.rename_edit = None
        self.folder_cards = {}
        self.studio = studio
        self.covers = CoverLoader(self)
        self.history = recent_pages([*studio.history, studio.page]) if history is None else history
        self.setStyleSheet("""
            QFrame#tile:focus {border-color:#f27865;}
            QPushButton {border-radius:16px;padding:0 14px;min-height:30px;}
            QWidget#projectActions {background:transparent;}
            QWidget#projectActions QPushButton {font-size:13px;padding:6px 10px;border:1px solid white;border-radius:15px;}
            QWidget#projectActions QPushButton#primary {background:#fff1ee;color:#b52e1e;border-color:#fbd0c8;}
            QWidget#projectActions QPushButton:hover {background:#ffede9;color:#c93f2c;border-color:#ffd6cf;}
            QWidget#projectActions QPushButton:disabled {background:#f3f3f5;color:#9b9da7;}
            QFrame#tile, QFrame#recent {background:transparent;border:1px solid #e5e6ea;border-radius:11px;}
            QFrame#tile[photo="true"] {border:1px solid transparent;}
            QFrame#tile:hover {border-color:#e3b3aa;background:#fff;}
            QFrame#tile QLabel, QFrame#recent QLabel, QFrame#tile QStackedWidget {background:transparent;}
            QLineEdit, QComboBox {background:white;border:1px solid #dedfe4;border-radius:17px;padding:6px 12px;}
            QScrollArea {border:0;}
        """)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 24, 16)
        layout.setSpacing(18)
        tools = qt.QWidget()
        tools.setStyleSheet("""
            QPushButton {border-radius:16px;padding:0 14px;}
            QLineEdit {border-radius:16px;padding:0 12px;}
        """)
        bar = qt.QHBoxLayout(tools)
        bar.setContentsMargins(0, 0, 0, 0)
        self.navigation = Navigation(self, studio.store)
        bar.addWidget(self.navigation)
        self.page_zoom = PageZoom(self)
        self.reflow_timer = core.QTimer(self, singleShot=True, interval=120)
        self.reflow_timer.timeout.connect(self.reflow)
        bar.addWidget(self.page_zoom)
        self.title = qt.QLabel()
        self.title.setStyleSheet("font-size:21px;font-weight:normal;")
        bar.addWidget(self.title, 1)
        self.search = qt.QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("搜索项目")
        self.search.setFixedWidth(180)
        self.search_timer = core.QTimer(self, singleShot=True, interval=140)
        self.search_timer.timeout.connect(self.render)
        self.search.textChanged.connect(lambda: self.search_timer.start())
        bar.addWidget(self.search)
        self.create = qt.QPushButton("＋ 新建文件夹")
        self.create.clicked.connect(self.add_folder)
        bar.addWidget(self.create)
        self.archive_button = qt.QPushButton("已归档")
        self.archive_button.clicked.connect(lambda: self.show_folder(studio.store.archive))
        self.trash_button = qt.QPushButton("回收站")
        self.trash_button.clicked.connect(lambda: self.show_folder(studio.store.trash))
        self.import_button = qt.QPushButton("恢复 ZIP")
        self.import_button.clicked.connect(self.import_zip)
        bar.addWidget(self.import_button)
        bar.addWidget(self.archive_button)
        bar.addWidget(self.trash_button)
        self.new_image = qt.QPushButton("＋ 新建处理")
        self.new_image.setObjectName("primary")
        self.new_image.setToolTip("打开新图片，启用自动保存后返回时保存修改")
        self.new_image.clicked.connect(self.start_image)
        bar.addWidget(self.new_image)
        self.save_button = qt.QPushButton("保存到此文件夹")
        self.save_button.clicked.connect(self.save_here)
        bar.addWidget(self.save_button)
        for button in (self.create, self.import_button, self.archive_button, self.trash_button,
                       self.new_image, self.save_button):
            button.setFixedHeight(32)
            button.setCursor(Qt.PointingHandCursor)
        self.search.setFixedHeight(32)
        layout.addWidget(tools)
        self.trash_bar = qt.QWidget()
        actions = qt.QHBoxLayout(self.trash_bar)
        actions.setContentsMargins(16, 0, 4, 0)
        actions.setSpacing(10)
        self.select_all = qt.QCheckBox("全选")
        self.select_all.setToolTip("仅选择当前列表中的条目")
        self.select_all.clicked.connect(self.toggle_all_deleted)
        self.selection_count = qt.QLabel()
        self.selection_count.setObjectName("hint")
        actions.addWidget(self.select_all)
        actions.addWidget(self.selection_count)
        actions.addStretch()
        self.restore_selected = qt.QPushButton("批量还原")
        self.restore_selected.clicked.connect(lambda: self.restore_items(self.checked_items()))
        self.purge_selected = qt.QPushButton("永久删除所选")
        self.purge_selected.clicked.connect(lambda: self.purge_items(self.checked_items()))
        self.empty_trash = qt.QPushButton("清空回收站")
        self.empty_trash.setToolTip("永久删除全部条目，包括搜索结果以外的内容")
        self.empty_trash.clicked.connect(self.clear_trash)
        for button in (self.restore_selected, self.purge_selected, self.empty_trash):
            actions.addWidget(button)
        self.trash_bar.setStyleSheet(
            "QPushButton:enabled {color:#bb392b;} QPushButton:enabled:hover {background:#ffede9;}")
        self.restore_selected.setStyleSheet("QPushButton:enabled {color:#30323c;}")
        self.trash_checks = {}
        layout.addWidget(self.trash_bar)
        self.scroll = qt.QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll)
        location = qt.QPushButton("打开存储目录")
        location.setToolTip(str(studio.store.root))
        location.clicked.connect(lambda: gui.QDesktopServices.openUrl(
            core.QUrl.fromLocalFile(str(studio.store.root))))
        layout.addWidget(location, alignment=Qt.AlignLeft)
        self.display(page or FolderPage(folder))
        self.navigation.set_shortcuts_enabled(False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.request_reflow()
        elif self.isVisible() and self.scroll.widget() is not None:
            gallery = self.scroll.widget().findChild(ProjectGallery)
            if gallery is not None:
                gallery.update_visible()

    def update_scale(self):
        self.title.setText(self.title.fontMetrics().elidedText(
            self.title.toolTip(), Qt.ElideRight, self.studio.px(218)))
        if self.in_trash and self.isVisible():
            value = self.scroll.verticalScrollBar().value()
            self.render()
            self.scroll.verticalScrollBar().setValue(value)
        else:
            self.request_reflow()

    def request_reflow(self):
        if self.isVisible() and not self.in_trash:
            self.reflow_timer.start()

    def reflow(self):
        if not self.isVisible() or self.rename_edit is not None or self.in_trash:
            return
        if self.rendered_width == self.width() and self.rendered_scale == self.studio.scale:
            return
        scroll = self.scroll.verticalScrollBar()
        value = scroll.value()
        self.render()
        scroll.setValue(value)

    def import_zip(self):
        path, _ = qt.QFileDialog.getOpenFileName(self, "从 ZIP 恢复项目", "", "ZIP (*.zip)")
        if path:
            try:
                result = []
                if self.studio.run_task(self, "正在恢复项目",
                                        lambda task: result.append(self.studio.store.import_zip(Path(path), task))):
                    self.show_folder(result[0])
            except (OSError, ValueError, RuntimeError, BadZipFile) as error:
                notice(self, "无法恢复项目", str(error))

    def add_folder(self):
        folder = new_folder(self, self.studio.store)
        if folder:
            self.show_folder(folder)

    def start_image(self):
        self.studio.open_image(folder=self.folder)

    def save_here(self):
        if self.studio.save_as(self.folder):
            self.studio.show_editor()

    def current_page(self):
        return FolderPage(self.folder, self.show_all, self.search.text(),
                          self.scroll.verticalScrollBar().value())

    def go_back(self, index):
        if not 0 <= index < len(self.history):
            return
        page = self.history[index]
        if isinstance(page, FolderPage):
            self.history = self.history[:index]
            self.display(page)
        elif self.studio.restore_image(page, self.history[:index]):
            self.studio.show_editor()

    def reload_page(self):
        return self.display(self.current_page())

    def begin_rename(self, folder):
        parent = None if folder.parent == self.studio.store.root else folder.parent
        if self.folder != parent or self.show_all or self.search.text():
            self.display(FolderPage(parent))
        card = self.folder_cards.get(folder)
        if card is None:
            return
        heading = card.findChild(qt.QStackedWidget)
        status = card.findChild(qt.QLabel, "hint")
        edit = self.rename_edit = FolderNameEdit(self, folder, status)
        heading.addWidget(edit)
        heading.setCurrentWidget(edit)
        self.scroll.ensureWidgetVisible(card, 12, 12)
        edit.setFocus(Qt.OtherFocusReason)
        edit.selectAll()

    def finish_rename(self, target):
        self.rename_edit = None
        self.reload_page()
        if target in self.folder_cards:
            self.scroll.ensureWidgetVisible(self.folder_cards[target], 12, 12)

    def show_folder(self, folder):
        self.visit(FolderPage(folder))

    def visit(self, page):
        self.history = recent_pages([*self.history, self.current_page()])
        self.display(page)

    def display(self, page):
        store = self.studio.store
        folder = page.folder
        self.folder = folder
        self.show_all = page.all_projects
        self.archived = folder is not None and folder.is_relative_to(store.archive)
        self.in_trash = folder == store.trash
        self.trash_bar.setVisible(self.in_trash)
        self.trash_checks.clear()
        self.navigation.sync()
        self.create.setVisible(folder is None and not self.show_all)
        self.archive_button.setVisible(folder is None and not self.show_all)
        self.trash_button.setVisible(folder is None and not self.show_all)
        self.import_button.setVisible(folder is None and not self.show_all)
        writable = folder is not None and not self.archived and not self.in_trash
        self.new_image.setVisible(writable)
        self.save_button.setVisible(writable and self.studio.original is not None and
                                    self.studio.page.folder != folder)
        title = page.title(store, include_query=False)
        if folder is None and not self.show_all:
            title = "文件夹"
        self.title.setText(self.title.fontMetrics().elidedText(title, Qt.ElideRight, self.studio.px(218)))
        self.title.setMinimumWidth(0)
        self.title.setToolTip(title)
        self.search.blockSignals(True)
        self.search.setPlaceholderText("搜索回收站" if self.in_trash else "搜索项目")
        self.search.setText(page.query)
        self.search.blockSignals(False)
        if self.in_trash:
            self.items, self.children, self.groups = [], [], {}
            self.deleted = store.deleted_items()
            self.render()
            self.scroll.verticalScrollBar().setValue(page.scroll)
            return
        result = {}
        def scan(task):
            children = store.folders(folder)
            groups = {}
            folders = list(store.all_folders(folder))
            if folder and folder != store.archive:
                folders.append(folder)
            for path in folders:
                if task and task.isInterruptionRequested():
                    return
                groups[path] = store.projects(path, lazy=True)
            result.update(children=children, groups=groups)
        try:
            if self.isVisible():
                if not self.studio.run_task(self, "正在读取项目库", scan):
                    return False
            else:
                scan(None)
            self.children = result.get("children", [])
            self.groups = result.get("groups", {})
        except OSError as error:
            notice(self, "读取项目失败", str(error))
            return False
        self.items = sorted((item for group in self.groups.values() for item in group),
                            key=lambda item: item.modified, reverse=True)
        self.render()
        self.scroll.verticalScrollBar().setValue(page.scroll)
        if hasattr(self.studio, "folder_menu"):
            self.studio.folder_menu.sync_selection()

    def list_projects(self):
        self.visit(FolderPage(None, all_projects=True))

    def open_project(self, path):
        if self.studio.open_project(path):
            self.studio.set_history([*self.history, self.current_page()])
            self.studio.show_editor()

    def apply_project(self, path):
        if self.studio.reuse_settings(path):
            self.studio.set_history([*self.history, self.current_page()])
            self.studio.show_editor()

    def repair_preview(self, path):
        try:
            store = self.studio.store
            current = path == self.studio.project and store.revision(path) == self.studio.project_revision
            store.rebuild_preview(path)
            if current:
                self.studio.project_revision = store.revision(path)
            self.reload_page()
        except (OSError, ValueError, MemoryError) as error:
            notice(self, "修复失败", str(error))

    def copy_version(self, path):
        if self.studio.save_as(source=path):
            self.reload_page()

    def compare_versions(self, first):
        others = [item for item in self.items if item.path != first.path and item.settings]
        if not others:
            notice(self, "对比版本", "请先在此范围内保存另一个版本。")
            return
        dialog = Sheet(self, "对比两个版本", 670)
        layout = dialog.content
        chooser = SheetCombo()
        for item in others:
            chooser.addItem(self.studio.store.label(item.path))
        layout.addWidget(chooser)
        row = qt.QHBoxLayout()
        layout.addLayout(row)
        pictures = [ProjectCover(self.covers, None, core.QSize(270, 168), False) for _ in range(2)]
        for picture in pictures:
            picture.setAlignment(Qt.AlignCenter)
            row.addWidget(picture)
        table = qt.QTableWidget(9, 2)
        table.setVerticalHeaderLabels(["色调", "饱和度", "亮度", "空间", "模式", "合并开关", "分离通道", "高饱和提亮", "画幅"])
        table.horizontalHeader().setSectionResizeMode(qt.QHeaderView.Stretch)
        table.setEditTriggers(qt.QAbstractItemView.NoEditTriggers)
        table.setMinimumSize(580, 290)
        table.verticalHeader().setDefaultSectionSize(28)
        layout.addWidget(table)

        def update(index):
            columns = []
            for picture, item in zip(pictures, (first, others[index])):
                picture.clear()
                self.covers.request(picture, [item])
                settings = item.settings
                names = SPACES[settings["space"]]
                disabled = "、".join(name for name, on in zip(names, settings["checks"]) if not on)
                mode = ["合并", "分离", "四格"][settings["mode"]]
                if settings["mode"] == 2 and settings.get("grid_output"):
                    mode = "四格 · 合并结果"
                columns.append([*map(str, settings["values"]), settings["space"], mode, disabled or "全部开启",
                                names[settings["channel"]], "开启" if settings.get("enhance") else "关闭",
                                settings.get("ratio") or "原图"])
            table.setHorizontalHeaderLabels([first.path.stem, others[index].path.stem])
            for i, values in enumerate(zip(*columns)):
                for j, text in enumerate(values):
                    cell = qt.QTableWidgetItem(text)
                    if values[0] != values[1]:
                        cell.setBackground(gui.QColor("#ffede9"))
                    table.setItem(i, j, cell)

        chooser.currentIndexChanged.connect(update)
        update(0)
        dialog.exec_()
        dialog.deleteLater()

    def checked_items(self):
        return [entry for entry, box in self.trash_checks.items() if box.isChecked()]

    def toggle_all_deleted(self, checked):
        for box in self.trash_checks.values():
            box.blockSignals(True)
            box.setChecked(checked)
            box.blockSignals(False)
        self.sync_trash_selection()

    def sync_trash_selection(self):
        count = len(self.checked_items())
        total = len(self.trash_checks)
        self.select_all.setEnabled(bool(total))
        self.select_all.setChecked(bool(total) and count == total)
        self.selection_count.setText(f"已选 {count} / {total} 项")
        self.restore_selected.setEnabled(bool(count))
        self.purge_selected.setEnabled(bool(count))
        self.empty_trash.setEnabled(bool(self.deleted))

    def render_trash(self, layout, query):
        store = self.studio.store
        selected = set(self.checked_items())
        self.trash_checks.clear()
        entries = [entry for entry in self.deleted if query in store.label(entry.original).casefold()]
        if not entries:
            self.sync_trash_selection()
            empty = qt.QLabel("没有匹配的项目" if query else "回收站为空")
            empty.setObjectName("hint")
            empty.setAlignment(Qt.AlignCenter)
            layout.addWidget(empty, 1)
            return
        for entry in entries:
            card = qt.QFrame()
            card.setObjectName("recent")
            row = qt.QHBoxLayout(card)
            row.setContentsMargins(*(self.studio.px(v) for v in (16, 10, 16, 10)))
            row.setSpacing(self.studio.px(12))
            box = qt.QCheckBox()
            box.setAccessibleName("选择 " + store.label(entry.original))
            box.setChecked(entry in selected)
            box.toggled.connect(self.sync_trash_selection)
            self.trash_checks[entry] = box
            row.addWidget(box)
            kind = "文件夹" if entry.is_folder else "项目"
            name = entry.original.name if entry.is_folder else entry.original.stem
            title = qt.QLabel(f"{kind}  ·  {name}")
            title.setObjectName("heading")
            title.setTextFormat(Qt.PlainText)
            detail = qt.QLabel(store.label(entry.original) + "   ·   " +
                               datetime.fromtimestamp(entry.deleted).strftime("%Y-%m-%d %H:%M"))
            detail.setObjectName("hint")
            detail.setTextFormat(Qt.PlainText)
            labels = qt.QVBoxLayout()
            for label in (title, detail):
                label.setMinimumWidth(0)
                label.setToolTip(label.text())
                label.setSizePolicy(qt.QSizePolicy.Ignored, qt.QSizePolicy.Preferred)
                labels.addWidget(label)
            row.addLayout(labels, 1)
            restore = qt.QPushButton("还原")
            restore.clicked.connect(lambda checked, item=entry: self.restore_items([item]))
            purge = qt.QPushButton("永久删除")
            purge.setStyleSheet("QPushButton {color:#bb392b;} QPushButton:hover {background:#ffede9;}")
            purge.clicked.connect(lambda checked, item=entry: self.purge_items([item]))
            row.addWidget(restore)
            row.addWidget(purge)
            layout.addWidget(card)
        self.sync_trash_selection()
        layout.addStretch()

    def restore_items(self, entries):
        # 先还原父文件夹，后续项目就可以回到原路径。
        entries = sorted(entries, key=lambda item: (not item.is_folder, len(item.original.parts)))
        self.run_trash_actions(entries, self.restore_item, "还原")

    def restore_item(self, entry):
        store = self.studio.store
        target = entry.original
        if not target.parent.is_dir():
            choices = list(store.all_folders())
            if entry.is_folder:
                choices.insert(0, store.root)
            if not choices:
                raise ValueError("原文件夹不存在，请先新建或还原一个文件夹。")
            labels = [store.label(p) if p != store.root else "项目库顶层" for p in choices]
            selected, ok = choose(self, "还原位置", f"请选择“{target.name}”的还原位置", labels)
            if not ok:
                return False
            target = choices[labels.index(selected)] / target.name
        if target.exists():
            extension = "" if entry.is_folder else ".cproj"
            name = target.name if entry.is_folder else target.stem
            suggested = available_name(target.parent, name, extension)
            dialog = Sheet(self, "名称冲突")
            dialog.message(f"已存在“{target.name}”，请输入新名称")
            field = qt.QLineEdit(suggested)
            field.selectAll()
            dialog.content.addWidget(field)
            dialog.buttons("还原", default=True)
            ok = dialog.exec_()
            name = field.text()
            dialog.deleteLater()
            if not ok:
                return False
            target = target.parent / (valid_name(name) + extension)
        store.restore_deleted(entry, target)
        return True

    def clear_trash(self):
        try:
            entries = self.studio.store.deleted_items()
        except OSError as error:
            notice(self, "无法读取回收站", str(error))
            return
        self.purge_items(entries, clear=True)

    def purge_items(self, entries, clear=False):
        if not entries:
            return
        title = "清空回收站" if clear else "永久删除"
        if clear:
            subject = f"回收站中的全部 {len(entries)} 项（包括搜索结果以外的条目）"
        elif len(entries) == 1:
            subject = f"“{self.studio.store.label(entries[0].original)}”"
        else:
            subject = f"所选的 {len(entries)} 项"
        note = "包括所有子文件夹及文件。" if any(item.is_folder for item in entries) else ""
        if not ask(self, title, f"永久删除{subject}？\n{note}此操作无法撤销。", title, danger=True):
            return
        self.run_trash_actions(entries, self.studio.store.purge_deleted, "永久删除")

    def run_trash_actions(self, entries, operation, label):
        completed = 0
        errors = []
        for entry in entries:
            try:
                if operation(entry) is False:
                    continue
                completed += 1
            except (OSError, ValueError, KeyError, TypeError) as error:
                errors.append(f"{entry.original.name} · {error}")
        if completed and label == "还原":
            self.studio.folder_menu.populate()
        self.reload_page()
        if errors or completed != len(entries):
            skipped = len(entries) - completed - len(errors)
            result = f"已{label} {completed} 项，跳过 {skipped} 项，失败 {len(errors)} 项。"
            if errors:
                notice(self, label, result + "\n" + "\n".join(errors[:5]))
            else:
                notice(self, label, result)

    def set_page_widget(self, page):
        # 旧页面可能仍在处理卡片或菜单的点击事件。
        previous = self.scroll.takeWidget()
        if previous is not None:
            previous.deleteLater()
        self.scroll.setWidget(page)

    def render(self):
        self.reflow_timer.stop()
        self.search_timer.stop()
        self.rendered_width = self.width()
        self.rendered_scale = self.studio.scale
        self.rename_edit = None
        self.folder_cards.clear()
        px = self.studio.px
        page = qt.QWidget()
        layout = qt.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, px(4), 0)
        layout.setSpacing(px(14))
        query = self.search.text().strip().casefold()
        if self.in_trash:
            self.render_trash(layout, query)
            self.set_page_widget(page)
            return
        overview = self.folder is None and not query and not self.show_all
        if overview and self.items:
            strip = qt.QFrame()
            strip.setObjectName("recent")
            recent = qt.QHBoxLayout(strip)
            recent.setContentsMargins(px(16), px(10), px(12), px(10))
            recent.setSpacing(px(7))
            label = qt.QLabel("最近项目")
            label.setObjectName("heading")
            recent.addWidget(label)
            recent.addSpacing(px(10))
            for item in self.items[:min(8, (self.width() - px(275)) // px(94))]:
                button = RecentCover()
                button.setFixedSize(px(86), px(60))
                button.setStyleSheet("QPushButton {padding:0;border:0;border-radius:8px;}")
                self.covers.request(button, [item])
                button.setIconSize(core.QSize(px(86), px(60)))
                button.setToolTip(item.path.parent.name + " / " + item.path.stem)
                button.clicked.connect(lambda checked, path=item.path: self.open_project(path))
                recent.addWidget(button)
            recent.addStretch()
            all_projects = qt.QPushButton("查看全部 ›")
            all_projects.clicked.connect(self.list_projects)
            recent.addWidget(all_projects)
            layout.addWidget(strip)
            layout.addSpacing(px(8))
        available = self.width() - px(76)
        target = px(365 if overview else 292)
        columns = max(1, round((available + px(12)) / target))
        width = (available + px(12)) // columns - px(36)
        self.cover_size = core.QSize(width, round(width * 0.62))
        folders = [] if query or self.show_all else self.children
        if query or self.show_all:
            projects = [item for item in self.items if query in self.studio.store.label(item.path).casefold()]
        else:
            projects = self.groups.get(self.folder, [])
        grid = qt.QGridLayout()
        grid.setSpacing(px(12))
        layout.addLayout(grid)
        for col in range(columns):
            grid.setColumnStretch(col, 1)
        folder_items = {}
        if folders:
            root = self.folder or self.studio.store.root
            for item in self.items:
                parent = root / item.path.relative_to(root).parts[0]
                folder_items.setdefault(parent, []).append(item)
        for index, folder in enumerate(folders):
            items = folder_items.get(folder, [])
            detail = ("置顶  ·  " if self.studio.store.pinned(folder) else "") + f"{len(items)} 个项目"
            tile = self.tile(folder.name, detail, items, lambda path=folder: self.show_folder(path), folder)
            self.folder_cards[folder] = tile
            grid.addWidget(tile, index // columns, index % columns, Qt.AlignHCenter | Qt.AlignTop)
        if projects:
            layout.addWidget(ProjectGallery(self, projects, columns, not self.folder or bool(query)))
        if not folders and not projects:
            text = "没有匹配的项目" if query else ("点击“＋ 新建文件夹”开始整理项目" if overview else "此文件夹暂无项目")
            if self.folder == self.studio.store.archive and not query:
                text = "暂无已归档的文件夹"
            empty = qt.QLabel(text)
            empty.setAlignment(Qt.AlignCenter)
            empty.setObjectName("hint")
            layout.addWidget(empty, 1)
        layout.addStretch()
        self.set_page_widget(page)

    def picture_size(self, item):
        if not item.preview_size:
            return self.cover_size
        source_width, source_height = item.preview_size
        width = self.cover_size.width() + self.studio.px(14)
        height = min(3 * width, round(width * source_height / source_width))
        return core.QSize(width, max(1, height))

    def tile(self, title, detail, items, action, folder):
        px = self.studio.px
        mosaic = folder is not None
        tile = LibraryTile() if mosaic else ProjectTile(self, items[0])
        tile.setObjectName("tile")
        tile.setProperty("photo", not mosaic)
        tile.open_action = action
        tile.delete_action = lambda: self.studio.remove_item(folder if mosaic else items[0].path)
        tile.setFixedWidth(self.cover_size.width() + px(24))
        tile.setCursor(Qt.PointingHandCursor)
        tile.setToolTip(title + "\n" + detail)
        layout = qt.QVBoxLayout(tile)
        margins = (10, 10, 10, 12) if mosaic else (3, 3, 3, 6)
        layout.setContentsMargins(*(px(v) for v in margins))
        layout.setSpacing(px(4))
        subtitle = qt.QLabel()
        size = self.cover_size if mosaic else self.picture_size(items[0])
        picture = ProjectCover(self.covers, items, size, mosaic, subtitle)
        layout.addWidget(picture)
        row = qt.QHBoxLayout()
        layout.addLayout(row)
        caption = qt.QLabel()
        caption.setObjectName("heading")
        caption.setText(caption.fontMetrics().elidedText(title, Qt.ElideRight,
                                                        self.cover_size.width() - (px(40) if mosaic else 0)))
        caption.setMinimumWidth(0)
        if folder:
            heading = qt.QStackedWidget()
            heading.setFixedHeight(px(28))
            heading.addWidget(caption)
            row.addWidget(heading, 1)
            more = qt.QPushButton("···")
            more.setFixedSize(px(32), px(24))
            more.setToolTip("文件夹操作")
            more.setAccessibleName("文件夹操作")
            more.clicked.connect(lambda: manage_folder(self, folder, more))
            tile.more = more
            more.setParent(tile)
            more.move(tile.width() - more.width() - px(16), px(16))
            more.setStyleSheet(scaled_style("QPushButton {background:white;border:0;border-radius:12px;padding:0;font:bold 16px Arial;}"
                               "QPushButton:hover {background:#ffede9;color:#c93f2c;}", self.studio.scale))
            more.show()
        else:
            row.addWidget(caption, 1)
            more = qt.QToolButton()
            more.setText("···")
            more.setToolTip("项目操作")
            more.setAccessibleName("项目操作")
            more.setFixedSize(px(30), px(24))
            more.setStyleSheet(scaled_style("QToolButton {border:0;border-radius:12px;background:transparent;font:bold 16px Arial;}"
                               "QToolButton:hover {background:#ffede9;} QToolButton::menu-indicator {image:none;}", self.studio.scale))
            menu = tile.menu = PopupMenu(more)
            menu.aboutToShow.connect(self.studio.folder_menu.begin_options)
            menu.aboutToHide.connect(self.studio.folder_menu.end_options)
            menu.addActions(qt.QWidget.actions(tile))
            more.setCursor(Qt.PointingHandCursor)
            more.clicked.connect(lambda: self.show_project_menu(more, menu))
            row.addWidget(more)
            caption.setText(caption.fontMetrics().elidedText(title, Qt.ElideRight, self.cover_size.width() - px(38)))
            summary, mode = parameter_text(items[0].settings)
            tile.setToolTip(f"{title}\n{summary}\n{mode}\n{detail}")
            detail = summary
            if items[0].preview == b"":
                detail = "缩略图损坏 · 右键修复" if items[0].settings else "项目无法读取 · 右键定位"
        subtitle.setObjectName("hint")
        if mosaic:
            subtitle.setText(subtitle.fontMetrics().elidedText(detail, Qt.ElideRight, px(220)))
        else:
            subtitle.setStyleSheet(f"font-size:{px(12)}px;")
            if subtitle.fontMetrics().horizontalAdvance(detail) > self.cover_size.width() and items[0].settings:
                hue, saturation, brightness = items[0].settings["values"]
                detail = f"{hue:+d}° · {saturation:+d}% · {brightness:+d}%".replace("+0", "0")
            subtitle.setText(subtitle.fontMetrics().elidedText(detail, Qt.ElideRight, self.cover_size.width()))
            subtitle.setSizePolicy(qt.QSizePolicy.Ignored, qt.QSizePolicy.Preferred)
        layout.addWidget(subtitle)
        return tile

    def show_project_menu(self, button, menu):
        position = self.studio.screen_point(button, button.rect().bottomLeft())
        area = (qt.QApplication.screenAt(position) or qt.QApplication.primaryScreen()).availableGeometry()
        if position.y() + menu.sizeHint().height() > area.bottom():
            position = self.studio.screen_point(button, button.rect().topLeft())
            position.setY(position.y() - menu.sizeHint().height())
        menu.popup(position)
