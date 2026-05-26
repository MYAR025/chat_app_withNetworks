"""
Multi-Client TLS Chat Server
Handles concurrent connections with TLS encryption and NDJSON protocol
"""

import socket
import ssl
import json
import threading
import time
import uuid
import logging
from typing import Dict, Set, Optional
from server_database import Database


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ClientSession:
    """Represents a connected client session"""
    def __init__(self, conn: ssl.SSLSocket, addr, session_id: str):
        self.conn = conn
        self.addr = addr
        self.session_id = session_id
        self.user_id: Optional[str] = None
        self.username: Optional[str] = None
        self.device_id: Optional[str] = None
        self.authenticated = False
        self.last_seen = time.time()
        self.lock = threading.Lock()
    
    def send_message(self, message: Dict) -> bool:
        """Send a JSON message to the client"""
        try:
            with self.lock:
                json_str = json.dumps(message)
                self.conn.sendall((json_str + '\n').encode('utf-8'))
                return True
        except Exception as e:
            logger.error(f"Error sending to {self.addr}: {e}")
            return False
    
    def close(self):
        """Close the connection"""
        try:
            self.conn.close()
        except:
            pass


class ChatServer:
    """Main chat server with TLS support"""
    
    def __init__(self, host: str = '0.0.0.0', port: int = 8443, 
                 certfile: str = 'cert.pem', keyfile: str = 'key.pem'):
        self.host = host
        self.port = port
        self.certfile = certfile
        self.keyfile = keyfile
        
        self.db = Database()
        self.sessions: Dict[str, ClientSession] = {}  # session_id -> ClientSession
        self.user_sessions: Dict[str, Set[str]] = {}  # user_id -> set of session_ids
        self.sessions_lock = threading.Lock()
        
        self.running = False
        self.server_socket = None
    
    def start(self):
        """Start the TLS server"""
        # Create SSL context
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certfile, self.keyfile)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        
        # Create server socket
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.bind((self.host, self.port))
        self.server_socket.listen(100)
        
        # Wrap with SSL
        self.server_socket = context.wrap_socket(self.server_socket, server_side=True)
        
        self.running = True
        logger.info(f"Server started on {self.host}:{self.port} with TLS")
        
        # Accept connections
        while self.running:
            try:
                conn, addr = self.server_socket.accept()
                session_id = str(uuid.uuid4())
                session = ClientSession(conn, addr, session_id)
                
                with self.sessions_lock:
                    self.sessions[session_id] = session
                
                logger.info(f"New connection from {addr}, session: {session_id}")
                
                # Handle client in new thread
                thread = threading.Thread(target=self.handle_client, args=(session,))
                thread.daemon = True
                thread.start()
                
            except Exception as e:
                if self.running:
                    logger.error(f"Error accepting connection: {e}")
    
    def handle_client(self, session: ClientSession):
        """Handle a single client connection"""
        buffer = ""
        
        try:
            while self.running:
                data = session.conn.recv(4096).decode('utf-8')
                if not data:
                    break
                
                buffer += data
                
                # Process complete JSON frames (newline-delimited)
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    line = line.strip()
                    
                    if line:
                        try:
                            message = json.loads(line)
                            self.process_message(session, message)
                        except json.JSONDecodeError as e:
                            logger.error(f"Invalid JSON from {session.addr}: {e}")
                            self.send_error(session, None, "Invalid JSON")
        
        except Exception as e:
            logger.error(f"Error handling client {session.addr}: {e}")
        
        finally:
            self.disconnect_client(session)
    
    def process_message(self, session: ClientSession, message: Dict):
        """Process a message from the client"""
        msg_type = message.get('type')
        request_id = message.get('request_id')
        payload = message.get('payload', {})
        
        logger.debug(f"Processing {msg_type} from {session.addr}")
        
        # Route to appropriate handler
        if msg_type == 'signup':
            self.handle_signup(session, request_id, payload)
        elif msg_type == 'login':
            self.handle_login(session, request_id, payload)
        elif msg_type == 'logout':
            self.handle_logout(session, request_id, payload)
        elif msg_type == 'list_chats':
            self.handle_list_chats(session, request_id, payload)
        elif msg_type == 'start_direct':
            self.handle_start_direct(session, request_id, payload)
        elif msg_type == 'user_exists':
            self.handle_user_exists(session, request_id, payload)
        elif msg_type == 'send_direct':
            self.handle_send_direct(session, request_id, payload)
        elif msg_type == 'send_group':
            self.handle_send_group(session, request_id, payload)
        elif msg_type == 'sync':
            self.handle_sync(session, request_id, payload)
        elif msg_type == 'ping':
            self.handle_ping(session, request_id, payload)
        else:
            self.send_error(session, request_id, f"Unknown message type: {msg_type}")
    
    def handle_signup(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle user signup"""
        username = payload.get('username')
        password = payload.get('password')
        
        if not username or not password:
            self.send_error(session, request_id, "Username and password required")
            return
        
        user = self.db.create_user(username, password)
        
        if user:
            logger.info(f"User signup successful: {username}")
            self.send_response(session, request_id, {
                'success': True,
                'user_id': user['user_id'],
                'username': user['username']
            })
        else:
            logger.warning(f"User signup failed: {username} (username exists)")
            self.send_error(session, request_id, "Username already exists")
    
    def handle_login(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle user login"""
        username = payload.get('username')
        password = payload.get('password')
        device_id = payload.get('device_id')
        
        if not username or not password:
            self.send_error(session, request_id, "Username and password required")
            return
        
        user = self.db.authenticate_user(username, password)
        
        if user:
            session.user_id = user['user_id']
            session.username = user['username']
            session.device_id = device_id
            session.authenticated = True
            
            # Track user sessions
            with self.sessions_lock:
                if user['user_id'] not in self.user_sessions:
                    self.user_sessions[user['user_id']] = set()
                self.user_sessions[user['user_id']].add(session.session_id)
            
            logger.info(f"User login successful: {username} (user_id: {user['user_id']}, session: {session.session_id})")
            
            self.send_response(session, request_id, {
                'success': True,
                'user_id': user['user_id'],
                'username': user['username']
            })
        else:
            logger.warning(f"User login failed: {username}")
            self.send_error(session, request_id, "Invalid username or password")
    
    def handle_logout(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle user logout"""
        if not session.authenticated:
            self.send_error(session, request_id, "Not authenticated")
            return
        
        logger.info(f"User logout: {session.username}")
        self.send_response(session, request_id, {'success': True})
        
        # Disconnect will handle cleanup
        session.conn.close()
    
    def handle_list_chats(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle list chats request"""
        if not session.authenticated:
            self.send_error(session, request_id, "Not authenticated")
            return
        
        conversations = self.db.get_conversations_for_user(session.user_id)
        
        self.send_response(session, request_id, {
            'success': True,
            'conversations': conversations
        })
    
    def handle_start_direct(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle start direct chat request"""
        if not session.authenticated:
            self.send_error(session, request_id, "Not authenticated")
            return
        
        username = payload.get('username')
        if not username:
            self.send_error(session, request_id, "Username required")
            return
        
        # Check if user exists
        other_user = self.db.get_user_by_username(username)
        if not other_user:
            self.send_error(session, request_id, "User not found")
            return
        
        if other_user['user_id'] == session.user_id:
            self.send_error(session, request_id, "Cannot chat with yourself")
            return
        
        # Get or create conversation
        conversation_id = self.db.get_or_create_direct_conversation(
            session.user_id, other_user['user_id']
        )
        
        self.send_response(session, request_id, {
            'success': True,
            'conversation_id': conversation_id,
            'username': username
        })
    
    def handle_user_exists(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle user exists check"""
        if not session.authenticated:
            self.send_error(session, request_id, "Not authenticated")
            return
        
        username = payload.get('username')
        if not username:
            self.send_error(session, request_id, "Username required")
            return
        
        exists = self.db.user_exists(username)
        
        self.send_response(session, request_id, {
            'success': True,
            'exists': exists,
            'username': username
        })
    
    def handle_send_direct(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle send direct message"""
        if not session.authenticated:
            self.send_error(session, request_id, "Not authenticated")
            return
        
        to_username = payload.get('to_username')
        client_msg_id = payload.get('client_msg_id')
        text = payload.get('text')
        
        if not to_username or not client_msg_id or not text:
            self.send_error(session, request_id, "Missing required fields")
            return
        
        # Get recipient user
        recipient = self.db.get_user_by_username(to_username)
        if not recipient:
            self.send_error(session, request_id, "Recipient not found")
            return
        
        # Get conversation
        conversation_id = self.db.get_or_create_direct_conversation(
            session.user_id, recipient['user_id']
        )
        
        # Insert message
        message = self.db.insert_message(conversation_id, session.user_id, client_msg_id, text)
        
        if not message:
            self.send_error(session, request_id, "Failed to send message")
            return
        
        # Send ACK to sender
        self.send_response(session, request_id, {
            'success': True,
            'message_id': message['message_id'],
            'ts': message['ts'],
            'duplicate': message.get('duplicate', False)
        })
        
        # If not duplicate, push to recipients with conversation info
        if not message.get('duplicate', False):
            # Add conversation info for recipient to create conversation if needed
            message['conversation_title'] = session.username  # Sender's username for recipient
            message['conversation_type'] = 'direct'
            self.push_message_to_recipients(message)
    
    def handle_send_group(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle send group message (broadcast)"""
        if not session.authenticated:
            self.send_error(session, request_id, "Not authenticated")
            return
        
        group_id = payload.get('group_id')
        client_msg_id = payload.get('client_msg_id')
        text = payload.get('text')
        
        if not group_id or not client_msg_id or not text:
            self.send_error(session, request_id, "Missing required fields")
            return
        
        # Only support broadcast group for now
        if group_id != 'broadcast':
            self.send_error(session, request_id, "Invalid group_id")
            return
        
        # Insert message
        message = self.db.insert_message(group_id, session.user_id, client_msg_id, text)
        
        if not message:
            self.send_error(session, request_id, "Failed to send message")
            return
        
        # Send ACK to sender
        self.send_response(session, request_id, {
            'success': True,
            'message_id': message['message_id'],
            'ts': message['ts'],
            'duplicate': message.get('duplicate', False)
        })
        
        # If not duplicate, push to all other users
        if not message.get('duplicate', False):
            message['conversation_title'] = 'Broadcast'
            message['conversation_type'] = 'group'
            self.push_message_to_recipients(message)
    
    def handle_sync(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle sync request"""
        if not session.authenticated:
            self.send_error(session, request_id, "Not authenticated")
            return
        
        since_ts = payload.get('since_ts')
        full_sync = payload.get('full_sync', False)
        
        # Get messages based on sync type
        if full_sync:
            # Full sync: get ALL messages for this user
            messages = self.db.get_all_messages_for_user(session.user_id)
        else:
            # Normal sync: get undelivered messages
            messages = self.db.get_undelivered_messages(session.user_id, since_ts)
        
        # Mark as delivered
        for msg in messages:
            self.db.mark_delivered(msg['message_id'], session.user_id)
        
        self.send_response(session, request_id, {
            'success': True,
            'messages': messages
        })
    
    def handle_ping(self, session: ClientSession, request_id: str, payload: Dict):
        """Handle ping/heartbeat"""
        session.last_seen = time.time()
        self.send_response(session, request_id, {
            'success': True,
            'pong': True
        })
    
    def push_message_to_recipients(self, message: Dict):
        """Push a message to all online recipients"""
        recipients = message.get('recipients', [])
        
        # Get sender username from database
        conn = self.db._get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE user_id = ?", (message['sender_id'],))
        row = cursor.fetchone()
        sender_username = row['username'] if row else 'Unknown'
        conn.close()
        
        event = {
            'type': 'event',
            'event_type': 'new_message',
            'payload': {
                'message_id': message['message_id'],
                'conversation_id': message['conversation_id'],
                'sender_id': message['sender_id'],
                'sender_username': sender_username,
                'text': message['text'],
                'ts': message['ts'],
                # Include conversation info so recipient can create conversation locally
                'conversation_title': message.get('conversation_title', sender_username),
                'conversation_type': message.get('conversation_type', 'direct')
            }
        }
        
        with self.sessions_lock:
            for recipient_id in recipients:
                if recipient_id in self.user_sessions:
                    # Send to all sessions of this user
                    for session_id in self.user_sessions[recipient_id]:
                        if session_id in self.sessions:
                            session = self.sessions[session_id]
                            if session.send_message(event):
                                # Mark as delivered
                                self.db.mark_delivered(message['message_id'], recipient_id)
    
    def send_response(self, session: ClientSession, request_id: str, payload: Dict):
        """Send a response message"""
        message = {
            'type': 'response',
            'request_id': request_id,
            'payload': payload
        }
        session.send_message(message)
    
    def send_error(self, session: ClientSession, request_id: Optional[str], error: str):
        """Send an error response"""
        message = {
            'type': 'response',
            'request_id': request_id,
            'payload': {
                'success': False,
                'error': error
            }
        }
        session.send_message(message)
    
    def disconnect_client(self, session: ClientSession):
        """Clean up when a client disconnects"""
        logger.info(f"Client disconnected: {session.addr}, session: {session.session_id}")
        
        with self.sessions_lock:
            # Remove from sessions
            if session.session_id in self.sessions:
                del self.sessions[session.session_id]
            
            # Remove from user sessions
            if session.user_id and session.user_id in self.user_sessions:
                self.user_sessions[session.user_id].discard(session.session_id)
                if not self.user_sessions[session.user_id]:
                    del self.user_sessions[session.user_id]
        
        session.close()
    
    def stop(self):
        """Stop the server"""
        logger.info("Stopping server...")
        self.running = False
        
        # Close all client connections
        with self.sessions_lock:
            for session in list(self.sessions.values()):
                session.close()
        
        # Close server socket
        if self.server_socket:
            self.server_socket.close()
        
        logger.info("Server stopped")


def main():
    """Main entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description='Multi-Client TLS Chat Server')
    parser.add_argument('--host', default='0.0.0.0', help='Host to bind to')
    parser.add_argument('--port', type=int, default=8443, help='Port to bind to')
    parser.add_argument('--cert', default='cert.pem', help='Path to certificate file')
    parser.add_argument('--key', default='key.pem', help='Path to key file')
    
    args = parser.parse_args()
    
    server = ChatServer(args.host, args.port, args.cert, args.key)
    
    try:
        server.start()
    except KeyboardInterrupt:
        logger.info("Received interrupt signal")
        server.stop()


if __name__ == '__main__':
    main()
