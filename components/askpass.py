#!/usr/bin/env python3
import sys
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit

app = QApplication(sys.argv)
password, ok = QInputDialog.getText(
    None, 
    "admin privilege Rrequired", 
    "enter your password to search:", 
    QLineEdit.Password
)

if ok and password:
    print(password)