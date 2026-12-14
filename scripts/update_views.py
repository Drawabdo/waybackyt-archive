import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

JSON_PATH = "archive_data.json"
YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3/videos"


def format_compact_views(count: int) -> str:
    if count >= 1_000_000_000:
        val = count / 1_000_000_000
        return f"{val:.1f}".rstrip("0").rstrip(".") + "B views"
    if count >= 1_000_000:
        val = count / 1_000_000
        return f"{val:.1f}".rstrip("0").rstrip(".") + "M views"
    if count >= 1_000:
        val = count / 1_000
        return f"{val:.1f}".rstrip("0").rstrip(".") + "K views"
    return f"{count} views"


def fetch_video_stats(api_key: str, video_ids: list[str]) -> dict[str, int]:
    stats_by_id: dict[str, int] = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        params = urllib.parse.urlencode({
            "part": "statistics",
            "id": ",".join(batch),
            "key": api_key,
        })
        url = f"{YOUTUBE_API_URL}?{params}"
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            print(f"YouTube API HTTP {exc.code}: {body}", file=sys.stderr)
            raise

        for item in payload.get("items", []):
            vid_id = item.get("id")
            view_str = item.get("statistics", {}).get("viewCount")
            if vid_id and view_str is not None:
                stats_by_id[vid_id] = int(view_str)
    return stats_by_id


def main() -> None:
    api_key = os.environ.get("YT_API_KEY", "").strip()
    if not api_key:
        print("Missing YT_API_KEY environment variable.", file=sys.stderr)
        sys.exit(1)

    with open(JSON_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    videos = data.get("videos")
    if not isinstance(videos, list):
        print("Expected top-level 'videos' list in archive_data.json.", file=sys.stderr)
        sys.exit(1)

    tracked_ids: list[str] = []
    for video in videos:
        if not isinstance(video, dict):
            continue
        yt_id = (video.get("youtubeId") or "").strip()
        is_archived = bool(video.get("isArchived", False))
        if yt_id and not is_archived:
            tracked_ids.append(yt_id)

    unique_ids = list(dict.fromkeys(tracked_ids))
    live_counts = fetch_video_stats(api_key, unique_ids) if unique_ids else {}

    updated_count = 0
    archived_count = 0
    for video in videos:
        if not isinstance(video, dict):
            continue
        yt_id = (video.get("youtubeId") or "").strip()
        is_archived = bool(video.get("isArchived", False))
        if not yt_id or is_archived:
            continue

        if yt_id in live_counts:
            new_views = live_counts[yt_id]
            video["exactViews"] = f"{new_views:,}"
            video["views"] = format_compact_views(new_views)
            updated_count += 1
        else:
            video["isArchived"] = True
            archived_count += 1

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"Updated {updated_count} active video(s), newly archived {archived_count}.")


if __name__ == "__main__":
    main()
