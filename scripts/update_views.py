import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

JSON_PATH = "archive_data.json"
VIDEOS_API_URL = "https://www.googleapis.com/youtube/v3/videos"
CHANNELS_API_URL = "https://www.googleapis.com/youtube/v3/channels"


def format_compact_count(count: int, suffix: str = "") -> str:
    if count >= 1_000_000_000:
        val = count / 1_000_000_000
        formatted = f"{val:.1f}".rstrip("0").rstrip(".") + "B"
    elif count >= 1_000_000:
        val = count / 1_000_000
        formatted = f"{val:.1f}".rstrip("0").rstrip(".") + "M"
    elif count >= 1_000:
        val = count / 1_000
        formatted = f"{val:.1f}".rstrip("0").rstrip(".") + "K"
    else:
        formatted = str(count)
    return f"{formatted}{suffix}"


def fetch_json(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"YouTube API HTTP {exc.code}: {body}", file=sys.stderr)
        raise


def fetch_video_stats(api_key: str, video_ids: list[str]) -> dict[str, dict[str, int | None]]:
    stats_by_id: dict[str, dict[str, int | None]] = {}
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        params = urllib.parse.urlencode({
            "part": "statistics",
            "id": ",".join(batch),
            "key": api_key,
        })
        payload = fetch_json(f"{VIDEOS_API_URL}?{params}")
        for item in payload.get("items", []):
            vid_id = item.get("id")
            stats = item.get("statistics", {})
            view_str = stats.get("viewCount")
            like_str = stats.get("likeCount")
            if vid_id:
                stats_by_id[vid_id] = {
                    "views": int(view_str) if view_str is not None else None,
                    "likes": int(like_str) if like_str is not None else None,
                }
    return stats_by_id


def fetch_channel_subscribers(api_key: str, channel_ids: list[str]) -> dict[str, int]:
    subs_by_id: dict[str, int] = {}
    for i in range(0, len(channel_ids), 50):
        batch = channel_ids[i : i + 50]
        params = urllib.parse.urlencode({
            "part": "statistics",
            "id": ",".join(batch),
            "key": api_key,
        })
        payload = fetch_json(f"{CHANNELS_API_URL}?{params}")
        for item in payload.get("items", []):
            ch_id = item.get("id")
            stats = item.get("statistics", {})
            if stats.get("hiddenSubscriberCount"):
                continue
            sub_str = stats.get("subscriberCount")
            if ch_id and sub_str is not None:
                subs_by_id[ch_id] = int(sub_str)
    return subs_by_id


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

    channels = data.get("channels")
    if channels is not None and not isinstance(channels, list):
        print("Expected 'channels' list in archive_data.json when present.", file=sys.stderr)
        sys.exit(1)

    tracked_video_ids: list[str] = []
    for video in videos:
        if not isinstance(video, dict):
            continue
        yt_id = (video.get("youtubeId") or "").strip()
        is_archived = bool(video.get("isArchived", False))
        if yt_id and not is_archived:
            tracked_video_ids.append(yt_id)

    unique_video_ids = list(dict.fromkeys(tracked_video_ids))
    live_stats = fetch_video_stats(api_key, unique_video_ids) if unique_video_ids else {}

    updated_videos = 0
    archived_videos = 0
    likes_updated = 0
    for video in videos:
        if not isinstance(video, dict):
            continue

        # Keep optional historical dislike fields intact without overwriting manual snapshots
        if "dislikes" in video and "dislikesFormatted" not in video:
            try:
                video["dislikesFormatted"] = format_compact_count(int(video["dislikes"]))
            except (TypeError, ValueError):
                pass

        yt_id = (video.get("youtubeId") or "").strip()
        is_archived = bool(video.get("isArchived", False))
        if not yt_id or is_archived:
            continue

        if yt_id in live_stats:
            stats = live_stats[yt_id]
            new_views = stats.get("views")
            new_likes = stats.get("likes")

            if new_views is not None:
                video["exactViews"] = f"{new_views:,}"
                video["views"] = format_compact_count(new_views, " views")

            if new_likes is not None:
                video["exactLikes"] = f"{new_likes:,}"
                video["likes"] = format_compact_count(new_likes)
                likes_updated += 1

            updated_videos += 1
        else:
            video["isArchived"] = True
            archived_videos += 1

    updated_channels = 0
    if isinstance(channels, list):
        tracked_channel_ids: list[str] = []
        for channel in channels:
            if not isinstance(channel, dict):
                continue
            ch_id = (channel.get("channelId") or "").strip()
            if ch_id:
                tracked_channel_ids.append(ch_id)

        unique_channel_ids = list(dict.fromkeys(tracked_channel_ids))
        live_subs = (
            fetch_channel_subscribers(api_key, unique_channel_ids)
            if unique_channel_ids
            else {}
        )

        for channel in channels:
            if not isinstance(channel, dict):
                continue
            ch_id = (channel.get("channelId") or "").strip()
            if ch_id and ch_id in live_subs:
                channel["subscribers"] = format_compact_count(live_subs[ch_id])
                updated_channels += 1

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(
        f"Updated {updated_videos} active video(s) (likes updated: {likes_updated}), "
        f"newly archived {archived_videos}, updated {updated_channels} channel(s)."
    )


if __name__ == "__main__":
    main()
