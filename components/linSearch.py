import indexer_service
import sqlite3
import json
import sys
import os
import shutil
import subprocess
import re 
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QHeaderView, 
    QMenu, QMessageBox, QInputDialog, QLabel, QDialog, QCheckBox, QFileDialog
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

    def __init__(self, location, search_term, parent=None):
        super().__init__(parent)
        self.location = location
        self.search_term = search_term

    def run(self):
        launcher_dir = None
        # Check if indexing is enabled and the DB exists
        if getattr(self.parent(), 'use_index', False) and os.path.exists("/var/lib/linsearch/index.db"):
            try:
                conn = sqlite3.connect("file:/var/lib/linsearch/index.db?mode=ro", uri=True)
                cursor = conn.cursor()
                
                # Setup the base query to search for the term
                query = "SELECT path FROM files WHERE path LIKE ?"
                args = [f"%{self.search_term}%"]
                
                # Append the location constraint if searching outside the root directory
                if self.location != "/":
                    query += " AND path LIKE ?"
                    loc_pattern = self.location if self.location.endswith('/') else self.location + '/'
                    args.append(f"{loc_pattern}%")
                    
                cursor.execute(query, tuple(args))

                # Filter results to match only the basename (the actual file/folder name)
                search_lower = self.search_term.lower()
                for row in cursor:
                    path = row[0]
                    if search_lower in os.path.basename(path).lower():
                        self.item_found.emit(path)

                conn.close()
                self.search_finished.emit()
                return
            except Exception as e:
                # If DB query fails, fall through to the sudo find method
                self.error_occurred.emit(f"DB search failed: {e}")
                QMessageBox.critical(self, "Error", f"DB search failed:\n{error_msg}")
                

    # FALLBACK: Elevated os.walk method via subprocess
        try:
            env = os.environ.copy()
            askpass_path, launcher_dir = create_askpass_launcher()
            env["SUDO_ASKPASS"] = askpass_path

            # Inline script to perform the exact same os.walk logic, 
            # executed externally under root privileges.
            walker_script = """
import os
import sys

search_term = sys.argv[1].lower()
location = sys.argv[2]

if not os.path.exists(location):
    sys.exit(0)

try:
    loc_dev = os.stat(location).st_dev
    for root, dirs, files in os.walk(location):
        # Imitate -xdev by skipping directories on different mount points
        try:
            if os.stat(root).st_dev != loc_dev:
                dirs[:] = []
                continue
        except OSError:
            pass

        # Match directory
        if root != location and search_term in os.path.basename(root).lower():
            print(root)

        # Match files
        for file in files:
            if search_term in file.lower():
                print(os.path.join(root, file))
except Exception:
    pass
"""
            # Call system python3 using sudo -A
            process = subprocess.Popen(
                [
                    "sudo", "-A", "python3", "-c", walker_script, 
                    self.search_term, self.location
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                env=env
            )

            for line in process.stdout:
                path = line.strip()
                if path:
                    self.item_found.emit(path)

            process.wait()

        except Exception as e:
            self.error_occurred.emit(str(e))
        finally:
            self.search_finished.emit()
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

class IndexingDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Options")
        self.resize(400, 300)
        
        layout = QVBoxLayout(self)
        
        # Exact requested title text (not window title)
        title_label = QLabel("file and folder indexing")
        font = QFont()
        font.setBold(True)
        font.setPointSize(12)
        title_label.setFont(font)
        layout.addWidget(title_label)
        
        # On/Off Toggle
        self.enable_cb = QCheckBox("Enable indexing service (requires systemd setup)")
        layout.addWidget(self.enable_cb)
        
        # Drives List
        self.drives_list = QTreeWidget()
        self.drives_list.setHeaderLabels(["Device", "Friendly Name / Mount"])
        
        # Default main drive
        self.add_drive_to_list("/", "/")
        layout.addWidget(self.drives_list)
        
        # Buttons
        btn_layout = QHBoxLayout()
        self.add_drive_btn = QPushButton("Add Drive...")
        self.add_drive_btn.clicked.connect(self.add_drive)
        self.save_btn = QPushButton("Save Settings")
        self.save_btn.clicked.connect(self.accept)
        
        btn_layout.addWidget(self.add_drive_btn)
        btn_layout.addWidget(self.save_btn)
        layout.addLayout(btn_layout)

    def add_drive_to_list(self, device, mount_point):
        item = QTreeWidgetItem([device, mount_point])
        self.drives_list.addTopLevelItem(item)

    def add_drive(self):
        # Open directory picker to select a mounted drive
        folder = QFileDialog.getExistingDirectory(self, "Select Drive Mount Point")
        if folder:
            # Command to find the block device (e.g., /dev/sdb2) for the selected folder
            try:
                device = subprocess.check_output(
                    ["df", "--output=source", folder], text=True
                ).split('\n')[1].strip()
                self.add_drive_to_list(device, folder)
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Could not determine device for {folder}")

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
        # Find menu (Alt + F)
        find_menu = menubar.addMenu("&Find")
        find_action = find_menu.addAction("Find (Ctrl+F)")
        find_action.setShortcut("Ctrl+F")
        find_action.triggered.connect(self.open_find_dialog)

        options_menu = menubar.addMenu("&Options")
        indexing_action = options_menu.addAction("enable file and folder indexing")
        indexing_action.triggered.connect(self.open_indexing_dialog)
        
        self.indexing_dialog = None
        self.use_index = False  # Toggle state

        self.load_settings()
    
    def setup_systemd_service(self):
            try:
                app_dir = os.path.dirname(os.path.abspath(__file__))
        
                # If Nuitka compiled, sys.executable is the binary itself
                if "__compiled__" in globals():
                    # For compiled apps, just run the binary with the flag (no .py file needed)
                    exec_command = f'"{os.path.abspath(sys.argv[0])}" --run-indexer'
                else:
                    # Use the venv python if running from script
                    python_bin = os.path.join(app_dir, "venv", "bin", "python")
                    if not os.path.exists(python_bin):
                        python_bin = sys.executable # fallback
                
                    # Dynamically get the exact path to this script
                    script_path = os.path.abspath(__file__)
                    exec_command = f"{python_bin} {script_path} --run-indexer"

                # Generate the service content dynamically, removing the need for a separate file
                final_content = f"""[Unit]
    Description=linSearch File Indexing Daemon
    After=local-fs.target

    [Service]
    Type=simple
    User=root
    ExecStart={exec_command}
    Restart=on-failure
    RestartSec=5

    [Install]
    WantedBy=multi-user.target
    """

                # We must use sudo to write to /etc/systemd/system/
                tmp_service = os.path.join(tempfile.gettempdir(), "linsearchd.service")
                with open(tmp_service, "w") as f:
                    f.write(final_content)
            
                # Create a temporary sysctl config for inotify limits
                tmp_sysctl = os.path.join(tempfile.gettempdir(), "99-linsearch-inotify.conf")
                with open(tmp_sysctl, "w") as f:
                    f.write("fs.inotify.max_user_watches=524288\n")

                env = os.environ.copy()
                askpass_path, launcher_dir = create_askpass_launcher()
                env["SUDO_ASKPASS"] = askpass_path

                # Copy file, reload daemon, and start/enable service
                subprocess.run(["sudo", "-A", "cp", tmp_service, "/etc/systemd/system/"], env=env, check=True)
            
                # Copy sysctl config and apply it immediately
                subprocess.run(["sudo", "-A", "cp", tmp_sysctl, "/etc/sysctl.d/"], env=env, check=True)
                subprocess.run(["sudo", "-A", "sysctl", "--system"], env=env, check=True)

                subprocess.run(["sudo", "-A", "systemctl", "daemon-reload"], env=env, check=True)
                subprocess.run(["sudo", "-A", "systemctl", "enable", "--now", "linsearchd.service"], env=env, check=True)

                os.remove(tmp_service)
                os.remove(tmp_sysctl)
                if launcher_dir:
                    shutil.rmtree(launcher_dir, ignore_errors=True)

            except Exception as e:
                QMessageBox.warning(self, "Service Error", f"Failed to setup systemd service: {e}") 

    def load_settings(self):
        app_dir = os.path.dirname(os.path.abspath(__file__))
        settings_dir = os.path.join(app_dir, "settings")
        settings_file = os.path.join(settings_dir, "config.json")
        if os.path.exists(settings_file):
            try:
                with open(settings_file, "r") as f:
                    data = json.load(f)
                    self.use_index = data.get("use_index", False)
            except Exception as e:
                print(f"Failed to load settings: {e}")
        else:
            self.use_index = False

    def save_settings(self):
        app_dir = os.path.dirname(os.path.abspath(__file__))
        settings_dir = os.path.join(app_dir, "settings")
        os.makedirs(settings_dir, exist_ok=True)
        settings_file = os.path.join(settings_dir, "config.json")
        try:
            with open(settings_file, "w") as f:
                json.dump({"use_index": self.use_index}, f)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to save settings:\n{e}")
            print(f"Failed to save settings: {e}")

        service_name = "linsearchd.service"

        try:
            # SAFETY CHECK 1: Check if the service is actually installed on the system
            check_installed = subprocess.run(
                ["systemctl", "list-unit-files", service_name], 
                capture_output=True, text=True
            )

            if service_name not in check_installed.stdout:
                if self.use_index:
                    QMessageBox.warning(self, "Service Not Found", "The indexing service is not installed on this machine. this app will install it after this message.")
                return

            # SAFETY CHECK 2: Check the current running status
            is_active = subprocess.run(
                ["systemctl", "is-active", service_name], 
                capture_output=True, text=True
            ).stdout.strip()

            if self.use_index:
                # Only start/enable if it isn't already active
                if is_active != "active":
                    subprocess.run(["systemctl", "enable", "--now", service_name], check=True)
                    QMessageBox.information(self, "Information", "Indexing service is now enabled and started.")
                    print("Indexing service enabled and started.")
            else:
                # Only stop/disable if it is currently running
                if is_active == "active" or is_active == "activating":
                    subprocess.run(["systemctl", "disable", "--now", service_name], check=True)
                    print("Indexing service disabled and stopped.")
                    QMessageBox.information(self, "Information", "Indexing service is now disabled and stopped.")

        except subprocess.CalledProcessError as e:
            print(f"Systemd command failed: {e}")
            QMessageBox.critical(self, "Error", f"Systemd command failed:\n{e}")
        except FileNotFoundError:
            QMessageBox.critical(self, "Error", "systemctl command/systemd not found. Are you on a Linux distribution with systemd?")
            print("systemctl command/systemd not found. Are you on a Linux distribution with systemd?")

    def open_indexing_dialog(self):
        if not self.indexing_dialog:
            self.indexing_dialog = IndexingDialog(self)

        self.indexing_dialog.enable_cb.setChecked(self.use_index)

        if self.indexing_dialog.exec():
            self.use_index = self.indexing_dialog.enable_cb.isChecked()
            self.save_settings() # Save the new state
            if self.use_index:
                # Setup systemd service automatically
                self.setup_systemd_service()
                QMessageBox.information(self, "Indexing", "Indexing enabled. Searches will now query the background database.")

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
        
        # Drive indexing verification
        if self.use_index:
            try:
                if not os.path.exists(location):
                    QMessageBox.warning(self, "Error", f"Location does not exist: {location}")
                    return
                    
                root_dev = os.stat("/").st_dev
                loc_dev = os.stat(location).st_dev
                
                # If the location is on a different drive than root
                if loc_dev != root_dev:
                    is_indexed = False
                    if os.path.exists("/var/lib/linsearch/index.db"):
                        conn = sqlite3.connect("file:/var/lib/linsearch/index.db?mode=ro", uri=True)
                        c = conn.cursor()
                        loc_query = location if location.endswith('/') else location + '/'
                        # Check if any files from this drive's location exist in the database
                        c.execute("SELECT 1 FROM files WHERE path LIKE ? LIMIT 1", (f"{loc_query}%",))
                        is_indexed = c.fetchone() is not None
                        conn.close()
                        
                    if not is_indexed:
                        QMessageBox.warning(self, "Warning", "This location is on a hard drive that is not currently indexed. Please include it in the file and folder indexing options, or disable indexed search.")
                        return
            except Exception as e:
                pass # Ignore if permissions prevent stat check; let the search fail naturally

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
        self.worker = SearchWorker(location, search_term, self)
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
                item.setText(0, new_name)   
                item.setText(1, new_path)   
                item.setData(0, Qt.UserRole, new_path)
            except PermissionError:
                launcher_dir = None
                try:
                    env = os.environ.copy()
                    askpass_path, launcher_dir = create_askpass_launcher()
                    env["SUDO_ASKPASS"] = askpass_path
                    subprocess.run(["sudo", "-A", "mv", current_path, new_path], env=env, check=True)
                    item.setText(0, new_name)
                    item.setText(1, new_path)
                    item.setData(0, Qt.UserRole, new_path)
                except Exception as e:
                    QMessageBox.critical(self, "Error", f"Could not rename even with sudo:\n{e}")
                finally:
                    if launcher_dir:
                        shutil.rmtree(launcher_dir, ignore_errors=True)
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
            env = None
            launcher_dir = None
            try:
                for item in selected_items:
                    path = item.data(0, Qt.UserRole)
                    try:
                        if os.path.isdir(path):
                            shutil.rmtree(path)
                        else:
                            os.remove(path)
                        
                        index = self.results_list.indexOfTopLevelItem(item)
                        self.results_list.takeTopLevelItem(index)
                    except PermissionError:
                        if not env:
                            env = os.environ.copy()
                            askpass_path, launcher_dir = create_askpass_launcher()
                            env["SUDO_ASKPASS"] = askpass_path
                            
                        subprocess.run(["sudo", "-A", "rm", "-rf", path], env=env, check=True)
                        index = self.results_list.indexOfTopLevelItem(item)
                        self.results_list.takeTopLevelItem(index)
                    except Exception as e:
                        QMessageBox.critical(self, "Error", f"Could not delete {path}:\n{e}")
            finally:
                if launcher_dir:
                    shutil.rmtree(launcher_dir, ignore_errors=True)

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
    # Handle indexer daemon request
    if len(sys.argv) > 1 and sys.argv[1] == "--run-indexer":
        indexer_service.main()
        sys.exit(0)

    # Handle password requests before starting the main application.
    if len(sys.argv) > 1 and sys.argv[1] == "--askpass":
        prompt = sys.argv[2] if len(sys.argv) > 2 else "Enter your password:"
        sys.exit(askpass.run_askpass(prompt))

    app = QApplication(sys.argv)
    window = SearchApp()
    window.show()
    sys.exit(app.exec())