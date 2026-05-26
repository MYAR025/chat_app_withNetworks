"""
UI Components Module - Reusable modern UI widgets
"""

import tkinter as tk
from tkinter import ttk
from datetime import datetime


COLORS = {
    'primary': '#7c3aed',
    'primary_hover': '#6d28d9',
    'secondary': '#f3f4f6',
    'text': '#111827',
    'text_secondary': '#6b7280',
    'border': '#e5e7eb',
    'success': '#10b981',
    'warning': '#f59e0b',
    'danger': '#ef4444',
    'bg': '#ffffff',
    'bg_secondary': '#f9fafb',
    'bg_hover': '#f3f4f6',
    'me_bubble': '#7c3aed',
    'me_text': '#ffffff',
    'other_bubble': '#f3f4f6',
    'other_text': '#111827',
    'accent': '#ec4899',
    'broadcast': '#3b82f6',
    'check_gray': '#9ca3af',
    'check_blue': '#3b82f6'
}


class ModernButton(tk.Button):
    def __init__(self, parent, text="", command=None, style='primary', **kwargs):
        bg_color = COLORS['primary'] if style == 'primary' else COLORS['secondary']
        fg_color = '#ffffff' if style == 'primary' else COLORS['text']
        hover_color = COLORS['primary_hover'] if style == 'primary' else COLORS['border']
        
        super().__init__(
            parent, text=text, command=command, bg=bg_color, fg=fg_color,
            activebackground=hover_color, activeforeground=fg_color,
            relief=tk.FLAT, borderwidth=0, padx=20, pady=10,
            font=('Segoe UI', 10, 'bold'), cursor='hand2', **kwargs
        )
        
        self.default_bg = bg_color
        self.hover_bg = hover_color
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
    
    def _on_enter(self, e):
        self['background'] = self.hover_bg
    
    def _on_leave(self, e):
        self['background'] = self.default_bg


class ModernEntry(tk.Entry):
    def __init__(self, parent, placeholder="", **kwargs):
        super().__init__(
            parent, relief=tk.FLAT, borderwidth=1, highlightthickness=2,
            highlightbackground=COLORS['border'], highlightcolor=COLORS['primary'],
            font=('Segoe UI', 10), **kwargs
        )
        
        self.placeholder = placeholder
        self.placeholder_color = COLORS['text_secondary']
        self.default_color = COLORS['text']
        
        if placeholder:
            self.insert(0, placeholder)
            self['fg'] = self.placeholder_color
            self.bind('<FocusIn>', self._on_focus_in)
            self.bind('<FocusOut>', self._on_focus_out)
    
    def _on_focus_in(self, e):
        if self.get() == self.placeholder:
            self.delete(0, tk.END)
            self['fg'] = self.default_color
    
    def _on_focus_out(self, e):
        if not self.get():
            self.insert(0, self.placeholder)
            self['fg'] = self.placeholder_color
    
    def get_value(self):
        value = self.get()
        return '' if value == self.placeholder else value


class MessageBubble(tk.Frame):
    """Message bubble with check marks for status"""
    
    def __init__(self, parent, message: dict, is_me: bool):
        super().__init__(parent, bg=COLORS['bg'])
        
        side = tk.RIGHT if is_me else tk.LEFT
        bubble_bg = COLORS['me_bubble'] if is_me else COLORS['other_bubble']
        text_color = COLORS['me_text'] if is_me else COLORS['other_text']
        
        bubble_frame = tk.Frame(self, bg=bubble_bg, padx=12, pady=8)
        bubble_frame.pack(side=side, padx=10, pady=2)
        
        text = message.get('text', '')
        sender = message.get('sender_username', '')
        
        if not is_me and sender:
            sender_label = tk.Label(
                bubble_frame, text=sender, font=('Segoe UI', 8, 'bold'),
                fg=COLORS['primary'], bg=bubble_bg, anchor=tk.W
            )
            sender_label.pack(anchor=tk.W)
        
        msg_label = tk.Label(
            bubble_frame, text=text, font=('Segoe UI', 10),
            fg=text_color, bg=bubble_bg, wraplength=300,
            justify=tk.LEFT, anchor=tk.W
        )
        msg_label.pack(anchor=tk.W)
        
        # Bottom row: timestamp and status
        bottom_frame = tk.Frame(bubble_frame, bg=bubble_bg)
        bottom_frame.pack(anchor=tk.E if is_me else tk.W, fill=tk.X)
        
        ts = message.get('ts', 0)
        dt = datetime.fromtimestamp(ts / 1000)
        time_str = dt.strftime('%H:%M')
        
        time_label = tk.Label(
            bottom_frame, text=time_str, font=('Segoe UI', 7),
            fg=text_color if is_me else COLORS['text_secondary'], bg=bubble_bg
        )
        time_label.pack(side=tk.LEFT)
        
        # Add check marks for sender's messages
        if is_me:
            status = message.get('status', 'sent')
            check_text, check_color = self._get_check_marks(status)
            
            check_label = tk.Label(
                bottom_frame, text=check_text, font=('Segoe UI', 8),
                fg=check_color, bg=bubble_bg
            )
            check_label.pack(side=tk.LEFT, padx=(4, 0))
    
    def _get_check_marks(self, status):
        """Return check mark symbol and color based on status"""
        if status == 'pending':
            return '⏳', COLORS['me_text']  # Hourglass for pending
        else:
            return '✓', COLORS['me_text']  # Single check for sent


class ConversationItem(tk.Frame):
    """Conversation list item with unread indicator"""
    
    def __init__(self, parent, conversation: dict, on_click=None):
        super().__init__(parent, bg=COLORS['bg'], highlightthickness=0, cursor='hand2')
        
        self.conversation = conversation
        self.on_click = on_click
        
        container = tk.Frame(self, bg=COLORS['bg'])
        container.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)
        
        left_frame = tk.Frame(container, bg=COLORS['bg'])
        left_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        is_broadcast = conversation.get('is_broadcast')
        icon_bg = COLORS['broadcast'] if is_broadcast else COLORS['accent']
        icon_text = "B" if is_broadcast else "U"
        
        icon_circle = tk.Frame(left_frame, bg=icon_bg, width=40, height=40)
        icon_circle.pack(side=tk.LEFT, padx=(0, 12))
        icon_circle.pack_propagate(False)
        
        icon_label = tk.Label(
            icon_circle, text=icon_text, font=('Segoe UI', 16, 'bold'),
            bg=icon_bg, fg='#ffffff'
        )
        icon_label.place(relx=0.5, rely=0.5, anchor=tk.CENTER)
        
        text_frame = tk.Frame(left_frame, bg=COLORS['bg'])
        text_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        title = conversation.get('title', 'Chat')
        if is_broadcast:
            title = "Broadcast"
        
        title_label = tk.Label(
            text_frame, text=title, font=('Segoe UI', 11, 'bold'),
            fg=COLORS['text'], bg=COLORS['bg'], anchor=tk.W
        )
        title_label.pack(anchor=tk.W, pady=(2, 0))
        
        subtitle = "Tap to open chat"
        subtitle_label = tk.Label(
            text_frame, text=subtitle, font=('Segoe UI', 9),
            fg=COLORS['text_secondary'], bg=COLORS['bg'], anchor=tk.W
        )
        subtitle_label.pack(anchor=tk.W, pady=(0, 2))
        
        right_frame = tk.Frame(container, bg=COLORS['bg'])
        right_frame.pack(side=tk.RIGHT)
        
        # Unread indicator (dot)
        unread_count = conversation.get('unread_count', 0)
        if unread_count and unread_count > 0:
            unread_dot = tk.Frame(right_frame, bg=COLORS['primary'], width=12, height=12)
            unread_dot.pack(anchor=tk.E, pady=(0, 5))
            unread_dot.pack_propagate(False)
            
            # Make it round-ish by using a label with circular appearance
            dot_label = tk.Label(
                unread_dot, text="●", font=('Segoe UI', 10),
                bg=COLORS['bg'], fg=COLORS['primary']
            )
            # Alternative: just show a colored frame
            unread_dot.configure(bg=COLORS['primary'])
        
        last_ts = conversation.get('last_message_ts', 0)
        if last_ts:
            dt = datetime.fromtimestamp(last_ts / 1000)
            time_str = dt.strftime('%H:%M')
            
            time_label = tk.Label(
                right_frame, text=time_str, font=('Segoe UI', 9),
                fg=COLORS['text_secondary'], bg=COLORS['bg']
            )
            time_label.pack(anchor=tk.E, pady=(4, 0))
        
        border = tk.Frame(self, bg=COLORS['border'], height=1)
        border.pack(side=tk.BOTTOM, fill=tk.X)
        
        if on_click:
            self._bind_click_recursive(self, lambda e: on_click(conversation))
        
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
    
    def _bind_click_recursive(self, widget, handler):
        widget.bind('<Button-1>', handler)
        for child in widget.winfo_children():
            self._bind_click_recursive(child, handler)
    
    def _on_enter(self, e):
        self['bg'] = COLORS['bg_hover']
        self._set_bg_recursive(self, COLORS['bg_hover'])
    
    def _on_leave(self, e):
        self['bg'] = COLORS['bg']
        self._set_bg_recursive(self, COLORS['bg'])
    
    def _set_bg_recursive(self, widget, color):
        try:
            if widget.winfo_class() == 'Frame' and widget['bg'] in [COLORS['broadcast'], COLORS['accent'], COLORS['border'], COLORS['primary']]:
                return
            widget['bg'] = color
        except:
            pass
        for child in widget.winfo_children():
            self._set_bg_recursive(child, color)


class StatusBar(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=COLORS['warning'], height=35)
        self.pack_propagate(False)
        
        self.label = tk.Label(
            self, text="⚠ Disconnected - Reconnecting...",
            font=('Segoe UI', 10), fg='#ffffff', bg=COLORS['warning']
        )
        self.label.pack(pady=8)
    
    def set_status(self, connected: bool):
        if connected:
            self.pack_forget()
        else:
            self.pack(fill=tk.X, after=self.master.winfo_children()[0] if self.master.winfo_children() else None)


class IconButton(tk.Label):
    def __init__(self, parent, text="", command=None, **kwargs):
        super().__init__(parent, text=text, font=('Segoe UI', 14), cursor='hand2', **kwargs)
        
        if command:
            self.bind('<Button-1>', lambda e: command())
        
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
    
    def _on_enter(self, e):
        self['bg'] = COLORS['bg_secondary']
    
    def _on_leave(self, e):
        self['bg'] = COLORS['bg']


class ScrollableFrame(tk.Frame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)
        
        self.canvas = tk.Canvas(self, bg=COLORS['bg'], highlightthickness=0)
        scrollbar = tk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.scrollable_frame = tk.Frame(self.canvas, bg=COLORS['bg'])
        
        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        
        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", self._on_mousewheel)
        self.canvas.bind_all("<Button-5>", self._on_mousewheel)
    
    def _on_mousewheel(self, event):
        if event.num == 5 or event.delta == -120:
            self.canvas.yview_scroll(1, "units")
        if event.num == 4 or event.delta == 120:
            self.canvas.yview_scroll(-1, "units")
    
    def scroll_to_bottom(self):
        self.canvas.update_idletasks()
        self.canvas.yview_moveto(1.0)
