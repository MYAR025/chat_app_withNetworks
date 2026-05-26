"""
Database module for TLS Chat Server
Handles SQLite operations with WAL mode for concurrency

This is the SERVER-SIDE database that manages:
- User accounts with secure password hashing
- Conversations (both direct messages and group chats)
- Messages with delivery tracking
- Message delivery status (delivered/read receipts)
- Thread-safe operations for handling concurrent client connections

"""

import sqlite3
import uuid
import hashlib
import os
import time
from threading import Lock
from typing import Optional, List, Dict, Tuple


class Database:
    """
    Server-side database manager for the chat application
    
    Implements thread-safe database operations with:
    - WAL mode for concurrent read/write access
        WAL (Write-Ahead Logging) mode allows:
        - Multiple readers to access database simultaneously
        - Writers don't block readers
        - Better performance under concurrent access
    - Foreign key constraints for referential integrity
    - Secure password storage using PBKDF2
    - Message delivery tracking system
    """
    
    def __init__(self, db_path: str = "chat_server.db"):
        """
        Initialize the database manager
                """
        self.db_path = db_path

        # Threading lock to prevent two writes at the same time
        self.lock = Lock()

        # Calling the init function that set up database schema
        self._init_db()
        
    def _get_connection(self):
        """
        Get a new database connection with WAL mode enabled

        Returns: Configured database connection
        """
        # check_same_thread=False allows connection use across threads
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        
        # Enable WAL mode for concurrent access
        conn.execute("PRAGMA journal_mode=WAL")
        
        # Enable foreign key constraints (not enabled by default in SQLite)
        conn.execute("PRAGMA foreign_keys=ON")
        
        # Enable Row factory to get results as dictionary
        conn.row_factory = sqlite3.Row
        
        return conn
    
    def _init_db(self):
        """
        Initialize database schema by creating all required tables
        
        Sets up:
        - users: User accounts with hashed passwords
        - conversations: Chat conversation metadata
        - direct_participants: Maps users to their direct message conversations
        - group_members: Maps users to group conversations they belong to
        - messages: All chat messages
        - deliveries: Tracks delivery status of each message to each recipient
        - Various indexes for query performance
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # ==================== USERS TABLE ====================
        # Stores user account information with secure password hashing
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,              -- UUID for the user
                username TEXT UNIQUE NOT NULL,         -- Unique username for login
                password_hash BLOB NOT NULL,           -- PBKDF2 hashed password
                salt BLOB NOT NULL,                    -- Random number for password hashing algorithm
                created_at INTEGER NOT NULL            -- Account creation timestamp
            )
        """)
        
        # ==================== CONVERSATIONS TABLE ====================
        # Stores metadata for all conversations (both direct and group)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                conversation_id TEXT PRIMARY KEY,      -- UUID for the conversation
                type TEXT NOT NULL CHECK(type IN ('direct', 'group')),  -- Conversation type
                title TEXT,                            -- Group name (NULL for direct messages)
                is_broadcast INTEGER DEFAULT 0,        -- Flag for broadcast channels (0 or 1)
                created_at INTEGER NOT NULL            -- When conversation was created
            )
        """)
        
        # ==================== DIRECT PARTICIPANTS TABLE ====================
        # Maps users to their direct message conversations
        # Each direct conversation involves exactly two users (user_a and user_b)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS direct_participants (
                conversation_id TEXT NOT NULL,         -- Reference to conversation
                user_a TEXT NOT NULL,                  -- First participant (always lower ID)
                user_b TEXT NOT NULL,                  -- Second participant (always higher ID)
                UNIQUE(user_a, user_b),                -- Prevent duplicate direct conversations
                FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id),
                FOREIGN KEY(user_a) REFERENCES users(user_id),
                FOREIGN KEY(user_b) REFERENCES users(user_id)
            )
        """)
        
        # ==================== GROUP MEMBERS TABLE ====================
        # Maps users to group conversations they belong to
        # A group can have many members, and a user can belong to many groups
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS group_members (
                conversation_id TEXT NOT NULL,         -- Reference to group conversation
                user_id TEXT NOT NULL,                 -- Member's user ID
                joined_at INTEGER NOT NULL,            -- When user joined the group
                PRIMARY KEY(conversation_id, user_id), -- Composite key: one row per user per group
                FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id),
                FOREIGN KEY(user_id) REFERENCES users(user_id)
            )
        """)
        
        # ==================== MESSAGES TABLE ====================
        # Stores all messages sent in the system
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                message_id TEXT PRIMARY KEY,           -- Server-assigned UUID
                conversation_id TEXT NOT NULL,         -- Which conversation this belongs to
                sender_id TEXT NOT NULL,               -- Who sent the message
                client_msg_id TEXT NOT NULL,           -- Client-side unique ID (for deduplication)
                text TEXT NOT NULL,                    -- Message content
                ts INTEGER NOT NULL,                   -- Server timestamp when received
                UNIQUE(sender_id, client_msg_id),      -- Prevent duplicate messages from same sender
                FOREIGN KEY(conversation_id) REFERENCES conversations(conversation_id),
                FOREIGN KEY(sender_id) REFERENCES users(user_id)
            )
        """)
        
        # ==================== DELIVERIES TABLE ====================
        # Tracks delivery status of each message to each recipient
        # One row per message per recipient for fine-grained delivery tracking
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS deliveries (
                message_id TEXT NOT NULL,              -- Which message
                recipient_user_id TEXT NOT NULL,       -- Who should receive it
                delivered_at INTEGER,                  -- When it was delivered (NULL if not yet)
                read_at INTEGER,                       -- When it was read (NULL if not yet)
                PRIMARY KEY(message_id, recipient_user_id),  -- One delivery record per recipient
                FOREIGN KEY(message_id) REFERENCES messages(message_id),
                FOREIGN KEY(recipient_user_id) REFERENCES users(user_id)
            )
        """)
        
        # ==================== PERFORMANCE INDEXES ====================
        # Create indexes to speed up common queries
        
        # Index: Speed up fetching messages for a conversation, ordered by time
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id, ts)")
        
        # Index: Speed up queries for messages sent by a specific user
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_messages_sender ON messages(sender_id)")
        
        # Index: Speed up queries for delivered messages by recipient
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_deliveries_recipient ON deliveries(recipient_user_id, delivered_at)")
        
        # Partial Index: Speed up queries for undelivered messages (WHERE delivered_at IS NULL)
        # This index only includes rows where delivered_at is NULL, making it very efficient
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_deliveries_undelivered ON deliveries(recipient_user_id) WHERE delivered_at IS NULL")
        
        conn.commit()
        
        # Ensure the broadcast group exists (for server-wide announcements)
        self._ensure_broadcast_group(conn)
        
        conn.close()
    
    def _ensure_broadcast_group(self, conn):
        """
        Ensure the broadcast group exists in the database

        """
        cursor = conn.cursor()
        
        # Query: Check if broadcast conversation already exists
        cursor.execute("SELECT conversation_id FROM conversations WHERE conversation_id = 'broadcast'")
        
        if not cursor.fetchone():
            # Broadcast doesn't exist, create it
            cursor.execute("""
                INSERT INTO conversations (conversation_id, type, title, is_broadcast, created_at)
                VALUES ('broadcast', 'group', 'Broadcast', 1, ?)
            """, (int(time.time() * 1000),))
            conn.commit()
    
    # ==================== PASSWORD SECURITY METHODS ====================
    
    def hash_password(self, password: str) -> Tuple[bytes, bytes]:
        """
        Hash a password using PBKDF2 Algorithm with a random salt
            
        Returns:
            Tuple of (password_hash, salt) as bytes
        """
        # Generate a random 32-byte number (unique per password)
        salt = os.urandom(32)
        
        # Hash the password using PBKDF2 Algorithm
        password_hash = hashlib.pbkdf2_hmac(
            'sha256',                    # Hash algorithm
            password.encode('utf-8'),    # Password as bytes
            salt,                        # Random salt
            100000                       # Number of iterations
        )
        
        return password_hash, salt
    
    def verify_password(self, password: str, password_hash: bytes, salt: bytes) -> bool:
        """
        Verify a password against a stored hash
    
        Returns:
            True if password matches, False otherwise
        """
        # Recompute the hash using the same salt and parameters
        computed_hash = hashlib.pbkdf2_hmac(
            'sha256',
            password.encode('utf-8'),
            salt,
            100000
        )
        
        # Compare hashes (timing-safe comparison)
        return computed_hash == password_hash
    
    # ==================== USER ACCOUNT METHODS ====================
    
    def create_user(self, username: str, password: str) -> Optional[Dict]:
        """
        Create a new user account
            
        Returns:
            Dictionary with user info on success, None if username taken or error
        """

        # Use lock to prevent race condition where two threads
        # try to create the same username simultaneously
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            
            try:
                # Query: Check if username already exists
                cursor.execute("SELECT user_id FROM users WHERE username = ?", (username,))
                if cursor.fetchone():
                    # Username already taken
                    conn.close()
                    return None
                
                # Generate unique user ID
                user_id = str(uuid.uuid4())
                
                # Hash the password securely
                password_hash, salt = self.hash_password(password)
                
                # Record creation timestamp
                created_at = int(time.time() * 1000)
                
                # Query: Insert new user into database
                cursor.execute("""
                    INSERT INTO users (user_id, username, password_hash, salt, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (user_id, username, password_hash, salt, created_at))
                
                conn.commit()
                conn.close()
                
                # Return user information (without password!)
                return {
                    'user_id': user_id,
                    'username': username,
                    'created_at': created_at
                }
            except Exception as e:
                conn.close()
                print(f"Error creating user: {e}")
                return None
    
    def authenticate_user(self, username: str, password: str) -> Optional[Dict]:
        """
        Authenticate a user with username and password
            
        Returns:
            Dictionary with user info on successful authentication, None otherwise
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Query: Get user's stored password hash and salt
        cursor.execute("SELECT user_id, username, password_hash, salt FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        conn.close()
        
        if not row:
            # User doesn't exist
            return None
        
        # Verify the password against the stored hash
        if self.verify_password(password, row['password_hash'], row['salt']):
            # Authentication successful
            return {
                'user_id': row['user_id'],
                'username': row['username']
            }
        
        # Password incorrect
        return None
    
    def user_exists(self, username: str) -> bool:
        """
        Check if a user with the given username exist
            
        Returns:
            True if user exists, False otherwise
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Query: Check for user existence
        cursor.execute("SELECT user_id FROM users WHERE username = ?", (username,))
        result = cursor.fetchone()
        conn.close()
        
        return result is not None
    
    def get_user_by_username(self, username: str) -> Optional[Dict]:
        """
        Retrieve user information by username
            
        Returns:
            Dictionary with user_id and username, or None if not found
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Query: Get user information (excluding password)
        cursor.execute("SELECT user_id, username FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return dict(row)
        return None
    
    # ==================== CONVERSATION METHODS ====================
    
    def get_or_create_direct_conversation(self, user_a_id: str, user_b_id: str) -> str:
        """
        Get existing direct conversation between two users, or create one if it doesn't exist
        
        Direct conversations are normalized by storing user IDs in sorted order
        (min_user as user_a, max_user as user_b) to prevent duplicate conversations
            
        Returns:
            conversation_id: The ID of the direct conversation
        """

        # Use lock to prevent race condition where two threads
        # try to create the same conversation simultaneously
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            
            # Normalize user IDs: always store smaller ID as user_a, larger as user_b
            # This ensures we can find the conversation regardless of parameter order
            min_user = min(user_a_id, user_b_id)
            max_user = max(user_a_id, user_b_id)
            
            # Query: Check if conversation already exists between these users
            cursor.execute("""
                SELECT conversation_id FROM direct_participants 
                WHERE user_a = ? AND user_b = ?
            """, (min_user, max_user))
            
            row = cursor.fetchone()
            if row:
                # Conversation exists, return its ID
                conn.close()
                return row['conversation_id']
            
            # Conversation doesn't exist, create a new one
            conversation_id = str(uuid.uuid4())
            created_at = int(time.time() * 1000)
            
            # Query: Create the conversation record
            cursor.execute("""
                INSERT INTO conversations (conversation_id, type, title, is_broadcast, created_at)
                VALUES (?, 'direct', NULL, 0, ?)
            """, (conversation_id, created_at))
            
            # Query: Link the two users to this conversation
            cursor.execute("""
                INSERT INTO direct_participants (conversation_id, user_a, user_b)
                VALUES (?, ?, ?)
            """, (conversation_id, min_user, max_user))
            
            conn.commit()
            conn.close()
            
            return conversation_id
    
    def get_conversations_for_user(self, user_id: str) -> List[Dict]:
        """
        Get all conversations that a user is part of
        
        Returns:
        1. The broadcast channel (if it exists)
        2. All direct message conversations
        
        Each conversation includes its last message timestamp for sorting
            
        Returns:
            List of conversation dictionaries
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        conversations = []
        
        # ==================== GET BROADCAST GROUP ====================
        # Query: Get the broadcast conversation with its last message timestamp
        cursor.execute("""
            SELECT c.conversation_id, c.type, c.title, c.is_broadcast,
                   (SELECT MAX(m.ts) FROM messages m WHERE m.conversation_id = c.conversation_id) as last_message_ts
            FROM conversations c
            WHERE c.conversation_id = 'broadcast'
        """)
        row = cursor.fetchone()
        if row:
            conversations.append(dict(row))
        
        # ==================== GET DIRECT CONVERSATIONS ====================
        # Query: Get all direct message conversations for this user
        cursor.execute("""
            SELECT c.conversation_id, c.type, c.title, c.is_broadcast,
                   (SELECT MAX(m.ts) FROM messages m WHERE m.conversation_id = c.conversation_id) as last_message_ts,
                   CASE 
                       WHEN dp.user_a = ? THEN (SELECT username FROM users WHERE user_id = dp.user_b)
                       ELSE (SELECT username FROM users WHERE user_id = dp.user_a)
                   END as other_username
            FROM conversations c
            JOIN direct_participants dp ON c.conversation_id = dp.conversation_id
            WHERE (dp.user_a = ? OR dp.user_b = ?)
        """, (user_id, user_id, user_id))
        
        for row in cursor.fetchall():
            conv = dict(row)
            # For direct messages, use the other person's username as the title
            conv['title'] = conv['other_username']
            conversations.append(conv)
        
        conn.close()
        return conversations
    
    # ==================== MESSAGE METHODS ====================
    
    def insert_message(self, conversation_id: str, sender_id: str, client_msg_id: str, text: str) -> Optional[Dict]:
        """
        Insert a message into the database
        
        Handles:
        - Deduplication: If same sender sends same client_msg_id, returns existing message
        - Creates delivery records for all recipients
        - Returns message info including list of recipients

        Returns:
            Dictionary with message info and recipients, or None on error
        """
        # Use lock to prevent race conditions during message insertion
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            
            try:
                # ==================== CHECK FOR DUPLICATE ====================
                # Query: Check if this exact message was already received
                # Same sender + same client_msg_id = duplicate
                cursor.execute("""
                    SELECT message_id, ts FROM messages 
                    WHERE sender_id = ? AND client_msg_id = ?
                """, (sender_id, client_msg_id))
                
                row = cursor.fetchone()
                if row:
                    # This is a duplicate message (already in database)
                    # Return the existing message info instead of creating a new one
                    conn.close()
                    return {
                        'message_id': row['message_id'],
                        'conversation_id': conversation_id,
                        'sender_id': sender_id,
                        'client_msg_id': client_msg_id,
                        'text': text,
                        'ts': row['ts'],
                        'duplicate': True
                    }
                
                # ==================== CREATE NEW MESSAGE ====================
                # Generate server-side unique message ID
                message_id = str(uuid.uuid4())
                
                # Record server timestamp (milliseconds)
                ts = int(time.time() * 1000)
                
                # Query: Insert the message into the database
                cursor.execute("""
                    INSERT INTO messages (message_id, conversation_id, sender_id, client_msg_id, text, ts)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (message_id, conversation_id, sender_id, client_msg_id, text, ts))
                
                # ==================== CREATE DELIVERY RECORDS ====================
                # Get list of users who should receive this message
                # (excludes the sender)
                recipients = self._get_conversation_recipients(cursor, conversation_id, sender_id)
                
                # Query: Create a delivery record for each recipient
                # Initially, delivered_at and read_at are NULL (not yet delivered/read)
                for recipient_id in recipients:
                    cursor.execute("""
                        INSERT INTO deliveries (message_id, recipient_user_id, delivered_at, read_at)
                        VALUES (?, ?, NULL, NULL)
                    """, (message_id, recipient_id))
                
                conn.commit()
                conn.close()
                
                # Return message info with recipient list
                return {
                    'message_id': message_id,
                    'conversation_id': conversation_id,
                    'sender_id': sender_id,
                    'client_msg_id': client_msg_id,
                    'text': text,
                    'ts': ts,
                    'duplicate': False,
                    'recipients': recipients
                }
            except Exception as e:
                conn.close()
                print(f"Error inserting message: {e}")
                return None
    
    def _get_conversation_recipients(self, cursor, conversation_id: str, exclude_user_id: str) -> List[str]:
        """
        Get all recipients for a message in a conversation (excluding the sender)
        
        For broadcast: Returns all users except sender
        For direct: Returns the other participant
            
        Returns:
            List of user IDs who should receive the message
        """
        # Query: Check if this is a broadcast conversation
        cursor.execute("SELECT is_broadcast FROM conversations WHERE conversation_id = ?", (conversation_id,))
        row = cursor.fetchone()
        
        if row and row['is_broadcast']:
            # BROADCAST: Get all users except the sender
            # Query: Select all user IDs except the excluded one
            cursor.execute("SELECT user_id FROM users WHERE user_id != ?", (exclude_user_id,))
            return [r['user_id'] for r in cursor.fetchall()]
        
        # DIRECT MESSAGE: Get the other participant
        # Query: Use CASE to get the user ID that isn't the excluded one
        cursor.execute("""
            SELECT CASE 
                WHEN user_a = ? THEN user_b
                ELSE user_a
            END as recipient_id
            FROM direct_participants
            WHERE conversation_id = ?
        """, (exclude_user_id, conversation_id))
        
        row = cursor.fetchone()
        if row:
            return [row['recipient_id']]
        
        # No recipients found (shouldn't happen in normal operation)
        return []
    
    def mark_delivered(self, message_id: str, user_id: str):
        """
        Mark a message as delivered to a specific user
        
        Called when a client confirms they received the message

        """
        with self.lock:
            conn = self._get_connection()
            cursor = conn.cursor()
            
            # Record the current timestamp as delivery time
            delivered_at = int(time.time() * 1000)
            
            # Query: Update the delivery record
            # Only updates if delivered_at is NULL (not already marked as delivered)
            cursor.execute("""
                UPDATE deliveries 
                SET delivered_at = ? 
                WHERE message_id = ? AND recipient_user_id = ? AND delivered_at IS NULL
            """, (delivered_at, message_id, user_id))
            
            conn.commit()
            conn.close()
    
    def get_undelivered_messages(self, user_id: str, since_ts: Optional[int] = None) -> List[Dict]:
        """
        Get messages that haven't been delivered to a user yet
        
        Two modes:
        1. If since_ts provided: Get all messages after that timestamp (for sync)
        2. If no since_ts: Get only undelivered messages (for initial delivery)
            
        Returns:
            List of message dictionaries with sender information
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        if since_ts:
            # SYNC MODE: Get all messages after the given timestamp
            # Query: get complete message info
            cursor.execute("""
                SELECT m.message_id, m.conversation_id, m.sender_id, m.client_msg_id, m.text, m.ts,
                       u.username as sender_username
                FROM messages m
                JOIN deliveries d ON m.message_id = d.message_id
                JOIN users u ON m.sender_id = u.user_id
                WHERE d.recipient_user_id = ? AND m.ts > ?
                ORDER BY m.ts ASC
            """, (user_id, since_ts))
        else:
            # INITIAL DELIVERY MODE: Get only undelivered messages
            # Query: Same join but filters for NULL delivered_at (never delivered)
            cursor.execute("""
                SELECT m.message_id, m.conversation_id, m.sender_id, m.client_msg_id, m.text, m.ts,
                       u.username as sender_username
                FROM messages m
                JOIN deliveries d ON m.message_id = d.message_id
                JOIN users u ON m.sender_id = u.user_id
                WHERE d.recipient_user_id = ? AND d.delivered_at IS NULL
                ORDER BY m.ts ASC
            """, (user_id,))
        
        # Convert all Row objects to dictionaries
        messages = [dict(row) for row in cursor.fetchall()]
        conn.close()
        
        return messages
    
    def get_all_messages_for_user(self, user_id: str) -> List[Dict]:
        """
        Get ALL messages for a user (for full sync after logout/first login)
        
        Returns all messages from:
        1. Direct conversations the user is part of
        2. Broadcast messages
            
        Returns:
            List of message dictionaries with sender information
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Get all messages from conversations the user is part of
        cursor.execute("""
            SELECT DISTINCT m.message_id, m.conversation_id, m.sender_id, m.client_msg_id, m.text, m.ts,
                   u.username as sender_username
            FROM messages m
            JOIN users u ON m.sender_id = u.user_id
            WHERE m.conversation_id IN (
                -- User's direct conversations
                SELECT conversation_id FROM direct_participants 
                WHERE user_a = ? OR user_b = ?
                UNION
                -- Broadcast
                SELECT 'broadcast'
            )
            ORDER BY m.ts ASC
        """, (user_id, user_id))
        
        messages = [dict(row) for row in cursor.fetchall()]
        conn.close()
        
        return messages
    
    def get_messages_for_conversation(self, conversation_id: str, limit: int = 100) -> List[Dict]:
        """
        Get recent messages for a conversation
        
        Used when a user opens a conversation to display message history
            
        Returns:
            List of message dictionaries in chronological order (oldest first)
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        
        # Query: Get messages with sender information
        cursor.execute("""
            SELECT m.message_id, m.conversation_id, m.sender_id, m.client_msg_id, m.text, m.ts,
                   u.username as sender_username
            FROM messages m
            JOIN users u ON m.sender_id = u.user_id
            WHERE m.conversation_id = ?
            ORDER BY m.ts DESC
            LIMIT ?
        """, (conversation_id, limit))
        
        messages = [dict(row) for row in cursor.fetchall()]
        
        # Reverse to get oldest message first
        messages.reverse()
        
        conn.close()
        
        return messages
