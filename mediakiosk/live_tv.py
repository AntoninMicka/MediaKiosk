"""Live TV surfaces and shared channel selection, ready for a playback backend."""
from datetime import datetime
import time
from PySide6.QtCore import Qt, QObject, Signal, QEvent, QRectF, QTimer
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, QButtonGroup, QStackedWidget


class ChannelSelection(QObject):
    changed = Signal()
    channelRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.channels = []
        self.index = -1

    def set_channels(self, channels, current_id=None):
        """Accept backend channel dictionaries with unique id and name fields."""
        previous = current_id or (self.channels[self.index]['id'] if self.index >= 0 else None)
        self.channels = [dict(channel) for channel in channels]
        self.index = next((i for i, channel in enumerate(self.channels)
                           if channel['id'] == previous), 0 if self.channels else -1)
        self.changed.emit()

    def select(self, index):
        if 0 <= index < len(self.channels) and index != self.index:
            self.index = index
            self.changed.emit()
            self.channelRequested.emit(self.channels[index]['id'])


class EpgTimeline(QWidget):
    """Time grid aligned to the actual visible channel buttons on the right."""
    eventSelected = Signal(object, object)
    backgroundTapped = Signal()

    def __init__(self, controls):
        super().__init__(controls)
        self.controls = controls
        self.offset = 0
        self.window_seconds = 2 * 60 * 60
        self.hits = []
        self.press_position = None
        self.press_offset = 0
        self.clock = time.time
        self.timer = QTimer(self)
        self.timer.setInterval(30000)
        self.timer.timeout.connect(self.update)
        self.timer.start()
        self.setMinimumWidth(220)
        self.setAccessibleName('Časová osa televizního programu')

    def time_bounds(self):
        now = self.clock()
        return now - self.window_seconds / 2 + self.offset, now

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setClipRect(self.rect())
        painter.fillRect(self.rect(), QColor(20, 24, 30, 210))
        self.hits = []
        width = self.width()
        start, now = self.time_bounds()
        scale = width / self.window_seconds
        # Half-hour tick labels are rendered in the header, above the rows.
        self.controls.timeline_header.update()
        any_events = False
        for row in self.controls.rows:
            index = row.property('channelIndex')
            if not 0 <= index < len(self.controls.model.channels):
                continue
            channel = self.controls.model.channels[index]
            y = self.mapFromGlobal(row.mapToGlobal(row.rect().topLeft())).y()
            height = row.height()
            painter.setPen(QColor('#46515e'))
            painter.drawLine(0, y + height + 2, width, y + height + 2)
            if index == self.controls.model.index:
                painter.fillRect(0, y, width, height, QColor(51, 87, 124, 65))
            for programme in channel.get('events', []):
                begin, stop = programme.get('start'), programme.get('stop')
                if not isinstance(begin, (int, float)) or not isinstance(stop, (int, float)) or stop <= begin:
                    continue
                if stop <= start or begin >= start + self.window_seconds:
                    continue
                x = max(0, (begin - start) * scale)
                right = min(width, (stop - start) * scale)
                rect = QRectF(x + 2, y + 3, max(1, right - x - 4), max(1, height - 6))
                painter.setPen(QPen(QColor('#6f8ca8'), 1))
                painter.setBrush(QColor('#33577c') if begin <= now < stop else QColor('#29333f'))
                painter.drawRoundedRect(rect, 4, 4)
                painter.save()
                painter.setClipRect(rect)
                painter.setPen(QColor('#e5e9ef'))
                text = str(programme.get('title', 'Bez názvu'))
                text = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, max(0, int(rect.width()) - 12))
                painter.drawText(rect.adjusted(6, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter, text)
                painter.restore()
                self.hits.append((rect, channel, programme))
                any_events = True
        if not any_events:
            painter.setPen(QColor('#b2bcc8'))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'Program zatím není dostupný')
        marker = (now - start) * scale
        if 0 <= marker <= width:
            painter.setPen(QPen(QColor('#ef6464'), 2))
            painter.drawLine(int(marker), 0, int(marker), self.height())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_position = event.position()
            self.press_offset = self.offset
            event.accept()

    def mouseMoveEvent(self, event):
        if self.press_position is not None:
            self.offset = self.press_offset - (event.position().x() - self.press_position.x()) * self.window_seconds / max(1, self.width())
            self.update()
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.press_position is None:
            return
        distance = (event.position() - self.press_position).manhattanLength()
        self.press_position = None
        if distance < 10:
            for rect, channel, programme in self.hits:
                if rect.contains(event.position()):
                    self.eventSelected.emit(channel, programme)
                    break
            else:
                self.backgroundTapped.emit()
        event.accept()


class TimelineHeader(QWidget):
    def __init__(self, controls):
        super().__init__(controls)
        self.controls = controls
        self.setFixedHeight(24)

    def paintEvent(self, event):
        timeline = self.controls.timeline
        start, now = timeline.time_bounds()
        painter = QPainter(self)
        painter.setPen(QColor('#bdc8d6'))
        tick = (int(start) // 1800 + 1) * 1800
        while tick < start + timeline.window_seconds:
            x = int((tick - start) / timeline.window_seconds * self.width())
            painter.drawText(x + 3, 17, datetime.fromtimestamp(tick).strftime('%H:%M'))
            tick += 1800
        x = int((now - start) / timeline.window_seconds * self.width())
        if 0 <= x <= self.width():
            painter.fillRect(x - 24, 0, 48, 24, QColor('#722f36'))
            painter.setPen(QColor('#ffffff'))
            painter.drawText(QRectF(x - 24, 0, 48, 24), Qt.AlignmentFlag.AlignCenter, 'Teď')


class LiveTvControls(QWidget):
    backgroundTapped = Signal()

    def __init__(self, parent=None, model=None):
        super().__init__(parent)
        self.setObjectName('liveTvControls')
        self.setStyleSheet("""QWidget#liveTvControls {background:rgba(20,24,30,215);}
            QLabel {background:transparent;}
            QPushButton {background:rgba(35,42,52,225);}
            QPushButton:checked {background:#33577c;border:2px solid #89b7e5;}
        """)
        self.setMinimumSize(560, 344)
        root = QGridLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(4)
        root.setColumnStretch(0, 1)
        root.setRowStretch(1, 1)
        modes = QHBoxLayout()
        modes.setSpacing(4)
        self.mode_buttons = []
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        for index, title in enumerate(['Seznam', 'Detail kanálu', 'Detail pořadu']):
            button = QPushButton(title)
            button.setCheckable(True)
            button.setMinimumHeight(40)
            self.mode_group.addButton(button, index)
            self.mode_buttons.append(button)
            modes.addWidget(button, 1)
        self.mode_buttons[0].setChecked(True)
        root.addLayout(modes, 0, 0)
        self.pages = QStackedWidget()
        self.timeline = EpgTimeline(self)
        self.timeline_header = TimelineHeader(self)
        self.timeline_page = QWidget()
        epg_layout = QVBoxLayout(self.timeline_page)
        epg_layout.setContentsMargins(0, 0, 0, 0)
        epg_layout.setSpacing(0)
        epg_layout.addWidget(self.timeline_header)
        epg_layout.addWidget(self.timeline, 1)
        self.pages.addWidget(self.timeline_page)
        self.program = QLabel()
        self.program.setTextFormat(Qt.TextFormat.PlainText)
        self.program.setWordWrap(True)
        self.program.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.pages.addWidget(self.program)
        self.explicit_event = None
        self.detail_channel_id = None
        self.event_detail = QLabel()
        self.event_detail.setTextFormat(Qt.TextFormat.PlainText)
        self.event_detail.setWordWrap(True)
        self.event_detail.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.pages.addWidget(self.event_detail)
        self.mode_group.idClicked.connect(self.pages.setCurrentIndex)
        self.mode_group.idClicked.connect(lambda index: self.refresh_event_detail())
        self.timeline.timer.timeout.connect(self.refresh_event_detail)
        self.timeline.eventSelected.connect(self.show_event)
        self.timeline.backgroundTapped.connect(self.backgroundTapped)
        root.addWidget(self.pages, 1, 0)
        bottom = QHBoxLayout()
        now = QPushButton('Teď')
        now.clicked.connect(self.reset_time)
        bottom.addWidget(now)
        self.red_button = QPushButton('🔴 Červené tlačítko')
        self.red_button.setEnabled(False)
        self.red_button.setToolTip('HbbTV zatím není připojené; vyžaduje samostatnou podporu.')
        bottom.addWidget(self.red_button, 1)
        self.back_button = QPushButton('← Zpět k obrazu')
        self.back_button.hide()
        bottom.addWidget(self.back_button)
        root.addLayout(bottom, 2, 0)
        self.actions = {}
        for action, label, step, row in [('previous', '▲', -1, 0), ('next', '▼', 1, 2)]:
            button = QPushButton(label)
            button.setAccessibleName('Předchozí kanál' if step < 0 else 'Další kanál')
            button.setFixedSize(264, 44)
            button.clicked.connect(lambda checked=False, step=step: self.model.select(self.model.index + step))
            self.actions[action] = button
            root.addWidget(button, row, 1)
        channel_pane = QWidget()
        channel_pane.setFixedWidth(264)
        self.rows_layout = QVBoxLayout(channel_pane)
        # The top inset matches the time labels above the programme grid.
        self.rows_layout.setContentsMargins(0, 24, 0, 0)
        self.rows_layout.setSpacing(4)
        root.addWidget(channel_pane, 1, 1)
        self.rows = []
        self.model = None
        self.set_model(model or ChannelSelection(self))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.backgroundTapped.emit()
            event.accept()

    def reset_time(self):
        self.timeline.offset = 0
        self.timeline.update()

    def render_event(self, channel, programme):
        begin = datetime.fromtimestamp(programme['start']).strftime('%d.%m. %H:%M')
        stop = datetime.fromtimestamp(programme['stop']).strftime('%H:%M')
        self.event_detail.setText(f"{channel['name']}\n\n{programme.get('title', 'Bez názvu')}\n{begin}–{stop}\n\n{programme.get('description', 'Popis není dostupný.')}")

    def show_event(self, channel, programme):
        self.explicit_event = (channel, programme)
        self.render_event(channel, programme)
        self.mode_buttons[2].setChecked(True)
        self.pages.setCurrentIndex(2)

    def refresh_event_detail(self):
        channel = self.model.channels[self.model.index] if self.model.index >= 0 else None
        channel_id = channel['id'] if channel else None
        if channel_id != self.detail_channel_id:
            self.explicit_event = None
            self.detail_channel_id = channel_id
        if self.explicit_event is not None:
            self.render_event(*self.explicit_event)
            return
        if channel is None:
            self.event_detail.setText('Aktuální pořad není dostupný.\n\nTV zdroj není připojený.')
            return
        now = self.timeline.clock()
        for programme in channel.get('events', []):
            begin, stop = programme.get('start'), programme.get('stop')
            if isinstance(begin, (int, float)) and isinstance(stop, (int, float)) and begin <= now < stop:
                self.render_event(channel, programme)
                return
        title = channel.get('now')
        self.event_detail.setText(f"{channel['name']}\n\n{title}\n\nPodrobnosti pořadu nejsou dostupné."
                                 if title else f"{channel['name']}\n\nAktuální pořad není dostupný v EPG.")

    def set_model(self, model):
        if self.model is model:
            return
        if self.model is not None:
            self.model.changed.disconnect(self.refresh)
        self.explicit_event = None
        self.detail_channel_id = None
        self.model = model
        model.changed.connect(self.refresh)
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def refresh(self):
        count = max(5, (self.height() - 136) // 44)
        if count % 2 == 0:
            count -= 1
        while len(self.rows) > count:
            button = self.rows.pop()
            self.rows_layout.removeWidget(button)
            button.deleteLater()
        while len(self.rows) < count:
            button = QPushButton()
            button.setCheckable(True)
            button.setMinimumHeight(36)
            button.clicked.connect(lambda checked=False, button=button: self.model.select(button.property('channelIndex')))
            self.rows_layout.addWidget(button, 1)
            self.rows.append(button)
        current = self.model.channels[self.model.index] if self.model.index >= 0 else None
        self.program.setText(
            f"{current['name']}\n\n{current.get('description', '')}\n\nPrávě běží: {current.get('now', '—')}\n\nNásleduje: {current.get('next', '—')}"
            if current else 'Program zatím není dostupný.\n\nTV zdroj není připojený.')
        middle = count // 2
        for offset, button in enumerate(self.rows):
            index = self.model.index + offset - middle
            valid = 0 <= index < len(self.model.channels)
            button.setProperty('channelIndex', index)
            button.setText(self.model.channels[index]['name'] if valid else
                           'Žádné kanály' if offset == middle and not self.model.channels else '—')
            button.setEnabled(valid)
            button.setChecked(valid and offset == middle)
            button.setToolTip(button.text() if valid else '')
        self.actions['previous'].setEnabled(self.model.index > 0)
        self.actions['next'].setEnabled(0 <= self.model.index < len(self.model.channels) - 1)
        self.refresh_event_detail()
        self.timeline.update()


class LiveTvPage(QWidget):
    def __init__(self, spec, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.selection = ChannelSelection(self)
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.video = QLabel('Živá TV\n\nTV zdroj není připojený')
        self.video.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video.setStyleSheet('background:#101216;font-size:24px;')
        layout.addWidget(self.video, 0, 0)
        self.controls = LiveTvControls(self, self.selection)
        layout.addWidget(self.controls, 0, 0)
        self.controls.hide()
        self.external = False
        self.video.installEventFilter(self)
        self.controls.backgroundTapped.connect(self.toggle_controls)
        self.controls.back_button.setVisible(True)
        self.controls.back_button.clicked.connect(lambda: self.show_controls(False))

    def eventFilter(self, watched, event):
        if watched is self.video and event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self.toggle_controls()
            return True
        return super().eventFilter(watched, event)

    def toggle_controls(self):
        self.show_controls(self.controls.isHidden())

    def show_controls(self, visible):
        self.controls.setVisible(bool(visible) and not self.external)

    def set_external(self, external):
        self.external = external
        self.controls.back_button.setVisible(not external)
        self.show_controls(False)
