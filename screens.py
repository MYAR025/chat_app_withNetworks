"""
Screens Module - All application screens
"""

import tkinter as tk
from tkinter import messagebox, simpledialog
import threading
import time
import uuid
from typing import Optional, Dict

from ui_components import *
from database import ChatDatabase
from client import ChatClient


class LoginScreen(tk.Frame):
    """Modern login/signup screen"""
    
    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS['bg'])
        self.app = app
        self._create_widgets()
    
    def _create_widgets(self):
        container = tk.Frame(self, bg=COLORS['bg'])
        container.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        
        title = tk.Label(container, text="Chat App", font=('Segoe UI', 32, 'bold'),
                        fg=COLORS['primary'], bg=COLORS['bg'])
        title.pack(pady=(0, 30))
        
        subtitle = tk.Label(container, text="Connect with friends instantly",
                           font=('Segoe UI', 11), fg=COLORS['text_secondary'], bg=COLORS['bg'])
        subtitle.pack(pady=(0, 40))
        
        form_frame = tk.Frame(container, bg=COLORS['bg'])
        form_frame.pack(pady=10)
        
        self.username_entry = ModernEntry(form_frame, placeholder="Username", width=30)
        self.username_entry.pack(pady=8, ipady=8)
        
        self.password_entry = ModernEntry(form_frame, placeholder="Password", width=30, show='*')
        self.password_entry.pack(pady=8, ipady=8)
        
        btn_frame = tk.Frame(container, bg=COLORS['bg'])
        btn_frame.pack(pady=25)
        
        ModernButton(btn_frame, text="Login", command=self._login, width=15).pack(side=tk.LEFT, padx=5)
        ModernButton(btn_frame, text="Sign Up", command=self._signup, style='secondary', width=15).pack(side=tk.LEFT, padx=5)
        
        settings_btn = tk.Label(container, text="Server Settings", font=('Segoe UI', 10, 'underline'),
                               fg=COLORS['primary'], bg=COLORS['bg'], cursor='hand2')
        settings_btn.pack(pady=15)
        settings_btn.bind('<Button-1>', lambda e: self._server_config())
        
        self.status_label = tk.Label(container, text="", font=('Segoe UI', 10),
                                    fg=COLORS['danger'], bg=COLORS['bg'])
        self.status_label.pack(pady=10)
        
        self.username_entry.bind('<Return>', lambda e: self.password_entry.focus())
        self.password_entry.bind('<Return>', lambda e: self._login())
    
    def _server_config(self):
        from tkinter import Toplevel
        
        dialog = Toplevel(self)
        dialog.title("Server Configuration")
        dialog.geometry("400x250")
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()
        
        frame = tk.Frame(dialog, bg=COLORS['bg'])
        frame.pack(fill=tk.BOTH, expand=True, padx=30, pady=20)
        
        tk.Label(frame, text="Server Host:", font=('Segoe UI', 10), bg=COLORS['bg']).pack(anchor=tk.W, pady=(10, 5))
        host_entry = ModernEntry(frame, width=40)
        host_entry.pack(fill=tk.X, ipady=8)
        host_entry.insert(0, self.app.db.get_config('server_host') or 'localhost')
        
        tk.Label(frame, text="Server Port:", font=('Segoe UI', 10), bg=COLORS['bg']).pack(anchor=tk.W, pady=(15, 5))
        port_entry = ModernEntry(frame, width=40)
        port_entry.pack(fill=tk.X, ipady=8)
        port_entry.insert(0, self.app.db.get_config('server_port') or '8443')
        
        def save():
            host = host_entry.get().strip()
            port = port_entry.get().strip()
            if host and port:
                try:
                    int(port)
                    self.app.db.set_config('server_host', host)
                    self.app.db.set_config('server_port', port)
                    self.app.reconnect()
                    dialog.destroy()
                except ValueError:
                    messagebox.showerror("Error", "Invalid port number", parent=dialog)
        
        ModernButton(frame, text="Save & Reconnect", command=save).pack(pady=20)
    
    def _login(self):
        username = self.username_entry.get_value()
        password = self.password_entry.get_value()
        
        if not username or not password:
            self.status_label.config(text="Please fill in all fields")
            return
        
        self.status_label.config(text="Connecting...", fg=COLORS['primary'])
        self.update()
        
        def do_login():
            try:
                if not self.app.client.connected:
                    if not self.app.client.connect():
                        self.after(0, lambda: self.status_label.config(
                            text="Connection failed. Check server settings.", fg=COLORS['danger']))
                        return
                
                response = self.app.client.login(username, password)
                
                if response.get('success'):
                    self.app.db.save_credentials(username, password, response['user_id'])
                    self.app._saved_creds = {'username': username, 'password': password, 'user_id': response['user_id']}
                    time.sleep(0.2)
                    self.after(0, self.app.show_chat_list)
                else:
                    error = response.get('error', 'Login failed')
                    self.after(0, lambda: self.status_label.config(text=error, fg=COLORS['danger']))
            except Exception as e:
                self.after(0, lambda: self.status_label.config(text=str(e), fg=COLORS['danger']))
        
        threading.Thread(target=do_login, daemon=True).start()
    
    def _signup(self):
        username = self.username_entry.get_value()
        password = self.password_entry.get_value()
        
        if not username or not password:
            self.status_label.config(text="Please fill in all fields")
            return
        
        self.status_label.config(text="Creating account...", fg=COLORS['primary'])
        self.update()
        
        def do_signup():
            try:
                if not self.app.client.connected:
                    if not self.app.client.connect():
                        self.after(0, lambda: self.status_label.config(
                            text="Connection failed. Check server settings.", fg=COLORS['danger']))
                        return
                
                response = self.app.client.signup(username, password)
                
                if response.get('success'):
                    self.after(0, lambda: messagebox.showinfo("Success", "Account created! Please login."))
                    self.after(0, lambda: self.status_label.config(text="Account created!", fg=COLORS['success']))
                else:
                    error = response.get('error', 'Signup failed')
                    self.after(0, lambda: self.status_label.config(text=error, fg=COLORS['danger']))
            except Exception as e:
                self.after(0, lambda: self.status_label.config(text=str(e), fg=COLORS['danger']))
        
        threading.Thread(target=do_signup, daemon=True).start()


class ChatListScreen(tk.Frame):
    """Modern chat list screen"""
    
    def __init__(self, parent, app):
        super().__init__(parent, bg=COLORS['bg'])
        self.app = app
        self.conversations = []
        self._create_widgets()
        self._load_conversations()
    
    def _create_widgets(self):
        header = tk.Frame(self, bg=COLORS['bg'], height=70)
        header.pack(fill=tk.X, padx=20, pady=(15, 10))
        header.pack_propagate(False)
        
        title = tk.Label(header, text="Chats", font=('Segoe UI', 20, 'bold'),
                        fg=COLORS['text'], bg=COLORS['bg'])
        title.pack(side=tk.LEFT)
        
        toolbar = tk.Frame(header, bg=COLORS['bg'])
        toolbar.pack(side=tk.RIGHT)
        
        ModernButton(toolbar, text="+ New", command=self._new_chat, style='secondary', width=8).pack(side=tk.LEFT, padx=2)
        ModernButton(toolbar, text="Refresh", command=self._refresh, style='secondary', width=8).pack(side=tk.LEFT, padx=2)
        ModernButton(toolbar, text="Logout", command=self._logout, style='secondary', width=8).pack(side=tk.LEFT, padx=2)
        
        self.status_bar = StatusBar(self)
        
        self.scroll_frame = ScrollableFrame(self)
        self.scroll_frame.pack(fill=tk.BOTH, expand=True, padx=10)
        
        self.conv_container = self.scroll_frame.scrollable_frame
    
    def _load_conversations(self):
        local_convs = self.app.db.get_conversations()
        
        has_broadcast = any(c['conversation_id'] == 'broadcast' for c in local_convs)
        if not has_broadcast:
            broadcast = {
                'conversation_id': 'broadcast',
                'type': 'group',
                'title': 'Broadcast',
                'is_broadcast': 1,
                'last_message_ts': 0,
                'unread_count': 0
            }
            self.app.db.insert_conversation(broadcast)
            local_convs.insert(0, broadcast)
        
        self.conversations = local_convs
        self._update_list()
        
        if not hasattr(self, '_initial_sync_done'):
            self._initial_sync_done = True
            self._sync_conversations()
    
    def _sync_conversations(self):
        def do_sync():
            try:
                response = self.app.client.list_chats()
                if response.get('success'):
                    server_convs = response.get('conversations', [])
                    for conv in server_convs:
                        conv['unread_count'] = 0
                        self.app.db.insert_conversation(conv)
                    self.after(0, self._update_list_only)
                
                sync_response = self.app.client.sync(full_sync=True)
                if sync_response.get('success'):
                    messages = sync_response.get('messages', [])
                    print(f"[SYNC] Synced {len(messages)} messages from server")
                    for msg in messages:
                        if 'sender_username' not in msg or not msg['sender_username']:
                            msg['sender_username'] = 'Unknown'
                        msg['client_msg_id'] = msg.get('client_msg_id', msg.get('message_id'))
                        self.app.db.insert_message(msg)
                        self.app.db.update_conversation_timestamp(msg['conversation_id'], msg['ts'])
                    
                    self.after(0, self._update_list_only)
            except Exception as e:
                print(f"Sync error: {e}")
        
        threading.Thread(target=do_sync, daemon=True).start()
    
    def _update_list_only(self):
        self.conversations = self.app.db.get_conversations()
        
        for widget in self.conv_container.winfo_children():
            widget.destroy()
        
        for conv in self.conversations:
            item = ConversationItem(self.conv_container, conv, self._open_chat)
            item.pack(fill=tk.X, pady=2)
    
    def _update_list(self):
        for widget in self.conv_container.winfo_children():
            widget.destroy()
        
        for conv in self.conversations:
            item = ConversationItem(self.conv_container, conv, self._open_chat)
            item.pack(fill=tk.X, pady=2)
    
    def _refresh(self):
        self._initial_sync_done = False
        self._load_conversations()
    
    def _new_chat(self):
        username = simpledialog.askstring("New Chat", "Enter username:", parent=self.winfo_toplevel())
        if not username:
            return
        
        def do_start():
            try:
                check = self.app.client.user_exists(username)
                if not check.get('success') or not check.get('exists'):
                    self.after(0, lambda: messagebox.showerror("Error", "User not found"))
                    return
                
                response = self.app.client.start_direct(username)
                if response.get('success'):
                    conv = {
                        'conversation_id': response['conversation_id'],
                        'type': 'direct',
                        'title': username,
                        'is_broadcast': 0,
                        'last_message_ts': 0,
                        'unread_count': 0
                    }
                    self.app.db.insert_conversation(conv)
                    self.after(0, self._load_conversations)
                    self.after(0, lambda: self.app.show_chat(conv))
                else:
                    error = response.get('error', 'Failed to start chat')
                    self.after(0, lambda: messagebox.showerror("Error", error))
            except Exception as e:
                self.after(0, lambda: messagebox.showerror("Error", str(e)))
        
        threading.Thread(target=do_start, daemon=True).start()
    
    def _open_chat(self, conv):
        self.app.show_chat(conv)
    
    def _logout(self):
        if messagebox.askyesno("Logout", "Are you sure you want to logout?"):
            self.app._saved_creds = None
            self.app.db.clear_credentials()
            self.app.client.disconnect()
            self.app.show_login()
    
    def update_connection_status(self, connected: bool):
        self.status_bar.set_status(connected)


class ChatScreen(tk.Frame):
    """Modern individual chat screen with real-time updates"""
    
    def __init__(self, parent, app, conversation: Dict):
        super().__init__(parent, bg=COLORS['bg'])
        self.app = app
        self.conversation = conversation
        self.messages = []
        self._displayed_msg_ids = set()  # Track displayed messages to prevent duplicates
        self._create_widgets()
        self._load_messages()
    
    def _create_widgets(self):
        header = tk.Frame(self, bg=COLORS['bg'], height=70)
        header.pack(fill=tk.X, padx=20, pady=(15, 10))
        header.pack_propagate(False)
        
        back_btn = IconButton(header, text="←", command=self._go_back, bg=COLORS['bg'])
        back_btn.config(font=('Segoe UI', 20))
        back_btn.pack(side=tk.LEFT, padx=(0, 15))
        
        title = self.conversation.get('title', 'Chat')
        if self.conversation.get('is_broadcast'):
            title = "📢 Broadcast"
        else:
            title = f"👤 {title}"
        
        title_label = tk.Label(header, text=title, font=('Segoe UI', 16, 'bold'),
                              fg=COLORS['text'], bg=COLORS['bg'])
        title_label.pack(side=tk.LEFT)
        
        self.messages_frame = ScrollableFrame(self)
        self.messages_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        self.messages_container = self.messages_frame.scrollable_frame
        
        input_frame = tk.Frame(self, bg=COLORS['bg'], height=70)
        input_frame.pack(fill=tk.X, padx=20, pady=15)
        input_frame.pack_propagate(False)
        
        self.message_entry = ModernEntry(input_frame, placeholder="Type a message...")
        self.message_entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10), ipady=10)
        self.message_entry.bind('<Return>', lambda e: self._send_message())
        
        ModernButton(input_frame, text="Send", command=self._send_message, width=10).pack(side=tk.RIGHT)
    
    def _load_messages(self):
        self.messages = self.app.db.get_messages(self.conversation['conversation_id'])
        self._displayed_msg_ids.clear()
        self._display_messages()
    
    def _display_messages(self):
        # Reload from DB to get updated statuses
        self.messages = self.app.db.get_messages(self.conversation['conversation_id'])
        
        for widget in self.messages_container.winfo_children():
            widget.destroy()
        
        self._displayed_msg_ids.clear()
        
        for msg in self.messages:
            msg_id = msg.get('client_msg_id') or msg.get('message_id') or f"{msg['ts']}"
            if msg_id in self._displayed_msg_ids:
                continue
            self._displayed_msg_ids.add(msg_id)
            
            is_me = msg.get('sender_username') == self.app.client.username
            bubble = MessageBubble(self.messages_container, msg, is_me)
            bubble.pack(fill=tk.X, pady=3)
        
        self.after(100, self.messages_frame.scroll_to_bottom)
    
    def _send_message(self):
        text = self.message_entry.get_value()
        if not text:
            return
        
        self.message_entry.delete(0, tk.END)
        
        client_msg_id = str(uuid.uuid4())
        ts = int(time.time() * 1000)
        
        message = {
            'client_msg_id': client_msg_id,
            'conversation_id': self.conversation['conversation_id'],
            'sender_id': self.app.client.user_id,
            'sender_username': self.app.client.username,
            'text': text,
            'ts': ts,
            'status': 'pending'
        }
        
        # Add to local DB and display
        self.app.db.insert_message(message)
        self.app.db.update_conversation_timestamp(self.conversation['conversation_id'], ts)
        self.messages.append(message)
        self._display_messages()
        
        def do_send():
            try:
                if not self.app.client.connected:
                    print("[WARN] Offline - message queued to outbox")
                    self._queue_to_outbox(client_msg_id, text)
                    return
                
                if self.conversation.get('is_broadcast'):
                    response = self.app.client.send_group('broadcast', text, client_msg_id)
                else:
                    to_username = self.conversation.get('title')
                    response = self.app.client.send_direct(to_username, text, client_msg_id)
                
                if response.get('success'):
                    message['message_id'] = response.get('message_id')
                    message['status'] = 'sent'
                    self.app.db.update_message_status(client_msg_id, 'sent')
                    self.after(0, self._display_messages)
                else:
                    print(f"[WARN] Send failed: {response.get('error')} - queuing to outbox")
                    self._queue_to_outbox(client_msg_id, text)
            except Exception as e:
                print(f"Send error: {e} - queuing to outbox")
                self._queue_to_outbox(client_msg_id, text)
        
        threading.Thread(target=do_send, daemon=True).start()
    
    def _queue_to_outbox(self, client_msg_id: str, text: str):
        """Queue message to outbox for later sending"""
        outbox_msg = {
            'client_msg_id': client_msg_id,
            'conversation_id': self.conversation['conversation_id'],
            'to_username': self.conversation.get('title') if not self.conversation.get('is_broadcast') else None,
            'group_id': 'broadcast' if self.conversation.get('is_broadcast') else None,
            'text': text
        }
        self.app.db.add_to_outbox(outbox_msg)
    
    def _go_back(self):
        self.app.show_chat_list()
    
    def add_message(self, message: Dict):
        """Add new message from server (real-time)"""
        msg_id = message.get('client_msg_id') or message.get('message_id')
        if msg_id and msg_id in self._displayed_msg_ids:
            return  # Skip duplicate
        
        self.messages.append(message)
        self.after(0, self._display_messages)
