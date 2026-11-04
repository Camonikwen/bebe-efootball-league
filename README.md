# Bebe League

eFootball ranked ladder for a community.

Players queue, get paired by rating, play a Friend Match in eFootball, upload the scoreboard screenshot, and the opponent confirms. Rating and division update automatically. Admins handle complaints.

## What it does

- Register / login with X handle + 4-digit PIN
- Queue button (“I’m online”)
- Auto pair: same platform first, then closest rating
- Higher-rated player creates the Friend Match room and posts the room number
- Result + screenshot upload
- Opponent confirm, or complaint to admin
- Elo rating (start 1200) and Div 10–Div 1
- Admin desk: queue, live matches, screenshots, forfeits, void, bans

It does **not** read the score from Konami. The match is still played in eFootball.

## Run on your computer

```bash
cd bebe-league
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open:

- Players: http://127.0.0.1:5050
- Admin: http://127.0.0.1:5050/admin
- Default admin PIN: `246810`

Change the PIN before a real season:

```bash
export BEBE_ADMIN_PIN="your-new-pin"
export BEBE_SECRET="long-random-string"
python app.py
```

## Let players join from their phones

The app must be on one machine that everyone can reach.

Quick test from other phones on your Wi-Fi: open `http://YOUR-LAN-IP:5050`.

For a public season use any of:

- Railway / Render / Fly.io with this folder
- A cheap VPS
- Cloudflare Tunnel in front of `python app.py`

Uploads and the SQLite file (`data/league.db`) must stay on the same server.

## Ranked hours (recommended)

Do not leave queue open 24 hours with 8 people. Open a window, for example:

Fri–Sun, 8:00pm–10:30pm WAT

Post the link on X when the window starts.

## Match rules the app expects

1. After pairing, join within 10 minutes.
2. First 3 minutes / before first goal: remake if connection is bad.
3. Winner uploads the full-time scoreboard.
4. Opponent confirms within 15 minutes or files a complaint.
5. Two no-shows: admin forfeit 0–3.

## Division map

| Rating | Division |
|---|---|
| 1800+ | Div 1 |
| 1700–1799 | Div 2 |
| 1600–1699 | Div 3 |
| 1500–1599 | Div 4 |
| 1400–1499 | Div 5 |
| 1300–1399 | Div 6 |
| 1200–1299 | Div 7 |
| 1100–1199 | Div 8 |
| 1000–1099 | Div 9 |
| below 1000 | Div 10 |

New players start at 1200 (Div 7). Equal players move about ±20 per match.
