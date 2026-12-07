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
    
    # Bulk index the root drive (Skipping /proc, /sys, /dev to prevent errors)
    for root, dirs, files in os.walk("/"):
        if root.startswith(("/proc", "/sys", "/dev")): 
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
    # Watch the root directory recursively
    observer.schedule(event_handler, "/", recursive=True)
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