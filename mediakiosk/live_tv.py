"""Live TV surfaces; tuner and playback integration will supply their state later."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox


class LiveTvControls(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        title = QLabel('Živá TV')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        self.status = QLabel('TV zdroj není připojený. Stanice a program budou dostupné po připojení Tvheadendu.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.channels = QComboBox()
        self.channels.addItem('Zatím nejsou dostupné žádné stanice')
        self.channels.setEnabled(False)
        layout.addWidget(self.channels)
        self.program = QLabel('Právě běží: —\nNásleduje: —')
        self.program.setWordWrap(True)
        layout.addWidget(self.program)
        row = QHBoxLayout()
        self.actions = {}
        for action, label in [('previous', 'Předchozí stanice'), ('play', 'Přehrát / pauza'), ('next', 'Další stanice')]:
            button = QPushButton(label)
            button.setMinimumHeight(52)
            button.setEnabled(False)
            button.setToolTip('Dostupné po připojení TV zdroje a přehrávače.')
            row.addWidget(button)
            self.actions[action] = button
        layout.addLayout(row)
        layout.addStretch()


class LiveTvPage(QWidget):
    def __init__(self, spec, parent=None):
        super().__init__(parent)
        self.spec = spec
        layout = QVBoxLayout(self)
        self.video = QLabel('Živá TV\n\nTV zdroj není připojený')
        self.video.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.video.setStyleSheet('background:#101216;font-size:24px;')
        layout.addWidget(self.video, 1)
        self.controls = LiveTvControls(self)
        layout.addWidget(self.controls)

    def set_external(self, external):
        self.controls.setVisible(not external)
