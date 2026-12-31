"""操作面板停靠、浮窗拖动和归位动画。"""
from PyQt5 import QtCore as core, QtGui as gui, QtWidgets as qt

from editor_widgets import card, ResizeGrip
from styles import FLOATING_PANEL_STYLE, PANEL_SCROLL_STYLE, STYLE, scaled_style

Qt = core.Qt


class PanelActionButton(qt.QPushButton):
    def __init__(self):
        super().__init__()
        self.setObjectName("panelAction")
        self.setFixedSize(28, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.symbol = None

    def set_symbol(self, symbol, description):
        if self.symbol != symbol:
            self.symbol = symbol
            self.setToolTip(description)
            self.setAccessibleName(description)
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = gui.QPainter(self)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.scale(self.width() / 28, self.height() / 28)
        color = gui.QColor("#c64d39" if self.isDown() else "#505865")
        painter.setPen(gui.QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if self.symbol in ("single", "dual"):
            painter.drawRoundedRect(core.QRectF(-7.5, -6.5, 15, 13), 2.5, 2.5)
            if self.symbol == "dual":
                painter.drawLine(core.QPointF(0, -6.5), core.QPointF(0, 6.5))
            else:
                painter.drawLine(core.QPointF(-7.5, 0), core.QPointF(7.5, 0))
        else:
            if self.symbol == "bottom":
                painter.rotate(90)
            painter.drawLine(7, -7, 7, 7)
            painter.drawLine(-7, 0, 3, 0)
            painter.drawPolyline(gui.QPolygonF([core.QPointF(-1, -4), core.QPointF(3, 0),
                                                core.QPointF(-1, 4)]))


class DockHandle(qt.QWidget):
    def __init__(self, studio):
        super().__init__(studio.editor)
        self.studio = studio
        self.start = None
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setToolTip("拖动调整面板大小，双击恢复默认尺寸")
        self.hide()

    def align(self):
        studio = self.studio
        if studio.panel.parentWidget() is not studio.editor:
            self.hide()
            return
        rect = studio.panel.geometry()
        right = studio.dock_side == "right"
        self.setCursor(Qt.SizeHorCursor if right else Qt.SizeVerCursor)
        if right:
            self.setGeometry(rect.left() - 6, rect.top(), 13, rect.height())
        else:
            self.setGeometry(rect.left(), rect.top() - 6, rect.width(), 13)
        self.show()
        self.raise_()

    def paintEvent(self, event):
        painter = gui.QPainter(self)
        active = self.underMouse() or self.start is not None
        painter.setPen(gui.QPen(gui.QColor("#ef806c" if active else "#e1e3e8"), 2 if active else 1))
        if self.studio.dock_side == "right":
            painter.drawLine(6, 0, 6, self.height())
        else:
            painter.drawLine(0, 6, self.width(), 6)

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.start = event.globalPos()
            self.size_at_press = self.studio.panel.size() / self.studio.scale
            self.update()

    def mouseMoveEvent(self, event):
        if self.start is None or not event.buttons() & Qt.LeftButton:
            return
        delta = (self.start - event.globalPos()) / self.studio.scale
        if self.studio.dock_side == "right":
            self.studio.right_width = self.size_at_press.width() + delta.x()
        else:
            self.studio.bottom_height = self.size_at_press.height() + delta.y()
        self.studio.resize_dock()

    def mouseReleaseEvent(self, event):
        self.start = None
        self.update()

    def mouseDoubleClickEvent(self, event):
        if self.studio.dock_side == "right":
            self.studio.right_width = None
        else:
            self.studio.bottom_height = None
        self.studio.resize_dock()


class PanelGrip(qt.QLabel):
    # 吸附与脱离使用不同阈值，避免在边界上反复切换。
    reach = 130
    snap = 48
    release = 80

    def __init__(self, studio):
        super().__init__("⠿   操作面板")
        self.studio = studio
        self.setObjectName("grip")
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("拖动分离面板，靠近右侧或底部归位")
        self.start = None
        self.snapped = False
        self.side = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.studio.returning:
            self.start = event.globalPos()
            self.dragging = False
            self.side = None
            self.armed = self.studio.toolbox.isVisible()
            self.snapped = False
            origin = self.studio.toolbox.pos() if self.armed else self.studio.screen_point(self.studio.panel, core.QPoint())
            self.offset = self.start - origin
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event):
        if self.start is None or not event.buttons() & Qt.LeftButton:
            return
        if not self.dragging:
            if (event.globalPos() - self.start).manhattanLength() < qt.QApplication.startDragDistance():
                return
            self.dragging = True
        if not self.studio.toolbox.isVisible():
            self.studio.detach_panel()
            self.grabMouse()
            self.offset += self.studio.toolbox.mapToGlobal(core.QPoint()) - self.studio.toolbox.pos()
        self.follow(event.globalPos())
        event.accept()

    def follow(self, point):
        box = self.studio.toolbox
        position = point - self.offset
        right = self.studio.dock_area("right")
        bottom = self.studio.dock_area("bottom")
        gap = right.right() + 1 - box.frameGeometry().width() - position.x()
        # 使用鼠标在可见停靠区内的位置，允许从任意位置抓住面板。
        def distance_to(rect):
            return max(0, rect.left() - point.x(), point.x() - rect.right(),
                       rect.top() - point.y(), point.y() - rect.bottom())

        right_distance = distance_to(right)
        bottom_distance = distance_to(bottom)
        bottom_gap = bottom.top() - point.y()
        if not self.armed:
            origin = right if self.studio.dock_side == "right" else bottom
            self.armed = not origin.contains(point)
            box.move(position)
            return
        distances = {"right": right_distance, "bottom": bottom_distance}
        side = min(distances, key=distances.get)
        if right.contains(point) and bottom.contains(point):
            # 右下角重叠时，按距外侧边缘的距离选择方向。
            side = "right" if right.right() - point.x() <= bottom.bottom() - point.y() else "bottom"
        elif self.side and distances[self.side] < self.reach and distances[self.side] <= distances[side] + 20:
            side = self.side
        distance = distances[side]
        self.snapped = distance <= (self.release if self.snapped and self.side == side else self.snap)
        self.side = side
        text = ("⠿   归位到右侧" if side == "right" else "⠿   归位到底部") if self.snapped else "⠿   操作面板"
        if self.text() != text:
            self.setText(text)
        t = max(0.0, min(1.0, (self.reach - distance) / (self.reach - self.snap)))
        strength = t * t * (3 - 2 * t)
        # 保留鼠标与浮窗的相对位置，限制吸附位移，避免突然跳动。
        delta = gap if side == "right" else bottom_gap
        pull = round(max(-48, min(48, delta)) * strength)
        position += core.QPoint(pull, 0) if side == "right" else core.QPoint(0, pull)
        box.move(position)
        self.studio.show_target(strength, side)

    def mouseReleaseEvent(self, event):
        if self.start is None:
            return
        if self.dragging and self.studio.toolbox.isVisible():
            self.follow(event.globalPos())
        self.start = None
        self.releaseMouse()
        event.accept()
        self.setCursor(Qt.OpenHandCursor)
        self.setText("⠿   操作面板")
        if self.snapped and self.studio.toolbox.isVisible():
            self.studio.dock_side = self.side
            self.studio.return_panel()
        else:
            self.studio.target.hide()


class PanelDock:
    def build_panel(self):
        panel, controls = card()
        self.panel = panel
        panel.setFixedWidth(self.docked_width())
        self.body.addWidget(panel)
        self.dock_handle = DockHandle(self)
        panel.installEventFilter(self)
        # 独立顶层窗口没有原生所有者，主窗口最小化后仍可从任务栏访问。
        self.toolbox = qt.QDialog(None, Qt.Window | Qt.FramelessWindowHint)
        self.toolbox.setAttribute(Qt.WA_TranslucentBackground)
        self.toolbox.setStyleSheet(STYLE)
        self.toolbox.setWindowTitle("操作面板")
        self.toolbox.setModal(False)
        self.tool_paste = qt.QShortcut(gui.QKeySequence.Paste, self.toolbox)
        self.tool_paste.activated.connect(self.paste_image)
        self.toolbox.setLayout(qt.QVBoxLayout())
        self.toolbox.layout().setContentsMargins(0, 0, 0, 0)
        self.toolbox.setMinimumSize(296, 210)
        self.toolbox_grip = ResizeGrip(self.toolbox)
        self.resize_grips = [self.toolbox_grip]
        for edges in (Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge,
                      Qt.TopEdge | Qt.LeftEdge, Qt.TopEdge | Qt.RightEdge, Qt.BottomEdge | Qt.LeftEdge):
            self.resize_grips.append(ResizeGrip(self.toolbox, edges))
        self.toolbox.finished.connect(self.attach_panel)
        self.toolbox_save = qt.QShortcut(gui.QKeySequence.Save, self.toolbox)
        self.toolbox_save.activated.connect(self.project_button.click)
        app = qt.QApplication.instance()
        app.screenRemoved.connect(self.ensure_toolbox_visible)
        for screen in app.screens():
            screen.availableGeometryChanged.connect(self.ensure_toolbox_visible)
        title = self.panel_title = qt.QHBoxLayout()
        self.grip = PanelGrip(self)
        title.addWidget(self.grip, 1)
        self.returning = False
        self.target = qt.QFrame(self.editor)
        self.target.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.target.setObjectName("dockTarget")
        self.target.setStyleSheet("QFrame#dockTarget {background:rgba(255,241,237,110);border:2px solid #f27865;border-radius:14px;}")
        self.target_opacity = qt.QGraphicsOpacityEffect(self.target)
        self.target.setGraphicsEffect(self.target_opacity)
        self.target.hide()
        self.dock_animation = core.QParallelAnimationGroup(self)
        self.dock_move = core.QPropertyAnimation(self.toolbox, b"pos")
        self.dock_fade = core.QPropertyAnimation(self.toolbox, b"windowOpacity")
        for animation in (self.dock_move, self.dock_fade):
            animation.setDuration(150)
            animation.setEasingCurve(core.QEasingCurve.OutCubic)
            self.dock_animation.addAnimation(animation)
        self.dock_animation.finished.connect(self.toolbox.reject)
        self.attach_button = PanelActionButton()
        self.attach_button.clicked.connect(self.return_panel)
        self.attach_button.hide()
        self.layout_button = PanelActionButton()
        self.layout_button.clicked.connect(self.switch_layout)
        self.layout_button.hide()
        title.addWidget(self.layout_button)
        title.addWidget(self.attach_button)
        self.detach_button = qt.QPushButton("浮窗")
        self.detach_button.setObjectName("view")
        self.detach_button.setToolTip("分离操作面板，也可拖动标题分离")
        self.detach_button.clicked.connect(self.detach_panel)
        title.addWidget(self.detach_button)
        self.position_button = qt.QPushButton("下方")
        self.position_button.setObjectName("view")
        self.position_button.setToolTip("切换操作面板位置")
        self.position_button.clicked.connect(self.switch_dock)
        title.addWidget(self.position_button)
        controls.addLayout(title)
        self.panel_scroll = qt.QScrollArea()
        self.panel_scroll.setFrameShape(qt.QFrame.NoFrame)
        self.panel_scroll.setWidgetResizable(True)
        self.panel_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.panel_scroll.setMinimumSize(0, 0)
        self.panel_scroll.setStyleSheet(PANEL_SCROLL_STYLE)
        controls.addWidget(self.panel_scroll, 1)
        content = qt.QWidget()
        self.groups = qt.QBoxLayout(qt.QBoxLayout.TopToBottom, content)
        self.groups.setContentsMargins(0, 0, 0, 0)
        self.panel_scroll.setWidget(content)
        self.adjustment_group = qt.QFrame()
        self.adjustment_group.setObjectName("adjustmentGroup")
        self.adjustments = qt.QVBoxLayout(self.adjustment_group)
        self.groups.addWidget(self.adjustment_group)
        self.build_adjustments(title)
        self.layout_panel()
        self.dock_handle.align()
        self.toolbox.installEventFilter(self)

    def docked_width(self):
        default = 252 if self.width() < self.px(1024) else 268
        limit = min(self.px(520), int(self.editor.width() * 0.42), self.editor.width() - self.px(480))
        width = default if self.right_width is None else self.right_width
        return max(self.px(244), min(limit, self.px(width)))

    def docked_height(self):
        limit = min(self.px(420), self.editor.height() // 2, self.editor.height() - self.px(290))
        height = 264 if self.bottom_height is None else self.bottom_height
        return max(self.px(180), min(limit, self.px(height)))

    def resize_dock(self):
        if self.dock_side == "right":
            self.panel.setFixedWidth(self.docked_width())
        else:
            self.panel.setFixedHeight(self.docked_height())
        self.grip.setText("⠿   操作面板")
        if self.dock_side == "right":
            buttons = (self.detach_button, self.position_button, self.reset_button)
            available = self.docked_width() - self.px(16) - self.panel_title.spacing() * len(buttons)
            available -= sum(button.sizeHint().width() for button in buttons)
            for short in ("⠿  面板", "面板"):
                if self.grip.sizeHint().width() <= available:
                    break
                self.grip.setText(short)
        self.update_headers()
        self.editor.layout().activate()
        self.dock_handle.align()

    def switch_layout(self):
        self.dual_column = self.groups.direction() != qt.QBoxLayout.LeftToRight
        self.size_toolbox()

    def size_toolbox(self, size=None):
        if size is None:
            size = core.QSize(620, 320) if self.dual_column else core.QSize(324, 540)
        screen = self.page_view.screen() if self.page_view is not None else self.screen()
        area = screen.availableGeometry()
        self.toolbox.resize((size * self.scale).boundedTo(area.size()))
        if not self.toolbox.isVisible():
            self.toolbox.move(area.center() - self.toolbox.rect().center())
        else:
            self.toolbox.move(max(area.left(), min(self.toolbox.x(), area.right() - self.toolbox.width() + 1)),
                              max(area.top(), min(self.toolbox.y(), area.bottom() - self.toolbox.height() + 1)))
        self.layout_panel()

    def layout_panel(self):
        floating = self.panel.parentWidget() is self.toolbox
        width, height = self.toolbox.width(), self.toolbox.height()
        bottom = not floating and self.dock_side == "bottom"
        side_by_side = bottom or (floating and self.dual_column and width >= self.px(580))
        self.groups.setDirection(qt.QBoxLayout.LeftToRight if side_by_side else qt.QBoxLayout.TopToBottom)
        self.groups.setStretch(0, int(side_by_side))
        self.groups.setStretch(2, int(side_by_side))
        self.groups.setStretch(3, int(not side_by_side))
        self.groups.setSpacing(self.px(12 if side_by_side else 9))
        maximum = qt.QWIDGETSIZE_MAX
        self.divider.setMaximumSize(1 if side_by_side else maximum, maximum if side_by_side else 1)
        margins = (12, 10, 12, 12) if floating else (12, 6, 4, 8)
        self.panel.layout().setContentsMargins(*(self.px(v) for v in margins))
        self.divider.setVisible(not floating)
        for group in (self.adjustment_group, self.channel_group):
            group.layout().setContentsMargins(*(self.px(v) for v in (10, 8, 10, 8)) if floating else (0, 0, 0, 0))
        if floating:
            if side_by_side:
                self.layout_button.set_symbol("single", "切换为单栏")
            else:
                self.layout_button.set_symbol("dual", "切换为双栏")
            self.attach_button.set_symbol(self.dock_side, "归位到右侧" if self.dock_side == "right" else "归位到底部")
            self.grip.setText("⠿  面板" if width < self.px(346) else "⠿   操作面板")
            for grip in self.resize_grips:
                grip.align()
        spacing = 6
        if floating:
            baseline = 320 if side_by_side else 540
            spacing = max(4, min(18, 6 + int(height / self.scale - baseline) // 14))
        if bottom:
            spacing = 3
        self.adjustments.setSpacing(self.px(spacing))
        self.channels.setSpacing(self.px(spacing))

    def show_reset_menu(self):
        if self.reset_menu.isVisible():
            self.reset_menu.close()
            return
        self.position_reset_menu()

    def position_reset_menu(self):
        button = self.reset_button
        top = button.rect().topRight()
        bottom = button.rect().bottomRight()
        top, bottom = self.screen_point(button, top), self.screen_point(button, bottom)
        area = (qt.QApplication.screenAt(bottom) or qt.QApplication.primaryScreen()).availableGeometry()
        size = self.reset_menu.sizeHint()
        x = max(area.left(), min(bottom.x() - size.width() + 1, area.right() - size.width() + 1))
        y = bottom.y() + 5
        if y + size.height() > area.bottom() + 1:
            y = max(area.top(), top.y() - size.height() - 4)
        point = core.QPoint(x, y)
        if self.reset_menu.isVisible():
            self.reset_menu.move(point)
        else:
            self.reset_menu.popup(point)

    def switch_dock(self):
        self.dock_side = "bottom" if self.dock_side == "right" else "right"
        if self.toolbox.isVisible():
            self.return_panel()
        else:
            self.place_panel()

    def place_panel(self):
        self.body.removeWidget(self.panel)
        self.editor.layout().removeWidget(self.panel)
        self.panel.setMinimumSize(0, 0)
        self.panel.setMaximumSize(qt.QWIDGETSIZE_MAX, qt.QWIDGETSIZE_MAX)
        bottom = self.dock_side == "bottom"
        self.position_button.setText("右侧" if bottom else "下方")
        if bottom:
            self.editor.layout().addWidget(self.panel)
            self.panel.setFixedHeight(self.docked_height())
        else:
            self.body.addWidget(self.panel)
            self.panel.setFixedWidth(self.docked_width())
        self.panel.setStyleSheet("")
        self.layout_panel()
        self.panel.show()
        self.resize_dock()

    def reposition_reset_menu(self):
        if getattr(self, "reset_menu", None) and self.reset_menu.isVisible():
            core.QTimer.singleShot(0, self.update_reset_anchor)

    def update_reset_anchor(self):
        if self.reset_menu.isVisible():
            self.position_reset_menu()

    def dock_rect(self, side=None):
        margins = self.editor.layout().contentsMargins()
        edge = self.editor.width() - margins.right()
        if (side or self.dock_side) == "bottom":
            height = self.docked_height()
            return core.QRect(margins.left(), self.editor.height() - margins.bottom() - height,
                              edge - margins.left(), height)
        top = self.body.geometry().top()
        left = edge - self.docked_width()
        return core.QRect(left, top, self.docked_width(), self.body.geometry().height())

    def dock_area(self, side=None):
        rect = self.dock_rect(side)
        return core.QRect(self.screen_point(self.editor, rect.topLeft()),
                          self.screen_point(self.editor, rect.bottomRight()))

    def show_target(self, strength, side=None):
        if not strength:
            self.target.hide()
            return
        self.target.setGeometry(self.dock_rect(side))
        self.target_opacity.setOpacity(strength)
        self.target.show()
        self.target.raise_()

    def return_panel(self):
        if self.returning:
            return
        self.returning = True
        self.show_target(1)
        area = self.dock_area()
        self.dock_move.setStartValue(self.toolbox.pos())
        # 宽面板先贴近停靠边，再淡出，避免横跨画布。
        edge = area.right() + 1 - self.toolbox.frameGeometry().width()
        delta = max(-80, min(80, edge - self.toolbox.x()))
        lift = max(-100, min(100, area.y() - self.toolbox.y()))
        if self.dock_side == "bottom":
            delta = 0
        self.dock_move.setEndValue(self.toolbox.pos() + core.QPoint(delta, lift))
        self.dock_fade.setStartValue(1.0)
        self.dock_fade.setEndValue(0.0)
        self.dock_animation.start()

    def ensure_toolbox_visible(self):
        if self.toolbox.isVisible() and not any(
                screen.availableGeometry().contains(self.toolbox.frameGeometry().center())
                for screen in qt.QApplication.screens()):
            area = qt.QApplication.primaryScreen().availableGeometry()
            self.toolbox.move(area.center() - self.toolbox.rect().center())

    def detach_panel(self):
        self.dock_handle.hide()
        self.body.removeWidget(self.panel)
        self.editor.layout().removeWidget(self.panel)
        self.panel.setMinimumSize(0, 0)
        self.panel.setMaximumHeight(qt.QWIDGETSIZE_MAX)
        self.detach_button.hide()
        self.position_button.hide()
        self.panel.setMaximumWidth(qt.QWIDGETSIZE_MAX)
        self.toolbox.layout().addWidget(self.panel)
        self.panel.setStyleSheet(scaled_style(FLOATING_PANEL_STYLE, self.scale))
        self.update_headers()
        self.attach_button.show()
        self.layout_button.show()
        for button in self.window_buttons:
            button.show()
        self.panel.show()
        self.size_toolbox()
        self.toolbox.showNormal()

    def attach_panel(self):
        self.dock_animation.stop()
        self.returning = False
        self.toolbox.setWindowOpacity(1.0)
        self.grip.start = None
        self.grip.setCursor(Qt.OpenHandCursor)
        self.grip.setText("⠿   操作面板")
        self.toolbox.layout().removeWidget(self.panel)
        self.attach_button.hide()
        self.layout_button.hide()
        for button in self.window_buttons:
            button.hide()
        self.detach_button.show()
        self.position_button.show()
        self.place_panel()
        self.target.hide()
        if self.page_view is not None and self.page_view.isVisible() and not self.page_view.isMinimized():
            self.page_view.activateWindow()
            self.page_view.setFocus(Qt.OtherFocusReason)
