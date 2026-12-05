import sys
import os
import shutil
import subprocess
import re  # Added for whole-word and case-insensitive matching
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QHeaderView, 
    QMenu, QMessageBox, QInputDialog, QLabel, QDialog, QCheckBox # Added QDialog, QCheckBox
)
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QCursor, QColor, QFont, QAction, QKeySequence
import shlex
import tempfile
import askpass

def create_askpass_launcher():
    """Create a temporary executable that launches the askpass handler."""

    launcher_dir = tempfile.mkdtemp(prefix="linsearch-askpass-")
    launcher_path = os.path.join(launcher_dir, "askpass")

    # Detect whether this application was compiled with Nuitka.
    if "__compiled__" in globals():
        # Compiled application: relaunch the executable.
        command = [
            os.path.abspath(sys.argv[0]),
            "--askpass"
        ]
    else:
        # Normal Python execution: relaunch the Python script.
        command = [
            sys.executable,
            os.path.abspath(__file__),
            "--askpass"
        ]

    try:
        with open(launcher_path, "w", encoding="utf-8") as launcher:
            launcher.write("#!/bin/sh\n")
            launcher.write("exec " + shlex.join(command) + ' "$@"\n')

        os.chmod(launcher_path, 0o700)

        return launcher_path, launcher_dir

    except Exception:
        shutil.rmtree(launcher_dir, ignore_errors=True)
        raise

class SearchWorker(QThread):
    """Background thread to run the search process without freezing the GUI."""
    item_found = Signal(str)  # Emits each path as soon as it's found
    error_occurred = Signal(str)
    search_finished = Signal()

    def __init__(self, location, search_term):
        super().__init__()
        self.location = location
        self.search_term = search_term

    def run(self):
        launcher_dir = None
    
        try:
            env = os.environ.copy()
    
            # Create the askpass launcher.
            askpass_path, launcher_dir = create_askpass_launcher()
            env["SUDO_ASKPASS"] = askpass_path
    
            # Run sudo with the graphical password helper.
            process = subprocess.Popen(
                [
                    "sudo", "-A", "find", self.location,
                    "-xdev",
                    "-iname", f"*{self.search_term}*",
                    "-print"
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                env=env
            )
    
            # Read the output line-by-line in real time.
            for line in process.stdout:
                path = line.strip()
    
                if path:
                    self.item_found.emit(path)
    
            process.wait()
    
        except Exception as e:
            self.error_occurred.emit(str(e))
            self.search_finished.emit()
    
        else:
            self.search_finished.emit()
    
        finally:
            # Remove the temporary launcher after sudo has finished.
            if launcher_dir:
                shutil.rmtree(launcher_dir, ignore_errors=True)


class FindDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Find")
        
        # Checkboxes
        self.whole_word_cb = QCheckBox("match whole word")
        self.match_case_cb = QCheckBox("match case")
        
        # Text input
        self.search_input = QLineEdit()
        
        # Match counter label
        self.match_count_label = QLabel("")
        
        # Buttons (disable autoDefault so Enter doesn't trigger 'previous')
        self.prev_btn = QPushButton("previous")
        self.next_btn = QPushButton("next")
        self.prev_btn.setAutoDefault(False)
        self.prev_btn.setDefault(False)
        self.next_btn.setAutoDefault(False)
        self.next_btn.setDefault(False)
        
        # Layout arrangement
        layout = QVBoxLayout(self)
        layout.addWidget(self.whole_word_cb)
        layout.addWidget(self.match_case_cb)
        
        search_layout = QHBoxLayout()
        search_layout.addWidget(QLabel("search for: "))
        search_layout.addWidget(self.search_input)
        layout.addLayout(search_layout)
        
        layout.addWidget(self.match_count_label)
        
        btn_layout = QHBoxLayout()
        btn_layout.addWidget(self.prev_btn)
        btn_layout.addWidget(self.next_btn)
        layout.addLayout(btn_layout)
        
        # Button connections
        self.next_btn.clicked.connect(self.find_next)
        self.prev_btn.clicked.connect(self.find_prev)
        
        # Enter / Shift+Enter handling
        self.search_input.returnPressed.connect(self.handle_enter)

    def update_match_count(self, current, total):
        self.match_count_label.setText(f"{current} of {total}")

    def handle_enter(self):
        modifiers = QApplication.keyboardModifiers()
        if modifiers & Qt.ShiftModifier:
            self.find_prev()
        else:
            self.find_next()

    def find_next(self):
        self.parent().perform_find(
            self.search_input.text(), 
            self.match_case_cb.isChecked(), 
            self.whole_word_cb.isChecked(), 
            forward=True
        )

    def find_prev(self):
        self.parent().perform_find(
            self.search_input.text(), 
            self.match_case_cb.isChecked(), 
            self.whole_word_cb.isChecked(), 
            forward=False
        )

class SearchApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("linSearch - file and folder search")
        self.resize(800, 600)

        # Central Widget & Layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # Top Bar Layout (Location, Search Bar, Search Button)
        top_layout = QHBoxLayout()
        
        self.location_input = QLineEdit()
        self.location_input.setPlaceholderText("Search Location (e.g., /home or /)")
        self.location_input.setText("/")
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Enter search term...")
        
        self.search_btn = QPushButton("Search")
        self.search_btn.clicked.connect(self.perform_search)
        self.search_input.returnPressed.connect(self.perform_search)

        top_layout.addWidget(QLabel("location:"))
        top_layout.addWidget(self.location_input, 1)
        top_layout.addWidget(self.search_input, 3)
        top_layout.addWidget(self.search_btn)

        # loading status label
        self.status_label = QLabel("")

        # Search Results List (Now a TreeWidget for columns)
        self.results_list = QTreeWidget()
        self.results_list.setHeaderLabels(["name", "path"])

        # Enable bulk selection via Shift/Ctrl
        self.results_list.setSelectionMode(QTreeWidget.SelectionMode.ExtendedSelection)
        
        # Make the name column fit the content, and the path stretch to the end
        self.results_list.header().setSectionResizeMode(0, QHeaderView.Interactive)
        self.results_list.header().setSectionResizeMode(1, QHeaderView.Interactive)

        # scrollbars
        self.results_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.results_list.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        # context menu
        self.results_list.itemDoubleClicked.connect(self.on_double_click)
        self.results_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.results_list.customContextMenuRequested.connect(self.show_context_menu)

        # Keyboard Shortcut [Del] for deleting items
        delete_shortcut = QAction(self)
        delete_shortcut.setShortcut(QKeySequence.Delete)
        delete_shortcut.triggered.connect(self.bulk_delete_items)
        self.results_list.addAction(delete_shortcut)

        main_layout.addLayout(top_layout)
        main_layout.addWidget(self.status_label) 
        main_layout.addWidget(self.results_list)
        self.find_dialog = None
        self.last_found_item = None
        self.last_found_col = -1
        self.all_found_items = []
        
        menubar = self.menuBar()
        find_action = menubar.addAction("Find (ctrl+F)")
        find_action.setShortcut("Ctrl+F")
        find_action.triggered.connect(self.open_find_dialog)
        self.worker = None
    
    def clear_find_highlights(self):
        for item, col in self.all_found_items:
            try:
                # Revert to default theme colors
                item.setData(col, Qt.BackgroundRole, None)
                item.setData(col, Qt.ForegroundRole, None)
            except RuntimeError:
                pass # Safe catch in case items were deleted during a new file search
                
        self.all_found_items = []
        self.last_found_item = None
        self.last_found_col = -1
        if self.find_dialog:
            self.find_dialog.match_count_label.setText("")

    def open_find_dialog(self):
        if not self.find_dialog:
            self.find_dialog = FindDialog(self)
            # clear highlight when the dialog is
            self.find_dialog.finished.connect(self.clear_find_highlights)
        self.find_dialog.show()
        self.find_dialog.raise_()
        self.find_dialog.activateWindow()

    def perform_find(self, text, match_case, whole_word, forward=True):
        # Clear ALL previous highlights to default theme colors
        for item, col in self.all_found_items:
            try:
                item.setData(col, Qt.BackgroundRole, None)
                item.setData(col, Qt.ForegroundRole, None)
            except RuntimeError:
                pass
        self.all_found_items = []

        if not text:
            self.last_found_item = None
            self.last_found_col = -1
            if self.find_dialog:
                self.find_dialog.match_count_label.setText("")
            return

        # Set up Regular Expression rules
        flags = 0 if match_case else re.IGNORECASE
        pattern_str = rf"\b{re.escape(text)}\b" if whole_word else re.escape(text)
        
        try:
            pattern = re.compile(pattern_str, flags)
        except re.error:
            return

        # Collect all matching (item, column) pairs (path column only)
        matches = []
        root = self.results_list.invisibleRootItem()
        for i in range(root.childCount()):
            item = root.child(i)
            if pattern.search(item.text(1)):  
                matches.append((item, 1))

        if not matches:
            self.last_found_item = None
            self.last_found_col = -1
            if self.find_dialog:
                self.find_dialog.update_match_count(0, 0)
            return

        # NEW: Highlight ALL matches instantly
        self.all_found_items = matches
        for item, col in matches:
            item.setBackground(col, QColor("yellow"))
            item.setForeground(col, QColor("black"))

        # Determine next match index and cycle
        current_pair = (self.last_found_item, self.last_found_col)
        if current_pair in matches:
            current_idx = matches.index(current_pair)
            step = 1 if forward else -1
            next_idx = (current_idx + step) % len(matches)
        else:
            next_idx = 0 if forward else len(matches) - 1

        found_item, found_col = matches[next_idx]

        # Apply selection focus and update counter
        self.last_found_item = found_item
        self.last_found_col = found_col
        self.results_list.setCurrentItem(found_item)
        self.results_list.scrollToItem(found_item)

        if self.find_dialog:
            self.find_dialog.update_match_count(next_idx + 1, len(matches))


    def perform_search(self):
        location = self.location_input.text().strip() or "/"
        search_term = self.search_input.text().strip()

        if not search_term:
            return

        # Clear previous results and disable inputs while searching
        self.results_list.clear()
        self.last_found_item = None
        self.last_found_col = -1
        if self.find_dialog:
            self.find_dialog.match_count_label.setText("")
        self.search_btn.setEnabled(False)
        self.search_input.setEnabled(False)
        self.location_input.setEnabled(False)

        # loading status
        self.status_label.setText("searching... please wait.")
        self.status_label.setStyleSheet("color: black;")

        # start background thread
        self.worker = SearchWorker(location, search_term)
        self.worker.item_found.connect(self.add_single_result)
        self.worker.error_occurred.connect(self.handle_search_error)
        self.worker.search_finished.connect(self.restore_ui)
        self.worker.start()

    def add_single_result(self, path):
        # remove loading item on first result ---
        if self.status_label.text() == "searching... please wait.":
            self.status_label.setText("finding results...")

        name = os.path.basename(path)
        if not name:  # Edge case for root dir
            name = path
        
        # Pass a list of strings for the columns: [name, path]
        item = QTreeWidgetItem([name, path])
        item.setData(0, Qt.UserRole, path)
        self.results_list.addTopLevelItem(item)

    def handle_search_error(self, error_msg):
        self.results_list.clear()
        QMessageBox.critical(self, "Error", f"Failed to execute search: {error_msg}")

    def restore_ui(self):
        # handle zero results 
        if self.results_list.topLevelItemCount() == 0:
            self.status_label.setText("search finished. no results found.")
        else:
            self.status_label.setText("Search finished.")

        # Re-enable inputs once the background thread finishes
        self.search_btn.setEnabled(True)
        self.search_input.setEnabled(True)
        self.location_input.setEnabled(True)

    def on_double_click(self, item, column):
        path = item.data(0, Qt.UserRole)
        if path:
            self.open_with_fallback(path)

    def show_context_menu(self, position):
        selected_items = self.results_list.selectedItems()
        if not selected_items:
            return

        menu = QMenu()

        # BULK SELECTION
        if len(selected_items) > 1:
            has_files = False
            has_folders = False
            
            for item in selected_items:
                path = item.data(0, Qt.UserRole)
                if os.path.isdir(path):
                    has_folders = True
                else:
                    has_files = True

            if has_files and has_folders:
                del_text = "Delete files and folders (del)"
            elif has_folders:
                del_text = "Delete folders (del)"
            else:
                del_text = "Delete files (del)"

            # Only show delete option for bulk selections
            delete_action = menu.addAction(del_text)
            action = menu.exec(self.results_list.viewport().mapToGlobal(position))

            if action == delete_action:
                self.bulk_delete_items()

        # SINGLE SELECTION
        else:
            item = selected_items[0]
            path = item.data(0, Qt.UserRole)
            is_dir = os.path.isdir(path)
            type_str = "folder" if is_dir else "file"

            rename_action = menu.addAction(f"Rename {type_str}")
            delete_action = menu.addAction(f"Delete {type_str} (del)")
            copy_action = menu.addAction("Copy full path")
            open_loc_action = menu.addAction(f"Open {type_str} location")
            open_action = menu.addAction(f"Open {type_str}")

            action = menu.exec(self.results_list.viewport().mapToGlobal(position))

            if action == rename_action:
                self.rename_item(item, path)
            elif action == delete_action:
                self.bulk_delete_items()  # Routes to new bulk delete handler
            elif action == copy_action:
                QApplication.clipboard().setText(path)
            elif action == open_loc_action:
                parent_dir = os.path.dirname(path)
                self.open_with_fallback(parent_dir)
            elif action == open_action:
                self.open_with_fallback(path)

    def rename_item(self, item, current_path):
        current_name = os.path.basename(current_path)
        new_name, ok = QInputDialog.getText(self, "rename", "enter new name:", text=current_name)
        
        if ok and new_name and new_name != current_name:
            parent_dir = os.path.dirname(current_path)
            new_path = os.path.join(parent_dir, new_name)
            try:
                os.rename(current_path, new_path)
                item.setText(0, new_name)   # Update Name column
                item.setText(1, new_path)   # Update Path column
                item.setData(0, Qt.UserRole, new_path)
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Could not rename:\n{e}")

    def bulk_delete_items(self):
        selected_items = self.results_list.selectedItems()
        if not selected_items:
            return

        has_files = False
        has_folders = False
        
        for item in selected_items:
            path = item.data(0, Qt.UserRole)
            if os.path.isdir(path):
                has_folders = True
            else:
                has_files = True

        if has_files and has_folders:
            type_str = "files and folders"
        elif has_folders:
            type_str = "folder(s)"
        else:
            type_str = "file(s)"

        count = len(selected_items)
        if count == 1:
            msg = f"Are you sure you want to delete this {type_str}?\n\n{selected_items[0].data(0, Qt.UserRole)}"
        else:
            msg = f"Are you sure you want to delete these {count} {type_str}?"

        confirm = QMessageBox.question(
            self, "Confirm Delete", 
            msg,
            QMessageBox.Yes | QMessageBox.No
        )
        
        if confirm == QMessageBox.Yes:
            for item in selected_items:
                path = item.data(0, Qt.UserRole)
                try:
                    if os.path.isdir(path):
                        shutil.rmtree(path)
                    else:
                        os.remove(path)
                    
                    # Safely remove item from the UI list
                    index = self.results_list.indexOfTopLevelItem(item)
                    self.results_list.takeTopLevelItem(index)
                except Exception as e:
                    QMessageBox.critical(self, "Error", f"Could not delete {path}:\n{e}")

    def open_with_fallback(self, target_path):
        commands = [
            ["xdg-open", target_path],
            ["gio", "open", target_path],
            ["kde-open", target_path],
            ["exo-open", target_path],
            ["pcmanfm", target_path],
            ["dde-open", target_path]
        ]

        for cmd in commands:
            try:
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return 
            except (FileNotFoundError, subprocess.CalledProcessError):
                pass
                
        QMessageBox.warning(self, "Warning", "Could not find a suitable application to open this path.")

if __name__ == "__main__":
    # Handle password requests before starting the main application.
    if len(sys.argv) > 1 and sys.argv[1] == "--askpass":
        prompt = sys.argv[2] if len(sys.argv) > 2 else "Enter your password:"
        sys.exit(askpass.run_askpass(prompt))

    app = QApplication(sys.argv)
    window = SearchApp()
    window.show()
    sys.exit(app.exec())