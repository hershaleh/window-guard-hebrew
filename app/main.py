"""Modern Qt interface for חוסם התוכנות."""
from __future__ import annotations
import os, sys, uuid, subprocess, shutil, time, ctypes, ctypes.wintypes
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QRegularExpression, QLockFile
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton, QListWidget, QListWidgetItem, QStackedWidget, QLineEdit, QDialog, QDialogButtonBox, QFileDialog, QMessageBox, QFrame, QInputDialog, QCheckBox)
from .store import load_config, save_config, load_runtime, save_runtime, APP_DIR
from .security import hash_pin, verify_pin
from .windows import running_processes

MANAGER_LOCK = None

STYLE = """
QWidget { background:#f4f6fa; color:#182230; font-family:'Segoe UI'; font-size:10pt; }
QFrame#Sidebar { background:#111c2d; border-radius:16px; }
QLabel#Brand { color:white; font-size:19pt; font-weight:700; padding:8px; }
QPushButton { background:#ffffff; border:1px solid #dce2eb; border-radius:9px; padding:10px 15px; font-weight:600; }
QPushButton:hover { background:#edf3ff; border-color:#8aaef5; }
QPushButton#Primary { background:#2864dc; color:white; border:0; }
QPushButton#Primary:hover { background:#1d50b5; }
QPushButton#Nav { background:transparent; color:#c8d3e3; border:0; text-align:left; padding:12px; }
QPushButton#Nav:checked { background:#243753; color:white; }
QFrame#Panel { background:white; border:1px solid #e4e9f0; border-radius:14px; }
QListWidget { background:white; border:1px solid #e4e9f0; border-radius:12px; padding:8px; }
QListWidget::item { padding:12px; border-radius:8px; }
QListWidget::item:selected { background:#eaf1ff; color:#174db6; }
QLineEdit { background:white; border:1px solid #d5dce7; border-radius:8px; padding:10px; }
QLabel#Heading { font-size:23pt; font-weight:700; }
QLabel#Muted { color:#718096; }
"""

def running_protected_app_ids(config: dict, processes: list[tuple[int, str]]) -> set[str]:
    running_paths = {path for _, path in processes}
    return {
        item["id"] for item in config.get("apps", [])
        if item.get("id") and item.get("path")
        and os.path.normcase(os.path.abspath(item["path"])) in running_paths
    }


class PinDialog(QDialog):
    def __init__(self, title: str, parent=None):
        super().__init__(parent); self.setWindowTitle(title); self.setMinimumWidth(340)
        layout=QVBoxLayout(self); label=QLabel("הזן קוד PIN בן 4 עד 12 ספרות"); layout.addWidget(label)
        self.edit=QLineEdit(); self.edit.setEchoMode(QLineEdit.Password); self.edit.setMaxLength(12); self.edit.setPlaceholderText("קוד PIN"); self.edit.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9]{0,12}"), self.edit)); layout.addWidget(self.edit)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel); buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); layout.addWidget(buttons)
    def value(self): return self.edit.text()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.config=load_config(); self.setWindowTitle("חוסם התוכנות"); self.resize(1040,690); self.setMinimumSize(850,560)
        root=QWidget(); outer=QHBoxLayout(root); outer.setContentsMargins(14,14,14,14); outer.setSpacing(14)
        side=QFrame(); side.setObjectName("Sidebar"); side.setFixedWidth(215); nav=QVBoxLayout(side)
        brand=QLabel("◈  חוסם התוכנות"); brand.setObjectName("Brand"); nav.addWidget(brand)
        self.pages=QStackedWidget(); self.nav=[]
        for title,index in [("לוח בקרה",0),("תוכנות מוגנות",1),("הגדרות",2)]:
            b=QPushButton(title); b.setObjectName("Nav"); b.setCheckable(True); b.clicked.connect(lambda checked=False,i=index:self.go(i)); nav.addWidget(b); self.nav.append(b)
        nav.addStretch(); version=QLabel("מהדורה חדשה · Windows"); version.setStyleSheet("color:#8292a9;padding:8px"); nav.addWidget(version)
        outer.addWidget(side); outer.addWidget(self.pages,1); self.setCentralWidget(root)
        self.build_dashboard(); self.build_apps(); self.build_settings(); self.go(0)
        self.refresh=QTimer(self); self.refresh.timeout.connect(self.refresh_apps); self.refresh.start(2500)
        self.start_guardian()
    def panel(self):
        f=QFrame(); f.setObjectName("Panel"); l=QVBoxLayout(f); l.setContentsMargins(18,18,18,18); l.setSpacing(12); return f,l
    def heading(self,title,subtitle):
        w=QWidget(); l=QVBoxLayout(w); l.setContentsMargins(0,0,0,8); h=QLabel(title); h.setObjectName("Heading"); s=QLabel(subtitle); s.setObjectName("Muted"); l.addWidget(h); l.addWidget(s); return w
    def build_dashboard(self):
        page=QWidget(); l=QVBoxLayout(page); l.setContentsMargins(24,22,24,22); l.addWidget(self.heading("לוח בקרה","ניהול ההגנה על התוכנות במחשב"))
        card,cl=self.panel(); row=QHBoxLayout(); self.count=QLabel("0"); self.count.setStyleSheet("font-size:32pt;font-weight:700;color:#2864dc"); row.addWidget(self.count); row.addWidget(QLabel("תוכנות מוגנות")); row.addStretch(); cl.addLayout(row); cl.addWidget(QLabel("מנגנון ההגנה פועל ברקע גם כאשר חלון הניהול סגור.")); l.addWidget(card)
        l.addWidget(QLabel("גישה מהירה")); buttons=QHBoxLayout(); add=QPushButton("＋  הוסף תוכנה"); add.setObjectName("Primary"); add.clicked.connect(self.add_app); buttons.addWidget(add); settings=QPushButton("הגדרות"); settings.clicked.connect(lambda:self.go(2)); buttons.addWidget(settings); buttons.addStretch(); l.addLayout(buttons); l.addStretch(); self.pages.addWidget(page)
    def build_apps(self):
        page=QWidget(); l=QVBoxLayout(page); l.setContentsMargins(24,22,24,22); l.addWidget(self.heading("תוכנות מוגנות","כל תוכנה נפתחת בנפרד באמצעות קוד PIN"))
        card,cl=self.panel(); self.list=QListWidget(); cl.addWidget(self.list); row=QHBoxLayout(); add=QPushButton("הוסף תוכנה"); add.setObjectName("Primary"); add.clicked.connect(self.add_app); remove=QPushButton("הסר מהרשימה"); remove.clicked.connect(self.remove_app); row.addWidget(add); row.addWidget(remove); row.addStretch(); cl.addLayout(row); l.addWidget(card); self.pages.addWidget(page); self.refresh_apps()
    def build_settings(self):
        page=QWidget(); l=QVBoxLayout(page); l.setContentsMargins(24,22,24,22); l.addWidget(self.heading("הגדרות","אבטחה וניהול התוכנה"))
        card,cl=self.panel(); pin=QPushButton("הגדרת קוד מנהל / שינוי קוד"); pin.clicked.connect(self.change_pin); cl.addWidget(pin)
        self.startup=QCheckBox("הפעל את מנגנון ההגנה בעת הכניסה ל-Windows")
        self.startup.setChecked(bool(self.config.get("start_with_windows",False)))
        self.startup.setEnabled(os.name=="nt" and getattr(sys,"frozen",False))
        self.startup.toggled.connect(self.toggle_startup); cl.addWidget(self.startup)
        if not self.startup.isEnabled():
            note=QLabel("הפעלת Windows אוטומטית זמינה במהדורת EXE בלבד."); note.setObjectName("Muted"); cl.addWidget(note)
        uninstall=QPushButton("הסרה מלאה של חוסם התוכנות"); uninstall.clicked.connect(self.uninstall); cl.addWidget(uninstall); l.addWidget(card); l.addStretch(); self.pages.addWidget(page)
    def go(self,index):
        self.pages.setCurrentIndex(index)
        for i,b in enumerate(self.nav): b.setChecked(i==index)
    def refresh_apps(self):
        if hasattr(self,"list"):
            self.list.clear()
            for app in self.config.get("apps",[]): self.list.addItem(QListWidgetItem(f"  {app['name']}\n  {app['path']}"))
        if hasattr(self,"count"): self.count.setText(str(len(self.config.get("apps",[]))))
    def add_app(self):
        path,_=QFileDialog.getOpenFileName(self,"בחירת תוכנה","","תוכנות Windows (*.exe)")
        if not path:return
        path=os.path.normcase(os.path.abspath(path))
        if any(os.path.normcase(a["path"])==path for a in self.config["apps"]): return
        self.config["apps"].append({"id":uuid.uuid4().hex,"name":Path(path).stem,"path":path}); save_config(self.config); self.refresh_apps()
    def remove_app(self):
        i=self.list.currentRow()
        if i<0:return
        self.config["apps"].pop(i); save_config(self.config); self.refresh_apps()
    def change_pin(self):
        if self.config.get("pin"):
            old=PinDialog("אימות קוד מנהל",self)
            if old.exec()!=QDialog.Accepted or not verify_pin(old.value(),self.config["pin"]): QMessageBox.warning(self,"קוד שגוי","קוד המנהל אינו נכון."); return
        dlg=PinDialog("הגדרת קוד מנהל",self)
        if dlg.exec()!=QDialog.Accepted:return
        try:self.config["pin"]=hash_pin(dlg.value())
        except ValueError: QMessageBox.warning(self,"קוד לא תקין","יש לבחור 4 עד 12 ספרות."); return
        save_config(self.config); QMessageBox.information(self,"נשמר","קוד המנהל עודכן.")
    def start_guardian(self):
        if os.name!="nt":return
        if getattr(sys,"frozen",False): cmd=[sys.executable,"--guardian"]
        else: cmd=[sys.executable,"-m","app.guardian"]
        try: subprocess.Popen(cmd,close_fds=True,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except OSError: pass
    def toggle_startup(self, enabled):
        try:
            from .startup import set_startup_enabled
            set_startup_enabled(enabled, sys.executable)
            self.config["start_with_windows"] = bool(enabled); save_config(self.config)
        except (OSError, ImportError) as e:
            self.startup.blockSignals(True); self.startup.setChecked(not enabled); self.startup.blockSignals(False)
            QMessageBox.warning(self,"לא ניתן לשנות את ההגדרה",str(e))
    def uninstall(self):
        answer=QMessageBox.question(self,"הסרה מלאה","פעולה זו תסיר את רשימת התוכנות ואת נתוני קוד ה־PIN. להמשיך?")
        if answer!=QMessageBox.Yes:return
        try:
            global MANAGER_LOCK
            if MANAGER_LOCK is not None:
                MANAGER_LOCK.unlock(); MANAGER_LOCK = None
            if os.name == "nt":
                try:
                    from .startup import set_startup_enabled
                    set_startup_enabled(False, sys.executable)
                except FileNotFoundError:
                    pass
                kernel = ctypes.windll.kernel32
                handle = ctypes.wintypes.HANDLE
                kernel.OpenEventW.restype = handle
                kernel.OpenEventW.argtypes = [ctypes.wintypes.DWORD, ctypes.wintypes.BOOL, ctypes.wintypes.LPCWSTR]
                kernel.SetEvent.argtypes = [handle]
                kernel.CloseHandle.argtypes = [handle]
                event = None
                for _ in range(10):
                    event = kernel.OpenEventW(0x0002, False, "Local\\ChosemHaTochnayotGuardianStopV2")
                    if event: break
                    time.sleep(0.1)
                if event:
                    kernel.SetEvent(event); kernel.CloseHandle(event); time.sleep(0.4)
            if APP_DIR.exists(): shutil.rmtree(APP_DIR)
            QMessageBox.information(self,"הנתונים הוסרו","מנגנון הרקע קיבל הוראת עצירה ונתוני התוכנה הוסרו. אפשר לסגור ולמחוק את קובץ ה־EXE.")
            self.close()
        except OSError as e: QMessageBox.critical(self,"שגיאה",str(e))

def prompt(app_id: str) -> int:
    config=load_config(); app=next((a for a in config.get("apps",[]) if a["id"]==app_id),None)
    if not app:return 1
    if not config.get("pin"):
        QMessageBox=None
        return 1
    dialog=PinDialog(f"פתיחת {app['name']}")
    dialog.setWindowFlags(Qt.Dialog | Qt.Tool | Qt.WindowStaysOnTopHint)
    timer=QTimer(dialog)
    timer.timeout.connect(lambda: dialog.done(2) if app_id in load_runtime().get("unlocked",[]) else None)
    timer.start(250)
    for attempt in range(3):
        result=dialog.exec()
        if result==2: timer.stop(); return 0
        if result!=QDialog.Accepted: timer.stop(); return 1
        if verify_pin(dialog.value(),config["pin"]):
            state=load_runtime(); state.setdefault("unlocked",[])
            if app_id not in state["unlocked"]:state["unlocked"].append(app_id)
            save_runtime(state); return 0
        QMessageBox.warning(dialog,"קוד שגוי",f"הקוד אינו נכון. נותרו {2-attempt} ניסיונות.")
        dialog.edit.clear()
    return 1

def main():
    if "--guardian" in sys.argv:
        from .guardian import run; return run()
    app=QApplication(sys.argv); app.setLayoutDirection(Qt.RightToLeft); app.setStyle("Fusion"); app.setStyleSheet(STYLE)
    if "--prompt" in sys.argv:
        try:return prompt(sys.argv[sys.argv.index("--prompt")+1])
        except (IndexError,RuntimeError):return 1
    global MANAGER_LOCK
    APP_DIR.mkdir(parents=True, exist_ok=True)
    MANAGER_LOCK = QLockFile(str(APP_DIR / "manager.lock"))
    if not MANAGER_LOCK.tryLock(0):
        QMessageBox.information(None,"חוסם התוכנות","חלון הניהול כבר פתוח.")
        return 0
    config=load_config()
    if not config.get("pin"):
        first=PinDialog("יצירת קוד מנהל")
        first.setWindowFlags(Qt.Dialog | Qt.Tool | Qt.WindowStaysOnTopHint)
        if first.exec()!=QDialog.Accepted:return 1
        try: config["pin"]=hash_pin(first.value())
        except ValueError:
            QMessageBox.warning(first,"קוד לא תקין","יש לבחור 4 עד 12 ספרות."); return 1
        save_config(config)
    else:
        authenticated=False
        for attempt in range(3):
            login=PinDialog("אימות מנהל")
            login.setWindowFlags(Qt.Dialog | Qt.Tool | Qt.WindowStaysOnTopHint)
            if login.exec()!=QDialog.Accepted:return 1
            if verify_pin(login.value(),config["pin"]): authenticated=True; break
            QMessageBox.warning(login,"קוד שגוי",f"קוד שגוי. נותרו {2-attempt} ניסיונות.")
        if not authenticated:return 1
    # A successful manager login trusts protected apps that were already
    # running; only fresh app sessions require their own PIN prompt.
    running_ids=running_protected_app_ids(config, running_processes())
    if running_ids:
        state=load_runtime(); state["unlocked"]=sorted(set(state.get("unlocked",[])) | running_ids); save_runtime(state)
    window=MainWindow(); window.show()
    return app.exec()

if __name__=="__main__":raise SystemExit(main())
