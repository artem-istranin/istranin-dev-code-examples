"""Seed a fresh Rocket.Chat with a small distributed team and some message history, through the REST API.

    python3 benchmarks/feature-build/seed.py [http://localhost:3000]

Everyone's password is "password". Run it once against a fresh database; existing users and channels are reused.
"""

import json
import sys
import urllib.error
import urllib.request

URL = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000").rstrip("/")
PASSWORD = "password"

USERS = {  # username: (name, where they work from)
    "maria": ("Maria Schmidt", "Berlin"),
    "kenji": ("Kenji Tanaka", "Tokyo"),
    "sofia": ("Sofia Alvarez", "Mexico City"),
    "liam": ("Liam O'Brien", "Dublin"),
    "priya": ("Priya Nair", "Bangalore"),
}

CHANNELS = {  # name: (topic, members)
    "engineering": ("Backend, frontend and infra", ["maria", "kenji", "sofia", "liam", "priya"]),
    "releases": ("Release announcements, read by the whole company", ["maria", "kenji", "sofia", "liam", "priya"]),
    "design": ("Design reviews and UI feedback", ["sofia", "maria", "priya"]),
    "random": ("Everything else", ["maria", "kenji", "sofia", "liam", "priya"]),
}

# (channel, author, text, replies as [(author, text)], reactions as [(user, emoji)])
CONVERSATION = [
    ("general", "admin", "Welcome to the team workspace! Introduce yourself in #random.", [], [("maria", ":wave:")]),
    ("engineering", "maria", "Morning from Berlin! Standup notes are in the doc, I'll be in reviews until noon.", [],
     [("liam", ":coffee:")]),
    ("engineering", "kenji", "Heads-up: the payments migration ran overnight here in Tokyo. All green, details in thread.",
     [("kenji", "Took 42 minutes, no locks on the orders table."),
      ("maria", "Great work. Can you post a summary in #releases when Berlin wakes up tomorrow?"),
      ("kenji", "Will do, but it'll be 3am for me then. I'll try to remember to post it before I log off.")],
     [("maria", ":rocket:"), ("priya", ":tada:")]),
    ("engineering", "priya", "PR for the rate-limit fix is up, would love a review from someone in a US time zone.", [], []),
    ("engineering", "sofia", "On it after lunch, Mexico City time.", [], [("priya", ":pray:")]),
    ("engineering", "liam", "Reminder: staging is frozen from Thursday 18:00 Dublin time for the release.", [], []),
    ("releases", "maria", "**Release 4.12 is out** :rocket:\n- faster search\n- new notification settings\n"
     "- 31 bug fixes\nThanks everyone!", [("liam", "Smooth rollout, zero rollbacks.")],
     [("kenji", ":tada:"), ("sofia", ":tada:"), ("priya", ":heart:")]),
    ("releases", "liam", "Release 4.13 planned for next Tuesday 09:00 CET. I'll post the notes at that time.", [], []),
    ("design", "sofia", "New composer mockups are ready, feedback welcome before Friday.",
     [("maria", "Love the cleaner toolbar."), ("priya", "Could the send button get a small menu for extra options?")],
     [("maria", ":star_struck:")]),
    ("random", "priya", "Hi all, Priya from Bangalore :wave: usually online when Europe has lunch.", [],
     [("maria", ":wave:"), ("kenji", ":wave:")]),
    ("random", "kenji", "Sorry for the late-night pings, Tokyo hours. Feel free to answer in your morning!", [],
     [("liam", ":joy:")]),
    ("random", "liam", "Anyone else writing messages at night and then waiting until morning to press send? :sweat_smile:",
     [("sofia", "Every day. I keep drafts open in a text file."), ("maria", "Same, so I don't wake people up.")],
     [("priya", ":100:")]),
]

DIRECT = [  # (from, to, text)
    ("maria", "kenji", "Thanks for staying late for the migration. Please don't answer this until your morning!"),
    ("kenji", "maria", "No worries :) Will send the summary when you are online."),
    ("sofia", "priya", "Reviewed your PR, two small comments. Looks good otherwise!"),
]


def call(method: str, path: str, body: dict | None = None, auth: dict | None = None) -> dict:
    req = urllib.request.Request(f"{URL}/api/v1/{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(auth or {})})
    try:
        with urllib.request.urlopen(req) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"success": False, "error": e.read().decode()[:200]}


def login(user: str) -> dict:
    data = call("POST", "login", {"user": user, "password": PASSWORD})["data"]
    return {"X-User-Id": data["userId"], "X-Auth-Token": data["authToken"]}


def main():
    admin = login("admin")
    call("POST", "settings/API_Enable_Rate_Limiter", {"value": False}, admin)
    call("POST", "settings/Accounts_TwoFactorAuthentication_Enabled", {"value": False}, admin)
    # The dev setup serves the app on another port than Meteor's; confirm it so no "Unique ID change" dialog shows.
    call("POST", "fingerprint", {"setDeploymentAs": "updated-configuration"}, admin)

    for username, (name, city) in USERS.items():
        call("POST", "users.create", {"username": username, "name": name, "email": f"{username}@example.com",
                                      "password": PASSWORD, "verified": True, "bio": f"Works from {city}",
                                      "joinDefaultChannels": True}, admin)
    auth = {"admin": admin, **{u: login(u) for u in USERS}}

    rooms = {"general": call("GET", "rooms.info?roomName=general", auth=admin)["room"]["_id"]}
    for name, (topic, members) in CHANNELS.items():
        r = call("POST", "channels.create", {"name": name, "members": members}, admin)
        rid = r["channel"]["_id"] if r.get("success") else call("GET", f"rooms.info?roomName={name}", auth=admin)["room"]["_id"]
        call("POST", "channels.setTopic", {"roomId": rid, "topic": topic}, admin)
        rooms[name] = rid

    for channel, author, text, replies, reactions in CONVERSATION:
        msg = call("POST", "chat.sendMessage", {"message": {"rid": rooms[channel], "msg": text}}, auth[author])["message"]
        for who, reply in replies:
            call("POST", "chat.sendMessage", {"message": {"rid": rooms[channel], "msg": reply, "tmid": msg["_id"]}}, auth[who])
        for who, emoji in reactions:
            call("POST", "chat.react", {"messageId": msg["_id"], "emoji": emoji}, auth[who])

    for sender, to, text in DIRECT:
        rid = call("POST", "im.create", {"username": to}, auth[sender])["room"]["_id"]
        call("POST", "chat.sendMessage", {"message": {"rid": rid, "msg": text}}, auth[sender])

    count = sum(call("GET", f"channels.history?roomId={rid}&count=100", auth=admin).get("messages", []).__len__()
                for rid in rooms.values())
    print(f"seeded {len(USERS)} users, {len(rooms)} channels, {count} channel messages (threads included), "
          f"{len(DIRECT)} direct messages")


if __name__ == "__main__":
    main()
