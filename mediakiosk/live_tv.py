"""Live TV surfaces, shared channel selection and optional Tvheadend source."""
from datetime import datetime
import time
from PySide6.QtCore import Qt, QObject, Signal, QEvent, QRectF, QTimer
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, QButtonGroup, QStackedWidget, QListWidget


class ChannelSelection(QObject):
    changed = Signal()
    channelRequested = Signal(str)
    reloadRequested = Signal()
    stopRequested = Signal()
    playRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.channels = []
        self.index = -1
        self.status = "TV zdroj není připojený"
        self.state = "stopped"

    def set_channels(self, channels, current_id=None):
        """Accept backend channel dictionaries with unique id and name fields."""
        previous = current_id or (self.channels[self.index]['id'] if self.index >= 0 else None)
        self.channels = [dict(channel) for channel in channels]
        self.index = next((i for i, channel in enumerate(self.channels)
                           if channel['id'] == previous), 0 if self.channels else -1)
        self.changed.emit()

    def select(self, index):
        if 0 <= index < len(self.channels):
            if index != self.index:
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
        for title, signal in [('↻', 'reloadRequested'), ('▶', 'playRequested'), ('■', 'stopRequested')]:
            button = QPushButton(title)
            button.setAccessibleName({'↻':'Obnovit stanice a EPG', '▶':'Přehrát stanici', '■':'Zastavit TV'}[title])
            button.clicked.connect(lambda checked=False, signal=signal: getattr(self.model, signal).emit())
            bottom.addWidget(button)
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
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        root.addWidget(self.status, 3, 0, 1, 2)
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
        self.status.setText(self.model.status)
        count = max(5, (self.height() - 160) // 44)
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
            channel = self.model.channels[index] if valid else {}
            number = channel.get('number', 0)
            label = (f'{number:g} · ' if isinstance(number, (int,float)) and number else '') + channel.get('name', '')
            if valid and channel.get('now') and channel['now'] != '—': label += '\n'+str(channel['now'])
            button.setText(label if valid else
                           'Žádné kanály' if offset == middle and not self.model.channels else '—')
            button.setEnabled(valid)
            button.setChecked(valid and offset == middle)
            button.setToolTip((button.text()+'\n'+str(channel.get('now', '—'))) if valid else '')
        self.actions['previous'].setEnabled(self.model.index > 0)
        self.actions['next'].setEnabled(0 <= self.model.index < len(self.model.channels) - 1)
        self.refresh_event_detail()
        self.timeline.update()


class TvChannelOverlay(QWidget):
    """TV-side selection cursor; tuning happens only after confirmation."""
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setObjectName('tvChannelOverlay')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("""
            QWidget#tvChannelOverlay {background:rgba(16,20,27,220);border:1px solid rgba(255,255,255,110);border-radius:8px;}
            QWidget#tvChannelOverlay QLabel {background:transparent;border:0;color:#ffffff;font-size:24px;}
            QListWidget#tvChannelList {background:transparent;border:0;color:#ffffff;font-size:26px;}
            QListWidget#tvChannelList::item {padding:14px;}
            QListWidget#tvChannelList::item:selected {background:rgba(60,112,164,205);color:#ffffff;}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.addWidget(QLabel('Stanice'))
        self.list = QListWidget()
        self.list.setObjectName('tvChannelList')
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.viewport().setStyleSheet('background:transparent;')
        self.list.setAccessibleName('Výběr televizní stanice')
        layout.addWidget(self.list, 1)
        hint = QLabel('↑ ↓ Vybrat · OK Přepnout\n↩ Zpět k obrazu')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.list.itemClicked.connect(lambda item: self.confirm())
        page.selection.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        self.list.clear()
        self.list.addItems([str(channel['name']) for channel in self.page.selection.channels])
        if self.list.count():
            self.list.setCurrentRow(self.page.selection.index)
        else:
            self.list.addItem('Žádné stanice · TV zdroj není připojený')
            self.list.item(0).setFlags(Qt.ItemFlag.NoItemFlags)

    def move(self, step):
        if not self.page.selection.channels:
            return
        row = max(0, min(len(self.page.selection.channels) - 1, self.list.currentRow() + step))
        self.list.setCurrentRow(row)
        self.list.scrollToItem(self.list.currentItem())

    def confirm(self):
        if not self.page.selection.channels:
            return
        self.page.selection.select(self.list.currentRow())
        self.page.show_controls(False)


class TvProgrammeInfo(QWidget):
    """Current programme of the tuned channel, independent of the browse cursor."""
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.setObjectName('tvProgrammeInfo')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet("""
            QWidget#tvProgrammeInfo {background:rgba(16,20,27,220);border:1px solid rgba(255,255,255,110);border-radius:8px;}
            QWidget#tvProgrammeInfo QLabel {background:transparent;border:0;color:#ffffff;font-size:24px;}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setWordWrap(True)
        layout.addWidget(self.text)
        page.selection.changed.connect(self.refresh)
        page.controls.timeline.timer.timeout.connect(self.refresh)
        self.refresh()

    def refresh(self):
        model = self.page.selection
        if not 0 <= model.index < len(model.channels):
            self.text.setText('Aktuální pořad není dostupný.\nTV zdroj není připojený.')
            return
        channel = model.channels[model.index]
        now = self.page.controls.timeline.clock()
        programme = next((event for event in channel.get('events', [])
                          if isinstance(event.get('start'), (int, float))
                          and isinstance(event.get('stop'), (int, float))
                          and event['start'] <= now < event['stop']), None)
        lines = [str(channel['name']) + ' · Právě sledujete']
        if programme:
            lines.append(str(programme.get('title') or 'Pořad bez názvu'))
            try:
                begin = datetime.fromtimestamp(programme['start']).strftime('%H:%M')
                end = datetime.fromtimestamp(programme['stop']).strftime('%H:%M')
                lines.append(begin + '–' + end)
            except (ValueError, OverflowError, OSError):
                pass
            description = str(programme.get('description') or 'Popis není dostupný.')
            lines.append(description[:480] + ('…' if len(description) > 480 else ''))
        else:
            lines.append(str(channel.get('now') or 'Aktuální pořad není dostupný v EPG.'))
        self.text.setText('\n'.join(lines))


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
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.channel_overlay = TvChannelOverlay(self)
        layout.addWidget(self.channel_overlay, 0, 0, Qt.AlignmentFlag.AlignRight)
        self.channel_overlay.hide()
        self.programme_info = TvProgrammeInfo(self)
        layout.addWidget(self.programme_info, 0, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft)
        self.programme_info.hide()
        self.info_selection = ChannelSelection(self)
        self.info_controls = LiveTvControls(self, self.info_selection)
        layout.addWidget(self.info_controls, 0, 0)
        self.info_controls.hide()
        self.info_controls.mode_buttons[0].setText('EPG')
        self.info_controls.setToolTip('≡: pořad / stanice / EPG · ↑↓: stanice · ←→: čas · OK: detail pořadu · Zpět: obraz')
        self.info_mode = -1
        self.info_controls.back_button.show()
        self.info_controls.back_button.clicked.connect(self.close_info)
        self.info_controls.backgroundTapped.connect(self.close_info)
        self.info_selection.reloadRequested.connect(self.selection.reloadRequested.emit)
        self.info_selection.playRequested.connect(self.confirm_info_channel)
        self.info_selection.stopRequested.connect(self.selection.stopRequested.emit)
        self.video.installEventFilter(self)
        self.controls.backgroundTapped.connect(self.toggle_controls)
        self.controls.back_button.setVisible(True)
        self.controls.back_button.clicked.connect(lambda: self.show_controls(False))

    def connect_backend(self, config, audio, prepare=None, player_factory=None):
        """Called only for the configured TV app; frontend demos need no backend."""
        self.service = None
        self.status_overlay = QLabel(self)
        self.status_overlay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_overlay.setTextFormat(Qt.TextFormat.PlainText)
        self.status_overlay.setWordWrap(True)
        self.status_overlay.setStyleSheet('background:rgba(16,18,22,220);font-size:24px;')
        self.status_overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.layout().addWidget(self.status_overlay, 0, 0)
        try:
            if player_factory is None:
                from .tv_player import MpvVideo
                player_factory = MpvVideo
            from .tv_service import TvService
            player = player_factory(audio, self)
            self.layout().removeWidget(self.video)
            self.video.deleteLater()
            self.video = player
            self.layout().addWidget(player, 0, 0)
            player.installEventFilter(self)
            self.service = TvService(self, config, player, prepare)
            self.status_overlay.raise_()
        except (ImportError, RuntimeError, OSError, ValueError):
            self.selection.status = 'Živá TV není připravená. Ověř --with-tv, nastavení backendu a soukromé přihlašovací údaje.'
            self.selection.changed.emit()
            self.show_status(self.selection.status, True)

    def show_status(self, text, visible=True):
        if hasattr(self, 'status_overlay'):
            self.status_overlay.setText(text)
            background = 'rgba(16,18,22,220)' if self.selection.state == 'loading' else '#101216'
            self.status_overlay.setStyleSheet('background:'+background+';font-size:24px;')
            self.status_overlay.setVisible(visible)
            if visible:
                self.status_overlay.raise_()
                for overlay in (self.controls, self.programme_info, self.channel_overlay, self.info_controls):
                    overlay.raise_()

    def activate(self):
        if getattr(self, 'service', None): self.service.activate()

    def deactivate(self):
        if getattr(self, 'service', None): self.service.deactivate()

    def media_command(self, code):
        if code == 166:
            self.selection.stopRequested.emit()
        elif code == 164:
            (self.selection.stopRequested if self.selection.state in ('playing','loading') else self.selection.playRequested).emit()
        elif code in (163,165):
            self.selection.select(self.selection.index + (1 if code == 163 else -1))

    def shutdown(self):
        if getattr(self, 'service', None): self.service.shutdown()

    def eventFilter(self, watched, event):
        if watched is self.video and event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self.toggle_controls()
            return True
        return super().eventFilter(watched, event)

    def confirm_info_channel(self):
        if self.info_selection.index < 0:return
        id=self.info_selection.channels[self.info_selection.index]['id']
        index=next((i for i,c in enumerate(self.selection.channels) if c['id']==id),-1)
        if index>=0:self.selection.select(index)

    def close_info(self):
        self.info_controls.hide()
        self.info_mode=-1
        self.setFocus()

    def show_info(self):
        if self.info_controls.isHidden():
            current=(self.selection.channels[self.selection.index]['id']
                     if self.selection.index>=0 else None)
            self.info_selection.set_channels(self.selection.channels,current)
            self.info_selection.status=self.selection.status
            self.info_mode=-1
            self.show_controls(False)
        self.info_mode=(self.info_mode+1)%3
        page=(2,1,0)[self.info_mode]
        self.info_controls.mode_buttons[page].setChecked(True)
        self.info_controls.pages.setCurrentIndex(page)
        self.info_controls.refresh()
        self.info_controls.show(); self.info_controls.raise_()
        self.setFocus()

    def toggle_controls(self):
        active = self.channel_overlay if self.external else self.controls
        self.show_controls(active.isHidden())

    def show_controls(self, visible):
        self.close_info()
        self.controls.setVisible(bool(visible) and not self.external)
        self.channel_overlay.setVisible(bool(visible) and self.external)
        self.programme_info.setVisible(bool(visible) and self.external)
        if visible and self.external:
            self.channel_overlay.refresh()
            self.programme_info.refresh()
            self.programme_info.raise_()
            self.channel_overlay.raise_()
        self.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.channel_overlay.setFixedWidth(min(440, max(240, self.width() // 3)))
        self.programme_info.setFixedWidth(max(1, self.width() - self.channel_overlay.width() - 24))

    def remote_navigation(self, action):
        if action=='context_menu':
            self.show_info(); return True
        if action=='back' and not self.info_controls.isHidden():
            self.close_info(); return True
        if not self.info_controls.isHidden():
            controls=self.info_controls
            if action in ('up','down'):
                self.info_selection.select(self.info_selection.index+(-1 if action=='up' else 1))
            elif action in ('left','right'):
                controls.timeline.offset+=(-1800 if action=='left' else 1800)
                controls.timeline.update(); controls.timeline_header.update()
            elif action=='activate' and controls.pages.currentIndex()==0:
                channel=(self.info_selection.channels[self.info_selection.index]
                         if self.info_selection.index>=0 else None)
                when=controls.timeline.clock()+controls.timeline.offset
                programme=next((p for p in (channel or {}).get('events',[])
                                if p.get('start',float('inf'))<=when<p.get('stop',0)),None)
                if programme:controls.show_event(channel,programme)
            return action in ('up','down','left','right','activate')
        if not self.external:
            if action in ('up', 'down'):
                self.show_controls(True)
                self.selection.select(self.selection.index + (-1 if action == 'up' else 1))
                return True
            if action == 'activate':
                self.toggle_controls()
                return True
            return False
        if action in ('up', 'down'):
            if self.channel_overlay.isHidden():self.show_controls(True)
            self.channel_overlay.move(-1 if action == 'up' else 1)
            return True
        if action == 'activate':
            if self.channel_overlay.isHidden():self.show_controls(True)
            else:self.channel_overlay.confirm()
            return True
        return False

    def keyPressEvent(self, event):
        if not event.modifiers():
            actions = {Qt.Key.Key_Up: 'up', Qt.Key.Key_Down: 'down',
                       Qt.Key.Key_Return: 'activate', Qt.Key.Key_Enter: 'activate'}
            action = actions.get(event.key())
            if action:
                if action != 'activate' or not event.isAutoRepeat():self.remote_navigation(action)
                event.accept()
                return
            if event.key() in (Qt.Key.Key_Pause, Qt.Key.Key_Escape):
                self.show_controls(False)
                event.accept()
                return
        super().keyPressEvent(event)

    def set_external(self, external):
        self.external = external
        self.controls.back_button.setVisible(not external)
        self.show_controls(bool(external))
