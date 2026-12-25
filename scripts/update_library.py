"""Fetch a Steam library and write library.json for the web page.

Runs inside GitHub Actions. Needs two environment variables:
  STEAM_API_KEY  the key, from the repository secret of the same name
  STEAM_ID       the 17-digit account ID
Optional:
  HIDE_APPIDS    app IDs to leave out of the public file, separated by commas

If anything goes wrong it keeps the last good library.json. It never prints the key.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("STEAM_API_BASE", "https://api.steampowered.com")
STORE = os.environ.get("STEAM_STORE_BASE", "https://store.steampowered.com")
OUT = "library.json"
BATCH = 50
REFRESH_DAYS = 30       # look up a game's tags again after this long
FALLBACK_LIMIT = 200    # the slower store lookup allows roughly 200 requests per 5 minutes
FALLBACK_WAIT = float(os.environ.get("FALLBACK_WAIT", "1.6"))

# Steam's category numbers, turned into ways to play
WAYS = {
    2: "solo",
    9: "coop", 38: "coop", 48: "coop", 39: "coop",
    24: "local", 37: "local",
    49: "versus", 36: "versus", 47: "versus",
    28: "pad", 18: "pad",
}
WAYS_EXTRA = {39: "local", 37: "versus"}
KEEP_TYPES = {0, 2}     # games and mods; drops demos, software, soundtracks and so on


def warn(text):
    print(f"::warning::{text}")


def get(url, params=None, tries=3):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "roll-for-game"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=30) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise RuntimeError(f"Steam said no (HTTP {error.code})") from None
            problem = f"HTTP {error.code}"
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            problem = type(error).__name__
        if attempt < tries - 1:
            time.sleep(5 * (attempt + 1) if "STEAM_API_BASE" not in os.environ else 0)
    raise RuntimeError(f"Steam didn't answer properly ({problem})")


def owned_games(key, steam_id):
    reply = get(f"{API}/IPlayerService/GetOwnedGames/v1/", {
        "key": key, "steamid": steam_id, "include_appinfo": "true",
        "include_played_free_games": "true", "skip_unvetted_apps": "false", "format": "json",
    })
    return reply.get("response", {}).get("games", [])


def ways(category_ids):
    found = set()
    for number in category_ids:
        for table in (WAYS, WAYS_EXTRA):
            if number in table:
                found.add(table[number])
    return sorted(found)


def tag_names():
    return {t["tagid"]: t["name"] for t in get(f"{STORE}/tagdata/populartags/english")}


def batch_details(ids, names):
    """Tags, ways to play and artwork for up to 50 games in one request."""
    query = {
        "ids": [{"appid": i} for i in ids],
        "context": {"language": "english", "country_code": "AU"},
        "data_request": {"include_tag_count": 12, "include_assets": True},
    }
    reply = get(f"{API}/IStoreBrowseService/GetItems/v1/", {"input_json": json.dumps(query, separators=(",", ":"))})
    found = {}
    for item in reply.get("response", {}).get("store_items", []):
        if item.get("success") != 1 or not item.get("appid"):
            continue
        cats = item.get("categories", {})
        numbers = [n for group in cats.values() if isinstance(group, list) for n in group]
        tags = sorted(item.get("tags", []), key=lambda t: -t.get("weight", 0))
        assets = item.get("assets", {})
        art = ""
        if assets.get("asset_url_format") and assets.get("header"):
            art = assets["asset_url_format"].replace("${FILENAME}", assets["header"])
        found[item["appid"]] = {
            "k": item.get("type", 0),
            "t": [names[t["tagid"]] for t in tags if t.get("tagid") in names],
            "p": ways(numbers), "a": art,
        }
    return found


def single_details(appid):
    """Slower fallback: one game at a time, with genres instead of player tags."""
    reply = get(f"{STORE}/api/appdetails", {"appids": appid, "l": "english", "filters": "basic,genres,categories"}, tries=1)
    entry = (reply or {}).get(str(appid), {})
    if not entry.get("success"):
        return {"k": 0, "t": [], "p": [], "a": ""}
    data = entry["data"]
    art = data.get("header_image", "").partition("/store_item_assets/")[2]
    return {
        "k": 0 if data.get("type") == "game" else 2 if data.get("type") == "mod" else 6,
        "t": [g["description"] for g in data.get("genres", [])],
        "p": ways([c["id"] for c in data.get("categories", [])]), "a": art,
    }


def look_up(ids):
    found, left = {}, list(ids)
    try:
        names = tag_names()
        for start in range(0, len(ids), BATCH):
            found.update(batch_details(ids[start:start + BATCH], names))
            time.sleep(1 if "STEAM_API_BASE" not in os.environ else 0)
        left = [i for i in ids if i not in found]
    except RuntimeError as error:
        warn(f"The quick tag lookup failed: {error}. Using the slower one.")
        left = [i for i in ids if i not in found]
    for appid in left[:FALLBACK_LIMIT]:
        try:
            found[appid] = single_details(appid)
        except RuntimeError as error:
            warn(f"Stopped looking up tags early: {error}. The rest will be tried next time.")
            break
        time.sleep(FALLBACK_WAIT)
    return found


def main():
    key, steam_id = os.environ.get("STEAM_API_KEY", "").strip(), os.environ.get("STEAM_ID", "").strip()
    if not key:
        warn("No STEAM_API_KEY secret yet, so the page will show sample games.")
        return 0
    if not (steam_id.isdigit() and len(steam_id) == 17):
        warn("STEAM_ID should be the 17-digit number from your profile link.")
        return 0
    hidden = {int(x) for x in os.environ.get("HIDE_APPIDS", "").replace(" ", "").split(",") if x.isdigit()}

    try:
        with open(OUT, encoding="utf-8") as file:
            before = json.load(file)
    except (OSError, ValueError):
        before = {}
    known = before.get("details", {})

    try:
        games = owned_games(key, steam_id)
    except RuntimeError as error:
        warn(f"Couldn't fetch your library: {error}. Check the key. Keeping the last one.")
        return 0
    if not games:
        warn("Steam sent back an empty library. Check that Game details is set to Public. Keeping the last one.")
        return 0

    games = [g for g in games if g["appid"] not in hidden]
    today = int(time.time())
    stale = [g["appid"] for g in games
             if today - known.get(str(g["appid"]), {}).get("at", 0) > REFRESH_DAYS * 86400]
    for appid, detail in look_up(stale).items():
        known[str(appid)] = {**detail, "at": today}

    owned = {str(g["appid"]) for g in games}
    known = {k: v for k, v in known.items() if k in owned}
    out = []
    for g in games:
        d = known.get(str(g["appid"]), {})
        if d.get("k", 0) not in KEEP_TYPES:
            continue
        out.append({
            "id": g["appid"], "n": g.get("name") or f"App {g['appid']}",
            "m": g.get("playtime_forever", 0), "r": g.get("playtime_2weeks", 0),
            "l": g.get("rtime_last_played", 0),
            "t": d.get("t", []), "p": d.get("p", []), "a": d.get("a", ""),
        })
    out.sort(key=lambda g: g["n"].lower())
    # "details" remembers what was looked up, without repeating the tags
    lines = ",\n".join(json.dumps(g, ensure_ascii=False, separators=(",", ":")) for g in out)
    memo = json.dumps(known, ensure_ascii=False, separators=(",", ":"))
    with open(OUT, "w", encoding="utf-8") as file:
        file.write(f'{{"updated":{today},"games":[\n{lines}\n],\n"details":{memo}}}\n')
    print(f"Saved {len(out)} games. Looked up {len(stale)}. {sum(1 for g in out if not g['t'])} have no tags.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
