import os
import sqlite3
import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

DB_PATH = "/var/lib/linsearch/index.db"

class IndexEventHandler(FileSystemEventHandler):
    def __init__(self, db_conn):
        self.conn = db_conn
        self.cursor = self.conn.cursor()

    def on_created(self, event):
        try:
            self.cursor.execute("INSERT OR IGNORE INTO files (path) VALUES (?)", (event.src_path,))
            self.conn.commit()
        except: pass

    def on_deleted(self, event):
        try:
            self.cursor.execute("DELETE FROM files WHERE path = ?", (event.src_path,))
            self.conn.commit()
        except: pass

    def on_moved(self, event):
        try:
            self.cursor.execute("UPDATE files SET path = ? WHERE path = ?", (event.dest_path, event.src_path))
            self.conn.commit()
        except: pass

def build_initial_index(conn):
    cursor = conn.cursor()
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
        
    # Start real-time monitoring
    event_handler = IndexEventHandler(conn)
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