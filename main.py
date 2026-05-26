"""
Main Application Module - Entry point and app orchestration
"""

import tkinter as tk
import threading
import time
from typing import Optional, Dict

from database import ChatDatabase
from client import ChatClient
from screens import LoginScreen, ChatListScreen, ChatScreen
from ui_components import COLORS


class ChatApp(tk.Tk):
    """Main chat application"""
    
    def __init__(self):
        super().__init__()
        
        self.title("Chat App")
        self.geometry("900x700")
        self.configure(bg=COLORS['bg'])
        self.minsize(700, 500)
        
        self.db = ChatDatabase()
        
        # Ensure broadcast exists
        convs = self.db.get_conversations()
        has_broadcast = any(c['conversation_id'] == 'broadcast' for c in convs)
        if not has_broadcast:
            self.db.insert_conversation({
                'conversation_id': 'broadcast',
                'type': 'group',
                'title': 'Broadcast',
                'is_broadcast': 1,
                'last_message_ts': 0,
                'unread_count': 0
            })
        
        host = self.db.get_config('server_host') or 'localhost'
        port = int(self.db.get_config('server_port') or '8443')
        
        self.client = ChatClient(host, port)
        self.client.add_message_callback(self._handle_incoming_message)
        self.client.add_connection_callback(self._handle_connection_change)
        
        self._saved_creds = None
        self.current_screen = None
        self._outbox_sending = False  # Prevent multiple outbox sends
        
        creds = self.db.get_credentials()
        if creds:
            self._saved_creds = creds
            self._try_auto_login(creds)
        else:
            self.show_login()
        
        self.after(5000, self._monitor_connection)
        self.protocol("WM_DELETE_WINDOW", self._on_closing)
    
    def _try_auto_login(self, creds: Dict):
        self.show_login()
        
        def do_login():
            try:
                time.sleep(0.5)
                if self.client.connect():
                    response = self.client.login(creds['username'], creds['password'])
                    if response.get('success'):
                        time.sleep(0.3)
                        self.after(0, self.show_chat_list)
                        return
            except Exception as e:
                print(f"Auto-login failed: {e}")
        
        threading.Thread(target=do_login, daemon=True).start()
    
    def show_login(self):
        if self.current_screen:
            self.current_screen.pack_forget()
        self.current_screen = LoginScreen(self, self)
        self.current_screen.pack(fill=tk.BOTH, expand=True)
    
    def show_chat_list(self):
        if self.current_screen:
            self.current_screen.pack_forget()
        
        if self.client.username:
            self.title(f"Chat App - {self.client.username}")
        
        self.current_screen = ChatListScreen(self, self)
        self.current_screen.pack(fill=tk.BOTH, expand=True)
        
        # Send pending outbox messages
        if self.client.connected and self.client.authenticated:
            self._send_outbox_messages()
    
    def show_chat(self, conversation: Dict):
        if self.current_screen:
            self.current_screen.pack_forget()
        
        # Clear unread count when opening chat
        self.db.clear_unread(conversation['conversation_id'])
        
        self.current_screen = ChatScreen(self, self, conversation)
        self.current_screen.pack(fill=tk.BOTH, expand=True)
    
    def reconnect(self):
        self.client.disconnect()
        
        host = self.db.get_config('server_host') or 'localhost'
        port = int(self.db.get_config('server_port') or '8443')
        
        self.client = ChatClient(host, port)
        self.client.add_message_callback(self._handle_incoming_message)
        self.client.add_connection_callback(self._handle_connection_change)
    
    def _handle_incoming_message(self, event: Dict):
        """Handle incoming message event (REAL-TIME)"""
        if event.get('event_type') == 'new_message':
            payload = event.get('payload', {})
            conversation_id = payload.get('conversation_id')
            
            # Check if conversation exists
            convs = self.db.get_conversations()
            conv_exists = any(c['conversation_id'] == conversation_id for c in convs)
            
            if not conv_exists:
                conv_title = payload.get('conversation_title', payload.get('sender_username', 'Unknown'))
                conv_type = payload.get('conversation_type', 'direct')
                is_broadcast = 1 if conversation_id == 'broadcast' else 0
                
                new_conv = {
                    'conversation_id': conversation_id,
                    'type': conv_type,
                    'title': conv_title,
                    'is_broadcast': is_broadcast,
                    'last_message_ts': payload.get('ts', 0),
                    'unread_count': 0
                }
                self.db.insert_conversation(new_conv)
                
                if isinstance(self.current_screen, ChatListScreen):
                    self.after(0, self.current_screen._load_conversations)
            
            message = {
                'message_id': payload.get('message_id'),
                'conversation_id': conversation_id,
                'sender_id': payload.get('sender_id'),
                'sender_username': payload.get('sender_username', 'Unknown'),
                'text': payload.get('text'),
                'ts': payload.get('ts'),
                'status': 'received',
                'client_msg_id': payload.get('client_msg_id', payload.get('message_id'))
            }
            
            # Save to database
            self.db.insert_message(message)
            self.db.update_conversation_timestamp(conversation_id, message['ts'])
            
            # Update unread count if not viewing this chat
            if isinstance(self.current_screen, ChatScreen):
                if self.current_screen.conversation['conversation_id'] == conversation_id:
                    self.current_screen.add_message(message)
                else:
                    # Different chat open, increment unread
                    self.db.increment_unread(conversation_id)
            else:
                # Not in chat screen, increment unread
                self.db.increment_unread(conversation_id)
            
            # Refresh chat list
            if isinstance(self.current_screen, ChatListScreen):
                self.after(0, self.current_screen._update_list_only)
    
    def _handle_connection_change(self, connected: bool):
        print(f"[CONN] Connection changed: {'Connected' if connected else 'Disconnected'}")
        print(f"[CONN] Auth status: {self.client.authenticated}")
        
        if isinstance(self.current_screen, ChatListScreen):
            self.current_screen.update_connection_status(connected)
        
        if connected:
            if not self.client.authenticated:
                print("[CONN] Connected but not authenticated, starting re-auth...")
                self._try_reauth_and_sync()
            else:
                print("[CONN] Connected and authenticated, sending outbox...")
                self._outbox_sending = False  # Reset flag
                self._send_outbox_messages()
    
    def _try_reauth_and_sync(self):
        def do_reauth():
            try:
                creds = self._saved_creds or self.db.get_credentials()
                if creds:
                    print("[RECONNECT] Re-authenticating...")
                    time.sleep(0.5)  # Small delay for connection to stabilize
                    response = self.client.login(creds['username'], creds['password'])
                    if response.get('success'):
                        print("[RECONNECT] Re-authenticated successfully")
                        # Force outbox send after re-auth
                        self._outbox_sending = False
                        self._send_outbox_messages()
                    else:
                        print(f"[RECONNECT] Re-auth failed: {response.get('error')}")
            except Exception as e:
                print(f"[RECONNECT] Re-auth error: {e}")
        
        threading.Thread(target=do_reauth, daemon=True).start()
    
    def _send_outbox_messages(self):
        """Send all pending messages from outbox"""
        if self._outbox_sending:
            print("[OUTBOX] Already sending, skipping")
            return
        
        def do_send():
            self._outbox_sending = True
            try:
                time.sleep(0.5)  # Brief delay for connection
                
                outbox = self.db.get_outbox()
                if not outbox:
                    print("[OUTBOX] No pending messages")
                    return
                
                print(f"[OUTBOX] Sending {len(outbox)} pending messages")
                sent_count = 0
                
                for msg in outbox:
                    try:
                        # Check connection before each send
                        if not self.client.connected:
                            print("[OUTBOX] Connection lost, stopping")
                            break
                        if not self.client.authenticated:
                            print("[OUTBOX] Not authenticated, stopping")
                            break
                        
                        print(f"[OUTBOX] Sending: {msg['client_msg_id'][:8]}... '{msg['text'][:20]}'")
                        
                        if msg.get('group_id'):
                            response = self.client.send_group(msg['group_id'], msg['text'], msg['client_msg_id'])
                        else:
                            response = self.client.send_direct(msg['to_username'], msg['text'], msg['client_msg_id'])
                        
                        if response.get('success'):
                            self.db.remove_from_outbox(msg['client_msg_id'])
                            self.db.update_message_status(msg['client_msg_id'], 'sent')
                            sent_count += 1
                            print(f"[OUTBOX] ✓ Sent successfully")
                            
                            # Update UI if chat screen is open
                            if isinstance(self.current_screen, ChatScreen):
                                self.after(0, self.current_screen._display_messages)
                        else:
                            print(f"[OUTBOX] ✗ Failed: {response.get('error')}")
                    except Exception as e:
                        print(f"[OUTBOX] ✗ Error: {e}")
                        # Don't break on error, try next message
                
                print(f"[OUTBOX] Completed: {sent_count}/{len(outbox)} sent")
                
            except Exception as e:
                print(f"[OUTBOX] Error: {e}")
            finally:
                self._outbox_sending = False
        
        threading.Thread(target=do_send, daemon=True).start()
    
    def _monitor_connection(self):
        if not self.client.connected:
            creds = self._saved_creds or self.db.get_credentials()
            if creds:
                def try_reconnect():
                    try:
                        print("[MONITOR] Connection lost, attempting reconnect...")
                        time.sleep(1)
                        if self.client.connect():
                            print("[MONITOR] Reconnected successfully")
                            # Connection callback will handle re-auth
                    except Exception as e:
                        print(f"[MONITOR] Reconnect failed: {e}")
                
                threading.Thread(target=try_reconnect, daemon=True).start()
        
        # Check every 5 seconds
        self.after(5000, self._monitor_connection)
    
    def _on_closing(self):
        self.client.disconnect()
        self.destroy()


def main():
    app = ChatApp()
    app.mainloop()


if __name__ == '__main__':
    main()
