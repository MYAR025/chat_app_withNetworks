"""
Database Module - SQLite operations for local storage
"""

import sqlite3
import time
from typing import Optional, Dict, List

class ChatDatabase:
    """Local SQLite database for caching and offline support"""
    
    def __init__(self, db_path="chat_client.db"):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                conversation_id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                title TEXT,
                is_broadcast INTEGER DEFAULT 0,
                last_message_ts INTEGER,
                unread_count INTEGER DEFAULT 0
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                message_id TEXT,
                conversation_id TEXT NOT NULL,
                sender_id TEXT,
                sender_username TEXT,
                text TEXT NOT NULL,
                ts INTEGER NOT NULL,
                status TEXT DEFAULT 'sent',
                client_msg_id TEXT,
                PRIMARY KEY (conversation_id, ts, client_msg_id)
            )
        """)
        
        # Create index for faster duplicate checking
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_client_msg_id 
            ON messages(client_msg_id)
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS outbox (
                client_msg_id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                to_username TEXT,
                group_id TEXT,
                text TEXT NOT NULL,
                created_at INTEGER NOT NULL
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS config (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS credentials (
                username TEXT PRIMARY KEY,
                password TEXT,
                user_id TEXT
            )
        """)
        
        # Add unread_count column if not exists
        try:
            cursor.execute("ALTER TABLE conversations ADD COLUMN unread_count INTEGER DEFAULT 0")
        except:
            pass
        
        conn.commit()
        conn.close()
    
    def get_config(self, key: str) -> Optional[str]:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT value FROM config WHERE key = ?", (key,))
        row = cursor.fetchone()
        conn.close()
        return row[0] if row else None
    
    def set_config(self, key: str, value: str):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)", (key, value))
        conn.commit()
        conn.close()
    
    def save_credentials(self, username: str, password: str, user_id: str):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT OR REPLACE INTO credentials (username, password, user_id) VALUES (?, ?, ?)",
            (username, password, user_id)
        )
        conn.commit()
        conn.close()

    def get_credentials(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("SELECT username, password, user_id FROM credentials LIMIT 1")
        row = cursor.fetchone()
        conn.close()
        return {'username': row[0], 'password': row[1], 'user_id': row[2]} if row else None

    def clear_credentials(self):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        tables = ['conversations', 'messages', 'outbox', 'config', 'credentials']
        try:
            for table in tables:
                cursor.execute(f"DELETE FROM {table}")
            conn.commit()
            cursor.execute("VACUUM")
        except sqlite3.Error as e:
            print(f"Error during logout: {e}")
        finally:
            conn.close()
    
    def insert_conversation(self, conv: Dict):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO conversations 
            (conversation_id, type, title, is_broadcast, last_message_ts, unread_count)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            conv['conversation_id'],
            conv['type'],
            conv.get('title', ''),
            1 if conv.get('is_broadcast', False) else 0,
            conv.get('last_message_ts', 0),
            conv.get('unread_count', 0)
        ))
        conn.commit()
        conn.close()
    
    def get_conversations(self) -> List[Dict]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT * FROM conversations 
            ORDER BY is_broadcast DESC, last_message_ts DESC
        """)
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]
    
    def insert_message(self, msg: Dict):
        """Insert message with duplicate checking"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        try:
            # Check for duplicate by client_msg_id
            client_msg_id = msg.get('client_msg_id', '')
            if client_msg_id:
                cursor.execute(
                    "SELECT 1 FROM messages WHERE client_msg_id = ?", 
                    (client_msg_id,)
                )
                if cursor.fetchone():
                    conn.close()
                    return  # Skip duplicate
            
            # Check for duplicate by message_id
            message_id = msg.get('message_id', '')
            if message_id:
                cursor.execute(
                    "SELECT 1 FROM messages WHERE message_id = ?", 
                    (message_id,)
                )
                if cursor.fetchone():
                    conn.close()
                    return  # Skip duplicate
            
            cursor.execute("""
                INSERT OR IGNORE INTO messages 
                (message_id, conversation_id, sender_id, sender_username, text, ts, status, client_msg_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                message_id,
                msg['conversation_id'],
                msg.get('sender_id', ''),
                msg.get('sender_username', ''),
                msg['text'],
                msg['ts'],
                msg.get('status', 'sent'),
                client_msg_id
            ))
            conn.commit()
        except Exception as e:
            print(f"Error inserting message: {e}")
        conn.close()
    
    def get_messages(self, conversation_id: str, limit: int = 100) -> List[Dict]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("""
            SELECT DISTINCT * FROM messages 
            WHERE conversation_id = ?
            ORDER BY ts ASC
            LIMIT ?
        """, (conversation_id, limit))
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]
    
    def update_conversation_timestamp(self, conversation_id: str, ts: int):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE conversations 
            SET last_message_ts = ?
            WHERE conversation_id = ?
        """, (ts, conversation_id))
        conn.commit()
        conn.close()
    
    def increment_unread(self, conversation_id: str):
        """Increment unread count for a conversation"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE conversations 
            SET unread_count = COALESCE(unread_count, 0) + 1
            WHERE conversation_id = ?
        """, (conversation_id,))
        conn.commit()
        conn.close()
    
    def clear_unread(self, conversation_id: str):
        """Clear unread count for a conversation"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE conversations 
            SET unread_count = 0
            WHERE conversation_id = ?
        """, (conversation_id,))
        conn.commit()
        conn.close()
    
    def update_message_status(self, client_msg_id: str, status: str):
        """Update message status (pending/sent/delivered/read)"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE messages SET status = ? WHERE client_msg_id = ?
        """, (status, client_msg_id))
        conn.commit()
        conn.close()
    
    def add_to_outbox(self, msg: Dict):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("""
            INSERT OR REPLACE INTO outbox 
            (client_msg_id, conversation_id, to_username, group_id, text, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            msg['client_msg_id'],
            msg['conversation_id'],
            msg.get('to_username'),
            msg.get('group_id'),
            msg['text'],
            int(time.time() * 1000)
        ))
        conn.commit()
        conn.close()
    
    def get_outbox(self) -> List[Dict]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM outbox ORDER BY created_at ASC")
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]
    
    def remove_from_outbox(self, client_msg_id: str):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        cursor.execute("DELETE FROM outbox WHERE client_msg_id = ?", (client_msg_id,))
        conn.commit()
        conn.close()
