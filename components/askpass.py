import sys
from getpass import getuser
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit

def run_askpass(prompt):
    """Display a graphical password prompt and return its result."""

    app = QApplication.instance()

    if app is None:
        app = QApplication(sys.argv[:1])

    password, accepted = QInputDialog.getText(
        None,
        "authentication",
        f"password for {getuser()} (needed to perform the search):",
        QLineEdit.EchoMode.Password
    )

    if not accepted:
        return 1

    sys.stdout.write(password + "\n")
    sys.stdout.flush()

    return 0