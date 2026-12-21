import httpx


async def search_tracks(query: str, limit: int = 5) -> list[dict]:
    url = "https://api.deezer.com/search"
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(url, params={"q": query, "limit": limit})
        resp.raise_for_status()
        data = resp.json()

    results: list[dict] = []
    for item in data.get("data", []):
        track_id = item.get("id")
        title = item.get("title")
        artist_obj = item.get("artist") or {}
        artist = artist_obj.get("name")
        link = item.get("link")
        if not (track_id and title and artist and link):
            continue
        results.append(
            {
                "id": str(track_id),
                "title": str(title),
                "artist": str(artist),
                "url": str(link),
                "duration": int(item.get("duration") or 0),
            }
        )
    return results
