# 💬 Secure Chat App with TLS Networking

A real-time, multi-client chat application built from scratch in Python — featuring TLS encryption, user authentication, direct messaging, group broadcasts, and message persistence.

---

## What's this about?

This is a full client-server chat system built entirely using Python's standard networking libraries. The focus was on the networking layer — how clients connect to a server, how messages are routed securely, and how multiple users can chat simultaneously without stepping on each other.

Everything runs over TLS (the same encryption standard used by HTTPS), so messages are encrypted in transit.

---

## Features

- 🔒 **TLS-encrypted connections** — all traffic is encrypted using TLS 1.2+
- 👤 **User accounts** — sign up, log in, and log out
- 💬 **Direct messaging** — private 1-on-1 conversations
- 📢 **Group / broadcast messaging** — send to all connected users at once
- 🔄 **Message sync** — reconnect and pull missed messages
- 📱 **Multi-device sessions** — same account active on multiple sessions
- 🗄️ **Persistent storage** — messages saved in a local SQLite database
- ⚡ **Live push delivery** — online recipients get messages instantly

---

## Project Structure
├── server.py              # Main server: TLS, connections, message routing

├── client.py              # Client logic: connects to server, sends/receives

├── main.py                # Entry point for the client app

├── screens.py             # UI screens (login, chat list, conversation view)

├── ui_components.py       # Reusable UI building blocks

├── database.py            # Client-side local database (SQLite)

├── server_database.py     # Server-side database (users, messages, conversations)

└── generate_certs.py      # Script to generate self-signed TLS certificates

---

## Getting Started

### 1. Generate TLS certificates

```bash
python generate_certs.py
```

This creates `cert.pem` and `key.pem` for local use.

### 2. Start the server

```bash
python server.py --host 0.0.0.0 --port 8443 --cert cert.pem --key key.pem
```

### 3. Run the client

```bash
python main.py
```

---

## Requirements

```bash
pip install cryptography
```

Everything else uses Python's built-in libraries: `socket`, `ssl`, `threading`, `sqlite3`, `json`, `uuid`.

---

## How it works

The server and client communicate using **NDJSON** (newline-delimited JSON) — every message is a JSON object sent over the encrypted socket, terminated by a newline.
