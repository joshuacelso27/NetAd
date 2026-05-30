# WatchmeWhip Network Monitoring System

Web-based network monitoring dashboard for a CCTV/router/switch setup. The Flask backend stores users, admin activity logs, discovered devices, and device events in PostgreSQL. A separate `agent.py` runs inside the physical LAN and reports router/switch/CCTV device status to the website.

## Features

- Secure admin login with hashed passwords, server-side sessions, lockout after repeated failed attempts, and role checks.
- PostgreSQL database models for users, admin activity logs, network devices, and device logs.
- Live CCTV panel protected by login session. Configure `CCTV_STREAM_URL` with the camera MJPEG/HTTP stream URL.
- Separate LAN agent that scans a subnet for common router/switch/CCTV services and posts telemetry to `/api/agent/ingest`.
- Dashboard tables for connected device inventory, device logs, admin login/logout/action logs, IP addresses, and timestamps.
- Cloud-ready Flask deployment through `Procfile` and `gunicorn`.

## Physical Network Diagram

```text
Internet/Cloud Hosting
        |
        | public URL
        v
Flask Web App + PostgreSQL
        ^
        | HTTPS agent reports with X-Agent-Token
        |
LAN Monitoring Laptop/PC running agent.py
        |
        v
Router/Switch 192.168.1.1
   |---------- CCTV Camera 192.168.1.50
   |---------- Admin PC
   |---------- Other LAN devices
```

## Environment Variables

Copy `.env.example` and set these values in your local shell or cloud host:

- `SECRET_KEY`: long random Flask session secret.
- `DATABASE_URL`: Neon/Supabase/Railway PostgreSQL URL. Use `sslmode=require` for Neon/Supabase.
- `ADMIN_EMAIL` and `ADMIN_PASSWORD`: initial admin account. Password is stored as a hash.
- `AGENT_TOKEN`: shared secret used by `agent.py` to submit device telemetry.
- `CCTV_STREAM_URL`: camera stream URL, for example `http://192.168.1.50:8080/video`.
- `MONITOR_SUBNET`: LAN subnet scanned by the agent, for example `192.168.1.0/24`.
- `ROUTER_IP`: router IP used to classify the gateway device.
- `SERVER_URL`: app URL used by the agent, for example `https://your-app.onrender.com`.

## Local Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:SECRET_KEY="replace-with-random-secret"
$env:DATABASE_URL="postgresql://postgres:group5@localhost:5432/watchmewhip"
$env:ADMIN_EMAIL="admin@example.com"
$env:ADMIN_PASSWORD="Use-A-Strong-Password-123"
$env:AGENT_TOKEN="replace-with-random-agent-token"
$env:CCTV_STREAM_URL="http://192.168.1.50:8080/video"

flask --app app:create_app create-admin
python app.py
```

Open `http://127.0.0.1:5000`, then log in with `ADMIN_EMAIL` and `ADMIN_PASSWORD`.

## Running the LAN Agent

Run this on a laptop/PC connected to the same router/switch as the CCTV camera:

```powershell
$env:SERVER_URL="http://127.0.0.1:5000"
$env:AGENT_TOKEN="replace-with-random-agent-token"
$env:MONITOR_SUBNET="192.168.1.0/24"
$env:ROUTER_IP="192.168.1.1"
python agent.py --once
```

For continuous monitoring:

```powershell
python agent.py --interval 60
```

## Railway Deployment

1. Push this folder to GitHub.
2. In Railway, create a new project from the GitHub repository.
3. Add a Railway PostgreSQL database service to the same project.
4. In the web service variables, set:

```text
SECRET_KEY=replace-with-a-long-random-secret
ADMIN_EMAIL=admin@example.com
ADMIN_PASSWORD=replace-with-a-strong-password
AGENT_TOKEN=replace-with-a-long-random-agent-token
CCTV_STREAM_URL=http://your-camera-lan-ip:port/video
SESSION_MINUTES=30
```

5. Railway should provide `DATABASE_URL` automatically when the PostgreSQL service is connected. If it does not, copy the PostgreSQL connection URL into `DATABASE_URL`.
6. Deploy the web service. `railway.json` and `Procfile` both use `gunicorn app:app`.
7. Run the admin creation command once from the Railway service shell if the account was not auto-created on startup:

```bash
flask --app app:create_app create-admin
```

8. Keep `agent.py` running inside the school/demo LAN so the Railway dashboard receives actual network device data.

Example LAN agent command for Railway:

```powershell
$env:SERVER_URL="https://your-railway-app.up.railway.app"
$env:AGENT_TOKEN="same-value-as-railway-agent-token"
$env:MONITOR_SUBNET="192.168.1.0/24"
$env:ROUTER_IP="192.168.1.1"
python agent.py --interval 60
```

## Demo Checklist

- CCTV camera is connected to the router/switch and has a static/reserved IP address.
- Camera stream opens from the admin PC using `CCTV_STREAM_URL`.
- Admin login works and failed login attempts appear in Admin Logs.
- `agent.py` reports router/switch/CCTV devices to the dashboard.
- Device Logs show refresh/discovery events with IP addresses and timestamps.
- README, `.gitignore`, `requirements.txt`, `Procfile`, screenshots, and network diagram are committed to GitHub.

## Security Notes

- Do not commit `.env` or real passwords.
- Use a strong `SECRET_KEY`, strong `ADMIN_PASSWORD`, and long random `AGENT_TOKEN`.
- Keep camera admin credentials changed from factory defaults.
- Prefer private/VPN access for CCTV streams. If public access is required for a demo, restrict by firewall or camera ACL.
- PostgreSQL should require SSL in cloud deployment.
