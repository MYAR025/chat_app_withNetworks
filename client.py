"""
Network Client Module - TLS socket communication
"""

import socket
import ssl
import json
import threading
import queue
import uuid
from typing import Optional, Dict, Callable, List


class ChatClient:
    """TLS chat client for server communication"""
    
    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self.socket: Optional[ssl.SSLSocket] = None
        self.connected = False
        self.authenticated = False
        self.user_id: Optional[str] = None
        self.username: Optional[str] = None
        
        self.pending_requests: Dict[str, queue.Queue] = {}
        self.message_callbacks: List[Callable] = []
        self.connection_callbacks: List[Callable] = []
        
        self.receive_thread: Optional[threading.Thread] = None
        self.running = False
    
    def connect(self) -> bool:
        """Connect to server with TLS"""
        try:
            # Clean up any existing connection first
            if self.socket:
                try:
                    self.socket.close()
                except:
                    pass
                self.socket = None
            
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            sock.settimeout(10)  # 10 second timeout for connect
            
            self.socket = context.wrap_socket(sock)
            self.socket.connect((self.host, self.port))
            self.socket.settimeout(None)  # No timeout after connect
            
            self.connected = True
            self.authenticated = False  # Always reset on new connection
            self.running = True
            
            # Clear any pending requests from old connection
            self.pending_requests.clear()
            
            self.receive_thread = threading.Thread(target=self._receive_loop, daemon=True)
            self.receive_thread.start()
            
            self._notify_connection(True)
            print(f"[OK] Connected to {self.host}:{self.port}")
            return True
        except Exception as e:
            print(f"[ERROR] Connection failed: {e}")
            self.connected = False
            self.authenticated = False
            self._notify_connection(False)
            return False
    
    def disconnect(self):
        """Disconnect from server"""
        self.running = False
        self.connected = False
        self.authenticated = False
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
            self.socket = None
        self._notify_connection(False)
    
    def _receive_loop(self):
        """Receive messages from server"""
        buffer = ""
        while self.running and self.socket:
            try:
                data = self.socket.recv(4096).decode('utf-8')
                if not data:
                    print("[WARN] Server closed connection")
                    break
                
                buffer += data
                
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    line = line.strip()
                    
                    if line:
                        try:
                            message = json.loads(line)
                            self._handle_message(message)
                        except json.JSONDecodeError as e:
                            print(f"JSON error: {e}")
            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    print(f"Receive error: {e}")
                break
        
        # Connection lost - reset state
        self.connected = False
        self.authenticated = False  # IMPORTANT: Reset auth state
        self._notify_connection(False)
        print("[DISCONNECTED] Connection lost, auth reset")
    
    def _handle_message(self, message: Dict):
        """Handle received message"""
        msg_type = message.get('type')
        
        if msg_type == 'response':
            request_id = message.get('request_id')
            if request_id in self.pending_requests:
                self.pending_requests[request_id].put(message.get('payload', {}))
        
        elif msg_type == 'event':
            for callback in self.message_callbacks:
                try:
                    callback(message)
                except Exception as e:
                    print(f"Callback error: {e}")
    
    def _send_request(self, msg_type: str, payload: Dict, timeout: int = 30) -> Dict:
        """Send request and wait for response"""
        if not self.connected or not self.socket:
            raise Exception("Not connected")
        
        request_id = str(uuid.uuid4())
        response_queue = queue.Queue()
        self.pending_requests[request_id] = response_queue
        
        message = {
            'type': msg_type,
            'request_id': request_id,
            'payload': payload
        }
        
        try:
            json_str = json.dumps(message)
            self.socket.sendall((json_str + '\n').encode('utf-8'))
        except Exception as e:
            if request_id in self.pending_requests:
                del self.pending_requests[request_id]
            raise Exception(f"Send failed: {e}")
        
        try:
            response = response_queue.get(timeout=timeout)
            del self.pending_requests[request_id]
            return response
        except queue.Empty:
            if request_id in self.pending_requests:
                del self.pending_requests[request_id]
            raise Exception("Request timeout")
    
    def add_message_callback(self, callback: Callable):
        self.message_callbacks.append(callback)
    
    def add_connection_callback(self, callback: Callable):
        self.connection_callbacks.append(callback)
    
    def _notify_connection(self, connected: bool):
        for callback in self.connection_callbacks:
            try:
                callback(connected)
            except Exception as e:
                print(f"Connection callback error: {e}")
    
    # API Methods
    def signup(self, username: str, password: str) -> Dict:
        return self._send_request('signup', {'username': username, 'password': password})
    
    def login(self, username: str, password: str) -> Dict:
        response = self._send_request('login', {
            'username': username,
            'password': password,
            'device_id': str(uuid.uuid4())
        })
        
        if response.get('success'):
            self.authenticated = True
            self.user_id = response.get('user_id')
            self.username = username
        
        return response
    
    def logout(self) -> Dict:
        response = self._send_request('logout', {})
        self.authenticated = False
        return response
    
    def list_chats(self) -> Dict:
        return self._send_request('list_chats', {})
    
    def start_direct(self, username: str) -> Dict:
        return self._send_request('start_direct', {'username': username})
    
    def user_exists(self, username: str) -> Dict:
        return self._send_request('user_exists', {'username': username})
    
    def send_direct(self, to_username: str, text: str, client_msg_id: str) -> Dict:
        return self._send_request('send_direct', {
            'to_username': to_username,
            'client_msg_id': client_msg_id,
            'text': text
        })
    
    def send_group(self, group_id: str, text: str, client_msg_id: str) -> Dict:
        return self._send_request('send_group', {
            'group_id': group_id,
            'client_msg_id': client_msg_id,
            'text': text
        })
    
    def sync(self, since_ts: Optional[int] = None, full_sync: bool = False) -> Dict:
        payload = {}
        if since_ts:
            payload['since_ts'] = since_ts
        if full_sync:
            payload['full_sync'] = True
        return self._send_request('sync', payload)
