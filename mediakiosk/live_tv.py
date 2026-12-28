"""Live TV surfaces and shared channel selection, ready for a playback backend."""
from PySide6.QtCore import Qt, QObject, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton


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


class LiveTvControls(QWidget):
    def __init__(self, parent=None, model=None):
        super().__init__(parent)
        self.setObjectName('liveTvControls')
        self.setStyleSheet('''QWidget#liveTvControls {background:rgba(20,24,30,215);}
            QLabel {background:transparent;}
            QPushButton {background:rgba(35,42,52,225);}
            QPushButton:checked {background:#33577c;border:2px solid #89b7e5;}
        ''')
        self.setMinimumSize(520, 304)
        root = QHBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        left = QVBoxLayout()
        root.addLayout(left, 1)
        title = QLabel('Televizní program · EPG')
        left.addWidget(title)
        self.program = QLabel()
        self.program.setWordWrap(True)
        self.program.setAlignment(Qt.AlignmentFlag.AlignTop)
        left.addWidget(self.program, 1)
        self.red_button = QPushButton('🔴 Červené tlačítko')
        self.red_button.setEnabled(False)
        self.red_button.setToolTip('HbbTV zatím není připojené; vyžaduje samostatnou podporu.')
        left.addWidget(self.red_button)
        # Reserve a separate strip below the left pane for the local overlay toggle.
        left.addSpacing(52)
        channel_pane = QWidget()
        channel_pane.setFixedWidth(264)
        root.addWidget(channel_pane)
        self.layout = QVBoxLayout(channel_pane)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(4)
        self.actions = {}
        for action, label, step in [('previous', '▲', -1), ('next', '▼', 1)]:
            button = QPushButton(label)
            button.setAccessibleName('Předchozí kanál' if step < 0 else 'Další kanál')
            button.setFixedHeight(44)
            button.clicked.connect(lambda checked=False, step=step: self.model.select(self.model.index + step))
            self.actions[action] = button
        self.layout.addWidget(self.actions['previous'])
        self.rows_layout = QVBoxLayout()
        self.rows_layout.setSpacing(4)
        self.layout.addLayout(self.rows_layout, 1)
        self.layout.addWidget(self.actions['next'])
        self.rows = []
        self.model = None
        self.set_model(model or ChannelSelection(self))

    def set_model(self, model):
        if self.model is model:
            return
        if self.model is not None:
            self.model.changed.disconnect(self.refresh)
        self.model = model
        model.changed.connect(self.refresh)
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def refresh(self):
        # Odd row count keeps the current channel in the exact middle.
        count = max(5, (self.height() - 112) // 44)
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
            f"{current['name']}\n\nPrávě běží: {current.get('now', '—')}\n\nNásleduje: {current.get('next', '—')}"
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
        self.overlay_toggle = QPushButton('Ovládání / EPG')
        self.overlay_toggle.setCheckable(True)
        self.overlay_toggle.setMinimumHeight(44)
        self.overlay_toggle.clicked.connect(self.show_controls)
        layout.addWidget(self.overlay_toggle, 0, 0,
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)

    def show_controls(self, visible):
        visible = bool(visible) and not self.external
        self.controls.setVisible(visible)
        self.overlay_toggle.setChecked(visible)
        self.overlay_toggle.setText('Skrýt ovládání' if visible else 'Ovládání / EPG')

    def set_external(self, external):
        self.external = external
        self.show_controls(False)
        self.overlay_toggle.setVisible(not external)
