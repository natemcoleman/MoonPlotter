"""Tools > Email color references: the account that emails each watercolor color reference to its owner."""
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                             QVBoxLayout)

import mailer


class MailJob(QThread):
    """Sends one email in the background. done carries '' or what went wrong."""
    done = pyqtSignal(str)

    def __init__(self, settings, subject, text, path=None):
        super().__init__()
        self.mail = (dict(settings), subject, text, path)

    def run(self):
        try:
            mailer.send(*self.mail)
            self.done.emit("")
        except Exception as e:                            # shown to the user; a failed email never stops an export
            self.done.emit(str(e) or e.__class__.__name__)


class EmailDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Email color references")
        self.setMinimumWidth(460)
        self.job = None
        st = mailer.load_settings()
        self.chk_on = QCheckBox("Email me the color reference with every watercolor export")
        self.chk_on.setChecked(st['on'] or not st['address'])
        self.address, self.password, self.server = (QLineEdit(st[k]) for k in ('address', 'password', 'server'))
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.server.setToolTip("For an account that isn't Gmail, use the outgoing (SMTP) server its help pages give")
        about = QLabel(
            "The email goes from your own account to yourself. Gmail needs an <b>app password</b> instead of your "
            "normal one: turn on 2-Step Verification for your Google account, then create one at "
            "<a href='https://myaccount.google.com/apppasswords'>myaccount.google.com/apppasswords</a>.")
        kept = QLabel(f"Saved as plain text on this computer only, in {mailer.SETTINGS_FILE}")
        for lab in (about, kept):
            lab.setWordWrap(True)
        about.setOpenExternalLinks(True)
        kept.setObjectName("hint")
        self.result = QLabel("")
        self.result.setWordWrap(True)

        outer = QVBoxLayout(self)                         # wrapped text gets its full height here, not in a grid
        outer.addWidget(about)
        grid = QGridLayout()
        for r, (text, w) in enumerate((("Your email address", self.address), ("App password", self.password),
                                       ("Mail server", self.server))):
            grid.addWidget(QLabel(text), r, 0)
            grid.addWidget(w, r, 1)
        outer.addLayout(grid)
        for w in (kept, self.chk_on, self.result):
            outer.addWidget(w)
        row = QHBoxLayout()
        self.btn_test = QPushButton("Send a test email")
        self.btn_test.clicked.connect(self._test)
        cancel, save = QPushButton("Cancel"), QPushButton("Save")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self._save)
        save.setDefault(True)
        row.addWidget(self.btn_test)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(save)
        outer.addLayout(row)
        self.resize(500, outer.heightForWidth(500) + 24)

    def settings(self):
        return {'address': self.address.text().strip(), 'password': self.password.text().strip(),
                'server': self.server.text().strip() or mailer.DEFAULT_SERVER, 'on': self.chk_on.isChecked()}

    def _complete(self):
        st = self.settings()
        if '@' in st['address'] and st['password']:
            return True
        self.result.setText("Fill in your email address and app password first.")
        return False

    def _test(self):
        if not self._complete():
            return
        self.btn_test.setEnabled(False)
        self.result.setText("Sending...")
        self.job = MailJob(self.settings(), "MoonPlotter test", "Color references will arrive like this one.")
        self.job.done.connect(self._tested)
        self.job.start()

    def _tested(self, problem):
        self.btn_test.setEnabled(True)
        self.result.setText(problem or "Sent. Check your inbox.")

    def _save(self):
        if self.chk_on.isChecked() and not self._complete():
            return
        try:
            mailer.save_settings(self.settings())
        except OSError as e:
            QMessageBox.warning(self, "Email color references", f"Couldn't save the settings:\n{e}")
            return
        self.accept()

    def done(self, code):
        if self.job is not None:
            self.job.wait()                               # a thread must not outlive its dialog
        super().done(code)
