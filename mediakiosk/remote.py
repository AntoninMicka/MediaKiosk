from PySide6.QtCore import Qt, QEvent, QTimer, QPointF
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QPushButton, QLabel, QTabWidget, QComboBox, QSizePolicy


class TouchKeyButton(QPushButton):
    """Keep a native touch sequence even when key injection changes X focus."""
    def __init__(self,label):
        super().__init__(label)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.touch_active=False; self.was_checked=False; self.touch_repeat_enabled=False
        self.touch_repeat=QTimer(self); self.touch_repeat.setSingleShot(True)
        self.touch_repeat.timeout.connect(self.repeat_touch)
    def repeat_touch(self):
        if self.touch_active and self.isDown() and not self.isCheckable():
            self.pressed.emit(); self.touch_repeat.start(self.autoRepeatInterval())
    def event(self,event):
        kind=event.type()
        if kind==QEvent.Type.TouchBegin and self.isEnabled():
            self.touch_active=True; self.was_checked=self.isChecked()
            self.touch_repeat_enabled=self.autoRepeat(); self.setAutoRepeat(False); self.setDown(True)
            if self.isCheckable():self.setChecked(not self.was_checked)
            self.pressed.emit()
            if self.touch_repeat_enabled and not self.isCheckable():self.touch_repeat.start(self.autoRepeatDelay())
            event.accept(); return True
        if kind==QEvent.Type.TouchUpdate and self.touch_active:
            event.accept(); return True
        if kind in (QEvent.Type.TouchEnd,QEvent.Type.TouchCancel) and self.touch_active:
            self.touch_active=False; self.touch_repeat.stop(); self.setDown(False); self.setAutoRepeat(self.touch_repeat_enabled)
            if kind==QEvent.Type.TouchCancel and self.isCheckable():self.setChecked(self.was_checked)
            self.released.emit()
            if kind==QEvent.Type.TouchEnd:self.clicked.emit()
            event.accept(); return True
        return super().event(event)
    def hideEvent(self,event):
        if self.touch_active:
            self.touch_active=False; self.touch_repeat.stop(); self.setDown(False); self.setAutoRepeat(self.touch_repeat_enabled); self.released.emit()
        super().hideEvent(event)


def button(label, code, manager, modifier=False):
    b = TouchKeyButton(label)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if modifier:
        b.setCheckable(True)
        b.toggled.connect(lambda down: manager.key(code,down))
    else:
        b.setAutoRepeat(code < 256)
        b.setAutoRepeatDelay(450)
        b.setAutoRepeatInterval(65)
        b.pressed.connect(lambda: manager.key(code,True))
        b.released.connect(lambda: manager.key(code,False))
    return b


class MultimediaKeysWidget(QWidget):
    def __init__(self, manager,media=None):
        super().__init__()
        grid = QGridLayout(self)
        for i,(title,code) in enumerate([('⏮ Previous',165),('⏪ Rewind',168),('▶ / ⏸',164),('■ Stop',166),('⏩ Forward',208),('⏭ Next',163)]):
            b=button(title,code,manager) if media is None else TouchKeyButton(title)
            if media is not None:
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.clicked.connect(lambda checked=False,code=code:media(code))
            grid.addWidget(b,i//3,i%3)


class VirtualKeyboardWidget(QWidget):
    def __init__(self, manager):
        super().__init__()
        self.manager=manager
        root=QVBoxLayout(self); root.setContentsMargins(4,4,4,4); root.setSpacing(2)
        self.layout_choice=QComboBox(); self.layout_choice.addItems(['EN (XKB us)','CZ (XKB cz)'])
        root.addWidget(self.layout_choice)
        info=QLabel('Rozložení popisků musí odpovídat XKB cílové relace. Shift / AltGr: symboly.'); info.setWordWrap(True); root.addWidget(info)
        self.number_buttons=[]; self.letter_buttons={}
        rows=[ [('Esc',1)]+[(f'F{i}',58+i if i<=10 else 76+i) for i in range(1,13)],
              [('`',41)]+[(str(i%10),i+1) for i in range(1,11)]+[('-',12),('=',13),('⌫',14)],
              [('Tab',15)]+list(zip('qwertyuiop',range(16,26)))+[('[',26),(']',27),('\\',43)],
              list(zip('asdfghjkl',range(30,39)))+[(';',39),("'",40),('Enter',28)],
              list(zip('zxcvbnm',range(44,51)))+[(',',51),('.',52),('/',53)],
              [('Ctrl',29),('Alt',56),('Shift',42),('Super',125),('Space',57),('AltGr',100),('Caps',58)],
              [('Home',102),('End',107),('PgUp',104),('PgDn',109),('Insert',110),('Delete',111),('←',105),('↑',103),('↓',108),('→',106)]]
        for index,row in enumerate(rows):
            line=QHBoxLayout(); line.setSpacing(2)
            for label,code in row:
                b=button(label,code,manager,label in ('Ctrl','Alt','Shift','Super','AltGr'))
                b.setMinimumWidth(0); b.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
                line.addWidget(b,3 if label=='Space' else 1)
                if index==1:self.number_buttons.append(b)
                if label in ('y','z','[',']',';',"'",'\\',',','.','/') :self.letter_buttons[label]=b
            root.addLayout(line)
        self.layout_choice.currentIndexChanged.connect(self.labels)
    def labels(self,index):
        self.reset()
        labels=[';','+','ě','š','č','ř','ž','ý','á','í','é','=','´','⌫'] if index else ['`','1','2','3','4','5','6','7','8','9','0','-','=','⌫']
        for b,label in zip(self.number_buttons,labels):b.setText(label)
        cz={'y':'z','z':'y','[':'ú',']':')',';':'ů',"'":'§','\\':'¨',',':',','.':'.','/':'-'}
        for label,b in self.letter_buttons.items():b.setText(cz[label] if index else label)
    def reset(self):
        for b in self.findChildren(QPushButton):
            if b.isCheckable():b.setChecked(False)
        self.manager.release_all()


class TouchpadWidget(QWidget):
    def __init__(self,manager):
        super().__init__(); self.manager=manager; self.last=None; self.origin=None; self.moved=False; self.multi=False; self.scroll=QPointF()
        root=QVBoxLayout(self); root.setContentsMargins(4,4,4,4); root.setSpacing(2)
        self.pad=QLabel('Touchpad: pohyb · klepnutí: levý klik · dva prsty: scroll\nPro přetažení zapni Držet levé a pohybuj prstem.')
        self.pad.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pad.setStyleSheet('background:#28313e;border:1px solid #65758b;')
        self.pad.setMinimumHeight(100)
        self.pad.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.pad.installEventFilter(self); root.addWidget(self.pad,1)
        row=QHBoxLayout()
        for title,code in [('Levé',272),('Pravé',273)]:row.addWidget(button(title,code,manager))
        row.addWidget(button('Držet levé (drag)',272,manager,True))
        root.addLayout(row)
    def begin_pointer(self,pos):
        self.last=QPointF(pos); self.origin=QPointF(pos); self.moved=False; self.multi=False; self.scroll=QPointF()
    def move_pointer(self,pos,count=1):
        pos=QPointF(pos)
        if self.last is None:self.begin_pointer(pos); return
        self.multi=self.multi or count>1
        if self.origin is not None and (pos-self.origin).manhattanLength()>6:self.moved=True
        delta=pos-self.last
        if count>1:
            self.scroll+=delta
            wheel=int(-self.scroll.y()/8); horizontal=int(self.scroll.x()/8)
            if wheel or horizontal:
                self.manager.relative(wheel=wheel,horizontal=horizontal)
                self.scroll-=QPointF(horizontal*8,-wheel*8)
        elif self.moved:self.manager.relative(round(delta.x()),round(delta.y()))
        self.last=pos
    def end_pointer(self,cancel=False):
        if not cancel and self.origin is not None and not self.moved and not self.multi:
            self.manager.key(272,True); self.manager.key(272,False)
        if cancel:self.manager.release_all()
        self.last=self.origin=None
    def eventFilter(self,obj,event):
        kind=event.type()
        if kind in (QEvent.Type.TouchBegin,QEvent.Type.TouchUpdate,QEvent.Type.TouchEnd,QEvent.Type.TouchCancel):
            points=event.points()
            pos=points[0].position() if points else None
            if kind==QEvent.Type.TouchBegin and pos is not None:
                self.begin_pointer(pos); self.multi=len(points)>1
            elif kind==QEvent.Type.TouchUpdate and pos is not None:self.move_pointer(pos,len(points))
            elif kind in (QEvent.Type.TouchEnd,QEvent.Type.TouchCancel):self.end_pointer(kind==QEvent.Type.TouchCancel)
            event.accept(); return True
        if kind==QEvent.Type.MouseButtonPress:
            self.begin_pointer(event.position()); event.accept(); return True
        if kind==QEvent.Type.MouseMove and self.last is not None:
            self.move_pointer(event.position()); event.accept(); return True
        if kind==QEvent.Type.MouseButtonRelease:
            self.end_pointer(); event.accept(); return True
        return super().eventFilter(obj,event)


class RemoteControlWidget(QWidget):
    def __init__(self,manager,media=None):
        super().__init__(); self.manager=manager
        root=QVBoxLayout(self); root.setContentsMargins(4,4,4,4); root.setSpacing(2); self.title=QLabel('Dálkový ovladač'); root.addWidget(self.title)
        self.status=QLabel(manager.error or 'Virtuální vstup připraven'); self.status.setWordWrap(True); root.addWidget(self.status)
        self.tabs=QTabWidget(); root.addWidget(self.tabs,1)
        self.keyboard=VirtualKeyboardWidget(manager)
        self.touchpad=TouchpadWidget(manager)
        for widget,title in [(MultimediaKeysWidget(manager,media),'Multimédia'),(self.keyboard,'Klávesnice'),(self.touchpad,'Touchpad')]:self.tabs.addTab(widget,title)
        self.tabs.currentChanged.connect(self.reset)
        self.tabs.setEnabled(manager.device is not None)
    def set_touchpad_enabled(self,enabled):
        index=self.tabs.indexOf(self.touchpad)
        if not enabled:
            self.reset()
            self.touchpad.end_pointer(cancel=True)
            if self.tabs.currentIndex()==index:self.tabs.setCurrentIndex(0)
        self.tabs.setTabEnabled(index,enabled)
        self.tabs.setTabToolTip(index,'' if enabled else 'Touchpad není pro externí aplikace dostupný.')
    def reset(self,*args):
        self.keyboard.reset()
        for b in self.findChildren(QPushButton):
            if b.isCheckable():b.setChecked(False)
        self.manager.release_all()
    def hideEvent(self,event):self.reset(); super().hideEvent(event)
