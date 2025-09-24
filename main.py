import os
import json
from flask import Flask, request, Response
import xml.etree.ElementTree as ET
from google.cloud import pubsub_v1
from datetime import datetime, timezone, timedelta
import sys # Thêm thư viện sys

app = Flask(__name__)

PUBSUB_TOPIC = 'ytb-new-video'
GCP_PROJECT = 'youtube-download-472114'

publisher = pubsub_v1.PublisherClient()

# ... (Các hàm publish_event và iso_to_standard giữ nguyên không đổi) ...
def publish_event(payload: dict):
    if not GCP_PROJECT:
        print("[LỖI] Thiếu biến môi trường GCP_PROJECT/GOOGLE_CLOUD_PROJECT", file=sys.stderr)
        return
    topic_path = publisher.topic_path(GCP_PROJECT, PUBSUB_TOPIC)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    future = publisher.publish(topic_path, data)
    future.result(timeout=10)


def iso_to_standard(iso_str: str) -> str:
    from datetime import datetime, timezone, timedelta
    if iso_str == "N/A" or not iso_str:
        return "N/A"
    try:
        iso_str = iso_str.replace("Z", "+00:00")
        if "." in iso_str:
            date_part, rest = iso_str.split(".")
            micro_and_tz = rest.split("+")
            micro = micro_and_tz[0][:6]
            tz = "+" + micro_and_tz[1] if len(micro_and_tz) > 1 else "+00:00"
            iso_str = f"{date_part}.{micro}{tz}"
        dt = datetime.fromisoformat(iso_str)
        dt = dt.astimezone(timezone(timedelta(hours=7)))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return iso_str

@app.route("/youtube_webhook", methods=["GET", "POST"])
def youtube_webhook():
    if request.method == "GET":
        hub_challenge = request.args.get("hub.challenge", "")
        # Thay thế app.logger bằng print
        print(f"[WEBHOOK] Nhận yêu cầu xác thực từ YouTube, trả hub.challenge", file=sys.stderr)
        return Response(hub_challenge, status=200, mimetype="text/plain")

    # === BẮT ĐẦU THAY ĐỔI ===
    vn_tz = timezone(timedelta(hours=7))
    received_time = datetime.now(vn_tz).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    # Thay thế app.logger bằng print, và thêm file=sys.stderr để đảm bảo nó được ghi lại
    print(f"!!! [WEBHOOK] Đã nhận được yêu cầu POST từ YouTube lúc: {received_time}", file=sys.stderr)
    # === KẾT THÚC THAY ĐỔI ===

    xml_data = request.get_data(as_text=True)
    if not xml_data:
        print("[WEBHOOK] Nhận POST nhưng không có dữ liệu XML", file=sys.stderr)
        return Response("No Data", status=400)

    try:
        root = ET.fromstring(xml_data)
    except Exception as e:
        print(f"[LỖI] Không parse được XML: {e}", file=sys.stderr)
        return Response("Bad XML", status=400)

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
    }

    count = 0
    for entry in root.findall("atom:entry", ns):
        try:
            # ... (phần xử lý XML giữ nguyên) ...
            channel_id = entry.find("yt:channelId", ns).text
            video_id = entry.find("yt:videoId", ns).text
            title = entry.find("atom:title", ns).text
            published = entry.find("atom:published", ns)
            updated = entry.find("atom:updated", ns)
            published_time = iso_to_standard(published.text) if published is not None else "N/A"
            updated_time = iso_to_standard(updated.text) if updated is not None else "N/A"
            payload = {
                "channel_id": channel_id,
                "video_id": video_id,
                "title": title,
                "published_time": published_time,
                "updated_time": updated_time,
            }
            publish_event(payload)
            count += 1
        except Exception as e:
            print(f"[LỖI] Không đọc được entry XML: {e}", file=sys.stderr)

    print(f"[WEBHOOK] Đã xử lý và đẩy {count} sự kiện lên Pub/Sub topic {PUBSUB_TOPIC}", file=sys.stderr)
    return Response("OK", status=200)


@app.get("/")
def health():
    return Response("OK", status=200)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))