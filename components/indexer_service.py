import os
import sqlite3
import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import queue       # NEW
import threading   # NEW

DB_PATH = "/var/lib/linsearch/index.db"

class IndexEventHandler(FileSystemEventHandler):
    def __init__(self, q):
        self.queue = q

    def on_created(self, event):
        self.queue.put(("INSERT OR IGNORE INTO files (path) VALUES (?)", (event.src_path,)))

    def on_deleted(self, event):
        self.queue.put(("DELETE FROM files WHERE path = ?", (event.src_path,)))

    def on_moved(self, event):
        self.queue.put(("UPDATE files SET path = ? WHERE path = ?", (event.dest_path, event.src_path)))

def db_writer(conn, q):
    cursor = conn.cursor()
    # WAL mode prevents read/write locking conflicts between the daemon and GUI
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.execute("PRAGMA synchronous = NORMAL")
    
    while True:
        # Wait until there is at least one event
        item = q.get()
        if item is None:
            break
            
        batch = [item]
        
        # Drain any other pending events in the queue instantly to batch them
        while True:
            try:
                batch.append(q.get_nowait())
            except queue.Empty:
                break
                
        # Execute the whole batch and commit exactly once
        for stmt, args in batch:
            try:
                cursor.execute(stmt, args)
            except Exception:
                pass
        conn.commit()

def build_initial_index(conn):
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode = WAL")
    cursor.execute('''CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY)''')
    cursor.execute("PRAGMA synchronous = OFF") # Speed up bulk inserts
        
    # Get the device ID of the main root drive
    root_dev = os.stat("/").st_dev 
        
    for root, dirs, files in os.walk("/"):
        # Skip system directories to prevent errors
        if root.startswith(("/proc", "/sys", "/dev", "/run")):
            dirs[:] = [] # Modifying dirs in-place stops os.walk from going deeper
            continue
                
        # If the directory is on a different drive (e.g., /media/user/backup), skip it
        if os.stat(root).st_dev != root_dev:
            dirs[:] = []
            continue
                
        paths = [(os.path.join(root, name),) for name in dirs + files]
        cursor.executemany("INSERT OR IGNORE INTO files (path) VALUES (?)", paths)
    
    conn.commit()

def main():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        
    build_initial_index(conn)

    # Create the queue and start the background database writer thread
    event_queue = queue.Queue()
    writer_thread = threading.Thread(target=db_writer, args=(conn, event_queue), daemon=True)
    writer_thread.start()
        
    # Start real-time monitoring
    event_handler = IndexEventHandler(event_queue)
    observer = Observer()
        
    # 1. Watch the root directory itself (non-recursive) for loose files
    observer.schedule(event_handler, "/", recursive=False)
        
    # 2. Iterate and watch valid top-level directories recursively
    root_dev = os.stat("/").st_dev
    for item in os.listdir("/"):
        path = os.path.join("/", item)
            
        # Explicitly skip virtual directories that break inotify
        if path.startswith(("/proc", "/sys", "/dev", "/run", "/tmp")):
            continue
                
        if os.path.isdir(path):
            try:
                # Ensure the folder belongs to the target drive before tracking
                if os.stat(path).st_dev == root_dev:
                    observer.schedule(event_handler, path, recursive=True)
            except OSError:
                pass
                    
    observer.start()
        
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
    conn.close()

if __name__ == "__main__":
    main()